from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, call

import numpy as np
import pytest

import module.config.server as server
from module.base.button import ButtonGrid
from module.meowfficer.assets import (
    MEOWFFICER_APPLY_UNLOCK, MEOWFFICER_CONFIRM, MEOWFFICER_GET_CHECK, MEOWFFICER_TRAIN_CLICK_SAFE_AREA
)
from module.shop.assets import AMOUNT_MAX, SHOP_BUY_CONFIRM, SHOP_BUY_CONFIRM_AMOUNT, SHOP_CLICK_SAFE_AREA
from module.shop_event.assets import SHOP_EVENT_BUY_CONFIRM
from module.shop_event.clerk import EventShopClerk, ItemNotFoundError
from module.shop_event.item import ITEM_SHAPE, EventShopItem
from module.shop_event.ui import EVENT_SHOP_CATCHUP_SCROLL, EVENT_SHOP_SCROLL, EventShopScroll
from module.ui_white.assets import BACK_ARROW_WHITE


def make_clerk(monkeypatch, counter_results):
    shop_items = Mock()
    results = iter(counter_results)

    def predict(*args, **kwargs):
        count, total_count = next(results)
        return [SimpleNamespace(price=2000, count=count, total_count=total_count)]

    shop_items.predict.side_effect = predict
    monkeypatch.setattr('module.shop_event.clerk.EventShopItemGrid', Mock(return_value=shop_items))
    monkeypatch.setattr(EventShopClerk, 'shop_grid', None)
    clerk = object.__new__(EventShopClerk)
    clerk.event_shop_has_urpt = True
    clerk.ensure_no_info_bar = Mock(return_value=False)
    clerk.config = SimpleNamespace(SHOP_EXTRACT_TEMPLATE=False)
    clerk.device = SimpleNamespace(image=object(), screenshot=Mock())
    return clerk, shop_items


class TestShopGetItems:
    def test_shop_get_items_reuses_templates_but_updates_the_grid(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(1, 1), (1, 1)])
        first, second = object(), object()
        monkeypatch.setattr(EventShopClerk, 'shop_grid', PropertyMock(side_effect=[first, second]))

        clerk.shop_get_items()
        assert shop_items.grids is first
        clerk.shop_get_items()
        assert shop_items.grids is second
        assert clerk.shop_event_items is shop_items
        shop_items.load_template_folder.assert_called_once_with(clerk.shop_template_folder)

    def test_shop_get_items_does_not_reshoot_valid_scan(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(1, 1)])

        clerk.shop_get_items()

        assert shop_items.predict.call_count == 1
        shop_items.predict.assert_called_once_with(clerk.device.image, has_urpt=True, button=None)
        clerk.device.screenshot.assert_not_called()
        clerk.ensure_no_info_bar.assert_called_once_with()

    def test_shop_get_items_reshoots_invalid_counter(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(0, 0), (1, 1)])
        grid = PropertyMock()
        monkeypatch.setattr(EventShopClerk, 'shop_grid', grid)

        items = clerk.shop_get_items()

        assert (items[0].count, items[0].total_count) == (1, 1)
        assert grid.call_count == 2
        assert shop_items.predict.call_count == 2
        clerk.device.screenshot.assert_called_once_with()

    def test_shop_get_items_rejects_persistent_invalid_counter(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(0, 0)] * 3)

        with pytest.raises(ItemNotFoundError):
            clerk.shop_get_items()

        assert shop_items.predict.call_count == 3
        assert clerk.device.screenshot.call_count == 2

    def test_sold_out_counter_is_valid(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(0, 1)])

        assert clerk.shop_get_items()[0].count == 0
        assert shop_items.predict.call_count == 1


class TestShopScan:
    @staticmethod
    def make_scroll_clerk(monkeypatch, positions, rows):
        clerk, shop_items = make_clerk(monkeypatch, [])
        clerk.device = Mock()
        pages = iter(rows)

        def read_page(*args, **kwargs):
            # Price bars start 120 px below the item icons.
            return [SimpleNamespace(button=(266, y - 120), price=300, total_count=1) for y in next(pages, [])]

        shop_items.predict.side_effect = read_page
        monkeypatch.setattr(EVENT_SHOP_SCROLL, 'set_top', Mock())
        monkeypatch.setattr(EVENT_SHOP_SCROLL, 'length', 118)
        monkeypatch.setattr(EVENT_SHOP_SCROLL, 'set', Mock())
        monkeypatch.setattr(EVENT_SHOP_SCROLL, 'next_page', Mock())
        monkeypatch.setattr(EVENT_SHOP_SCROLL, 'cal_position', Mock(side_effect=positions))
        return clerk

    def test_scan_rejects_stalled_scroll(self, monkeypatch):
        clerk = self.make_scroll_clerk(monkeypatch, [0.], [[359, 583]])

        with pytest.raises(ItemNotFoundError, match='did not advance'):
            list(clerk.shop_scan_pages())

        clerk.shop_event_items.predict.assert_called_once_with(clerk.device.image, has_urpt=True, button=None)

    def test_scan_rejects_missing_price_row_before_bottom(self, monkeypatch):
        clerk = self.make_scroll_clerk(monkeypatch, [0.41], [[359, 583], []])

        with pytest.raises(ItemNotFoundError, match='Failed to read event shop items'):
            list(clerk.shop_scan_pages())
        EVENT_SHOP_SCROLL.next_page.assert_called_once()

    @pytest.mark.parametrize('first_row', [[359, 583], [422]])
    def test_scan_follows_visible_prices_and_records_actual_positions(self, monkeypatch, first_row):
        clerk = self.make_scroll_clerk(monkeypatch, [0.41, 0.72, 0.951, 0.996], [first_row, [444], [506], [418], [564]])

        positions = [pos for pos, items in clerk.shop_scan_pages()]

        assert positions == [0., 0.41, 0.72, 0.951, 0.996]
        steps = [kw['page'] for _, kw in EVENT_SHOP_SCROLL.next_page.call_args_list]
        assert steps == pytest.approx([(y - 223) / 438 for y in [first_row[-1], 444, 506, 418]])

    def test_catchup_scan_records_real_rows_and_skips_overlap(self, monkeypatch):
        clerk = object.__new__(EventShopClerk)
        monkeypatch.setattr(EventShopClerk, 'event_shop_scroll', EVENT_SHOP_CATCHUP_SCROLL)
        image = np.full((720, 1280, 3), 255, dtype=np.uint8)
        image[:, ::3] = 0

        def row(y, price, columns=5):
            grid = ButtonGrid(origin=(266, y), delta=(169, 224), button_shape=ITEM_SHAPE, grid_shape=(columns, 1))
            items = [EventShopItem(image, button) for button in grid.buttons]
            for item in items:
                item.price = price
                item.total_count = 1
            return items

        catchup = row(302, 300, 4)
        first = row(427, 200)
        second = row(246, 300)
        last = row(470, 500, 1)
        clerk.shop_scan_pages = lambda: [(0., catchup), (0.4, first), (0.8, second), (1., row(245, 300) + last)]

        sections = clerk.scan_all()
        assert sections == [
            (catchup, [(0., 302)]),
            (first + second + last, [(0.4, 427), (0.8, 246), (1., 470)]),
        ]
        for goods, _ in sections:
            for item in goods:
                assert item.image_raw is None and item._button is None
                assert not np.shares_memory(item.image, image)

    def test_overlap_with_a_locked_crystal_and_sold_out_offers(self):
        def card(price, count, total):
            return SimpleNamespace(price=price, count=count, total_count=total, is_locked_meta=count == 4,
                                   same_icon=lambda other: False)

        previous = [card(2000, 4, 4)] + [card(2000, 0, 1) for _ in range(4)]
        row = [card(2000, 4, 4)] + [card(2000, 0, 1) for _ in range(4)]
        assert EventShopClerk._same_row(previous, row)
        row[-1] = card(300, 0, 10)
        assert not EventShopClerk._same_row(previous, row)


class TestEventShopScroll:
    def test_scroll_skips_short_corrections_but_reaches_the_bottom(self):
        scroll = EventShopScroll(EVENT_SHOP_SCROLL.area, EVENT_SHOP_SCROLL.color)
        scroll.length = 138
        scroll.cal_position = Mock(side_effect=[0.889, 0.971, 0.99])
        main = Mock()

        assert not scroll.set(0.918, main=main)
        main.device.swipe.assert_not_called()
        assert scroll.set(0.99, main=main)
        main.device.swipe.assert_called_once()
        start, end = main.device.swipe.call_args[0]
        assert end[1] - start[1] >= 10

    @pytest.mark.parametrize('start', [0, 114, 275, 282])
    def test_scroll_ignores_painting_behind_thumb(self, start):
        scroll = EventShopScroll(EVENT_SHOP_SCROLL.area, EVENT_SHOP_SCROLL.color)
        image = np.full((422, 7, 3), 200, dtype=np.uint8)
        image[:, 3] = 170
        image[start:start + 140, 3] = 120
        if start == 282:
            image[364:375, 3] = 170
            image[394:409, 3] = 170
        elif start == 0:
            image[376:378, 3] = 120
            image[379, 3] = 120
        main = Mock()
        main.image_crop.return_value = image

        assert scroll.cal_position(main) == pytest.approx(start / 282, abs=0.002)
        assert scroll.length == 140
        assert scroll.at_bottom(main) == (start == 282)


class TestShopLayout:
    @pytest.mark.parametrize('length', [107, 85])
    def test_tw_catchup_scroll_and_checkout(self, monkeypatch, length):
        monkeypatch.setattr(server, 'server', 'tw')
        clerk = object.__new__(EventShopClerk)
        clerk.device = Mock()
        image = np.full((720, 1280, 3), 200, dtype=np.uint8)
        clerk.device.image = image
        scroll = EVENT_SHOP_CATCHUP_SCROLL
        monkeypatch.setattr(scroll, 'length', 0)
        assert clerk.event_shop_scroll is EVENT_SHOP_SCROLL

        image[201:201 + length, 1081:1084] = 135
        assert clerk.event_shop_scroll is scroll
        assert scroll.length == length
        monkeypatch.setattr(scroll, 'set', Mock())
        clerk.shop_get_items = Mock()

        image[201:623, 1081:1084] = 200
        image[623 - length:623, 1081:1084] = 135
        item = SimpleNamespace(buy_amount=None, matches=Mock(return_value=True))
        clerk.shop_get_items.return_value = [item]
        clerk.shop_buy_confirm = Mock()
        clerk.shop_buy_execute(item, (0., 302), 2)
        clerk.shop_get_items.assert_called_once_with(302, 2)
        item.matches.assert_called_once_with(item)
        scroll.set.assert_called_with(0., main=clerk)
        clerk.shop_buy_confirm.assert_called_once_with(item, amount=None)

        image[201:623, 1081:1084] = 200
        assert clerk.event_shop_scroll is EVENT_SHOP_SCROLL

    @pytest.mark.parametrize('has_zero', [False, True])
    def test_second_balance_distinguishes_zero_from_dark_painting(self, has_zero):
        clerk = object.__new__(EventShopClerk)
        image = np.full((720, 1280, 3), (127, 125, 125), dtype=np.uint8)
        if has_zero:
            image[170:181, 913] = (98, 112, 123)
        clerk.device = SimpleNamespace(image=image)
        assert clerk.event_shop_has_urpt is has_zero


class TestCheckout:
    def test_checkout_reads_only_the_requested_cell_on_a_two_row_page(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(1, 1)])
        grid = ButtonGrid(origin=(266, 239), delta=(169, 224), button_shape=(63, 63), grid_shape=(5, 2))
        clerk.shop_grid = grid
        clerk.shop_get_items(465, 3)
        shop_items.predict.assert_called_once_with(clerk.device.image, has_urpt=True, button=grid.buttons[8])

    def test_checkout_rejects_different_icon_with_same_price_and_stock(self, monkeypatch, unmatched_item):
        clerk = object.__new__(EventShopClerk)
        monkeypatch.setattr(EVENT_SHOP_SCROLL, 'set', Mock())
        item = unmatched_item(2000, 1)
        item.same_icon = Mock(return_value=False)
        clerk.shop_get_items = Mock(return_value=[unmatched_item(2000, 1)])
        clerk.shop_buy_confirm = Mock()

        with pytest.raises(ItemNotFoundError):
            clerk.shop_buy_execute(item, (0., 239), 3)

        clerk.shop_buy_confirm.assert_not_called()

    @pytest.mark.parametrize('name, dialog, clicks', [
        ('ShipSSR', SHOP_BUY_CONFIRM, [SHOP_BUY_CONFIRM]),
        ('ShipUR', SHOP_BUY_CONFIRM, [SHOP_BUY_CONFIRM, SHOP_CLICK_SAFE_AREA]),
        ('EventItem', SHOP_EVENT_BUY_CONFIRM, [SHOP_EVENT_BUY_CONFIRM]),
        ('Cube', AMOUNT_MAX, [AMOUNT_MAX, SHOP_BUY_CONFIRM_AMOUNT]),
    ])
    def test_checkout_confirms_once_and_waits_for_info_bar(self, monkeypatch, name, dialog, clicks):
        clerk = object.__new__(EventShopClerk)
        clerk.device = Mock()
        clerk.shop_obstruct_handle = Mock(return_value=False)
        clerk.handle_popup_confirm = Mock(return_value=False)
        clerk.info_bar_count = Mock(side_effect=[2, 1, 0])
        item = SimpleNamespace(name=name)
        now = 1.
        monkeypatch.setattr('module.base.timer.time', lambda: now)

        def frames():
            nonlocal now
            # Only the gap after confirming a UR purchase can be a skippable opening.
            screens = [BACK_ARROW_WHITE] + [None] * 3 + [dialog] * 3 + [None] * 3 + [BACK_ARROW_WHITE] * 5
            for visible in screens:
                now += 0.4
                clerk.handle_popup_confirm.reset_mock()
                clerk.appear = lambda button, **kwargs: button == visible
                yield
                if visible == SHOP_EVENT_BUY_CONFIRM:
                    # The EN purchase dialog also matches the generic popup.
                    clerk.handle_popup_confirm.assert_not_called()
            pytest.fail('Did not return to the shop')

        clerk.loop = frames
        clerk.shop_buy_confirm(item, amount=None)

        assert clerk.info_bar_count.call_count == 3
        assert clerk.device.click.call_args_list == [call(item)] + [call(button) for button in clicks]


class TestMeowfficerReward:
    @pytest.mark.parametrize('reward_visible', [False, True])
    def test_meowfficer_lock_confirmation_takes_priority_over_reward_screen(self, reward_visible):
        clerk = object.__new__(EventShopClerk)
        clerk.device = Mock()
        visible = [MEOWFFICER_APPLY_UNLOCK, MEOWFFICER_CONFIRM]
        if reward_visible:
            visible.append(MEOWFFICER_GET_CHECK)
        clerk.appear = Mock(side_effect=lambda button, **kwargs: button in visible)

        assert clerk.handle_get_meowfficer()
        clerk.device.click.assert_called_once_with(MEOWFFICER_CONFIRM)

    def test_unrelated_confirmation_is_not_a_meowfficer_reward(self):
        clerk = object.__new__(EventShopClerk)
        clerk.device = Mock()
        clerk.appear = Mock(side_effect=lambda button, **kwargs: button == MEOWFFICER_CONFIRM)

        assert not clerk.handle_get_meowfficer()
        clerk.device.click.assert_not_called()

    def test_meowfficer_reward_locks_before_leaving(self, monkeypatch):
        clerk = object.__new__(EventShopClerk)
        clerk.device = Mock()
        clerk.appear = Mock(side_effect=lambda button, **kwargs: button == MEOWFFICER_GET_CHECK)
        clerk.ensure_no_info_bar = Mock()
        lock = Mock()
        monkeypatch.setattr('module.shop_event.ui.SWITCH_LOCK', lock)

        assert clerk.handle_get_meowfficer()
        lock.set.assert_called_once_with('lock', main=clerk)
        clerk.device.click.assert_called_once_with(MEOWFFICER_TRAIN_CLICK_SAFE_AREA)
