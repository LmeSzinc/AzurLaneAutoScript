from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from module.ocr.ocr import Digit
from module.shop.assets import NAV_EVENT, NAV_GENERAL, NAV_MONTHLY
from module.shop_event.assets import (
    NO_NAV_EVENT_CHECK, SHOP_EVENT_20240521, SHOP_EVENT_20241219, SHOP_EVENT_20250912, SHOP_EVENT_20251218
)
from module.shop_event.clerk import ItemNotFoundError
from module.shop_event.item import EventShopItem
from module.shop_event.shop_event import EventShop
from module.ui.page import page_shop


def goods(name, price, count=1, total=1, tag=None):
    item = object.__new__(EventShopItem)
    item.name, item.price, item.tag = name, price, tag
    item.count, item.total_count = count, total
    item.next_item = item.buy_amount = None
    item.is_valid = True
    item.correct_name_and_cost()
    item.predict_genre()
    return item


def make_shop(*, ended, pt=0, urpt=None, ships=0, unlock=True):
    class TestShop(EventShop):
        is_event_ended = ended

    shop = object.__new__(TestShop)
    shop.config = SimpleNamespace(EventShop_BuyURShip=ships, EventShop_UnlockSSRShip=unlock,
                                  EventShop_PresetFilter='custom', EventShop_CustomFilter='Cube > EventItem')
    shop.event_shop_has_urpt = urpt is not None
    shop.pt = pt
    shop.urpt = urpt or 0
    return shop


class TestShopNavigation:
    @staticmethod
    def shop_with_tabs(count, ended):
        shop = make_shop(ended=ended)
        shop.device = Mock()
        shop.appear = Mock(return_value=False)
        shop.image_color_count = Mock(return_value=False)
        shop.event_shop_load_ensure = Mock()
        shop.scan_all = Mock(return_value=[])
        shop.shop_currency = Mock()
        shop.shop_buy_execute = Mock()
        shop.config.task_delay = Mock()
        shop.ui_goto_shop = Mock()
        shop.shop_nav_250814 = Mock()
        shop.event_shop_tab_count_and_navbar = count, Mock()
        return shop

    @pytest.mark.parametrize('nav', [NAV_GENERAL, NAV_MONTHLY, NAV_EVENT])
    def test_munitions_shop_already_open(self, nav):
        shop = make_shop(ended=False)
        shop.device = Mock()
        shop.appear = Mock()
        shop.ui_get_current_page = Mock(return_value=page_shop)
        shop.ui_ensure = Mock()
        shop.appear.side_effect = lambda button, **kwargs: button == nav

        shop.ui_goto_shop()

        shop.ui_ensure.assert_not_called()
        assert shop.shop_nav_250814.get(main=shop) == nav

    @pytest.mark.parametrize('loaded', [True, False])
    def test_missing_event_entry_or_unloaded_navigation(self, loaded):
        shop = self.shop_with_tabs(1, ended=False)
        shop.shop_nav_250814.wait.return_value = loaded
        shop.appear.side_effect = lambda button, **kwargs: button == NO_NAV_EVENT_CHECK

        assert not shop.run()

        shop.shop_nav_250814.set.assert_not_called()
        shop.scan_all.assert_not_called()
        if loaded:
            shop.config.task_delay.assert_called_once_with(server_update=True)
        else:
            shop.config.task_delay.assert_called_once_with(success=False, server_update=True)

    @pytest.mark.parametrize('loaded', [True, False])
    def test_tab_detection_waits_for_highlight(self, loaded):
        shop = make_shop(ended=False)
        shop.device = Mock()
        shop.appear = Mock(return_value=False)
        shop.scan_all = Mock()
        shop.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)

        def frames(timeout):
            yield
            if loaded:
                shop.device.image[92:134, 206:632] = (232, 238, 240)
                yield

        shop.loop = frames
        if loaded:
            count, navbar = shop.event_shop_tab_count_and_navbar
            assert count == len(navbar.grids.buttons) == 2
        else:
            shop.ui_goto_shop = Mock()
            shop.shop_nav_250814 = Mock()
            shop.config.task_delay = Mock()
            assert not shop.run()
            shop.scan_all.assert_not_called()
            shop.config.task_delay.assert_called_once_with(success=False, server_update=True)

    @pytest.mark.parametrize('ended', [False, True])
    def test_persistent_failure_stops_one_tab_then_visits_next(self, ended):
        shop = self.shop_with_tabs(2, ended=ended)
        _, navbar = shop.event_shop_tab_count_and_navbar
        shop.scan_all.side_effect = [ItemNotFoundError('unreadable')] * 3 + [[]]

        assert not shop.run()

        assert navbar.set.call_args_list == [call(main=shop, left=i) for i in (1, 2, 1, 2)]
        assert shop.scan_all.call_count == 4
        assert shop.device.screenshot.call_count == 1
        assert shop.is_event_ended is ended
        shop.shop_buy_execute.assert_not_called()
        shop.config.task_delay.assert_called_once_with(success=False, server_update=True)

    @pytest.mark.parametrize('switches', [[False], [True, False], [True, True, False]])
    def test_failed_switch_never_buys_on_the_previous_tab(self, switches):
        shop = self.shop_with_tabs(2, ended=False)
        _, navbar = shop.event_shop_tab_count_and_navbar
        navbar.set.side_effect = switches + [True]
        failures = [ItemNotFoundError()] * (2 if switches[0] else 0)
        shop.scan_all.side_effect = failures + [[]]

        assert not shop.run()

        assert shop.scan_all.call_count == len(failures) + 1
        assert navbar.set.call_args == call(main=shop, left=2)
        shop.config.task_delay.assert_called_once_with(success=False, server_update=True)

    def test_tab_switch_clears_shop_state(self):
        shop = self.shop_with_tabs(2, ended=True)
        seen = []

        def buy(index):
            seen.append((shop.is_npc_shop, shop.is_npc_shop))
            return True

        shop.ui_process_check_button = Mock(side_effect=[True, False])
        shop.shop_buy = buy

        assert shop.shop_buy_tabs()
        assert seen == [(True, True), (False, False)]
        assert shop.ui_process_check_button.call_count == 2


class TestShopCurrency:
    @pytest.mark.parametrize('icon', [
        SHOP_EVENT_20240521, SHOP_EVENT_20241219, SHOP_EVENT_20250912, SHOP_EVENT_20251218,
    ], ids=str)
    def test_only_urpt_in_the_right_slot_reverses_balances(self, monkeypatch, icon):
        monkeypatch.chdir(Path(__file__).resolve().parents[2])
        icon.ensure_template()
        for x, reversed_pt in ((821, False), (947, True)):
            shop = make_shop(ended=False, urpt=300)
            image = np.zeros((720, 1280, 3), dtype=np.uint8)
            image[162:188, x:x + 26] = icon.image
            shop.device = Mock(image=image)
            assert shop.is_pt_reversed is reversed_pt

    def test_shop_currency_updates_both_balances_and_clears_urpt_on_a_single_currency_tab(self):
        shop = make_shop(ended=False, urpt=0)
        shop.event_shop_get_pt = Mock(return_value=2000)
        shop.event_shop_get_urpt = Mock(return_value=300)
        assert shop.shop_currency() == 2000
        assert shop.urpt == 300

        shop.event_shop_has_urpt = False
        assert shop.shop_currency() == 2000
        assert shop.urpt == 0
        shop.event_shop_get_urpt.assert_called_once_with()


class TestShopFilter:
    def test_shop_get_item_to_buy_uses_the_selected_filter(self):
        cube, equip = goods('Cube', 500), goods('EventItem', 2000)
        shop = make_shop(ended=False, pt=2000)

        assert shop.shop_get_item_to_buy([cube, equip]) is cube
        shop.config.EventShop_PresetFilter = 'all'
        assert shop.shop_get_item_to_buy([cube, equip]) is equip

    @pytest.mark.parametrize('ended', [False, True])
    def test_unaffordable_priority_stops_only_during_event(self, ended):
        shop = make_shop(ended=ended, pt=1000)
        shop.config.EventShop_CustomFilter = 'EventItem > Cube'
        reward, cube = goods('EventItem', 2000), goods('Cube', 500, 3, 3)

        assert shop.shop_get_item_to_buy([cube, reward]) is (cube if ended else None)
        if ended:
            assert cube.buy_amount == 2

    @pytest.mark.parametrize('ended', [False, True])
    def test_catchup_books_have_separate_priorities(self, ended):
        exp = goods('ExpBookT1', 200, 20, 20)
        books = goods('BookT3', 300, 15, 15)
        food = goods('FoodT1', 15, 100, 100)
        shop = make_shop(ended=ended, pt=68000)
        shop.config.EventShop_CustomFilter = 'BookT3'
        assert shop.shop_get_item_to_buy([exp, books]) is books

        shop.config.EventShop_PresetFilter = 'all'
        assert shop.shop_get_item_to_buy([food, books, exp]) is exp
        assert shop.shop_get_item_to_buy([food, books]) is books


class TestUnlockSSRShip:
    def test_unlock_only_applies_to_fresh_ssr_stock(self):
        tagged = goods('Cube', 500, tag='unobtained')
        partial = goods('ShipSSR', 8000, 4, 5, tag='unobtained')
        owned = goods('ShipSSR', 8000, 5, 5)
        shop = make_shop(ended=True, pt=8000)
        shop.config.EventShop_CustomFilter = 'Chip'

        assert shop.shop_get_item_to_buy([tagged, partial, owned]) is None

    @pytest.mark.parametrize('ended', [False, True])
    def test_reserve_or_unlock_each_unobtained_ssr(self, ended):
        first = goods('ShipSSR', 8000, 5, 5, tag='unobtained')
        second = goods('ShipSSR', 8000, tag='unobtained')
        cube = goods('Cube', 500, 10, 10)
        shop = make_shop(ended=ended, pt=17000)
        items = [cube, first, second]

        if ended:
            assert shop.shop_get_item_to_buy(items) is first
            assert first.buy_amount == 1
            first.count -= 1
            assert shop.shop_get_item_to_buy(items) is second
            assert second.buy_amount == 1
        else:
            assert shop.shop_get_item_to_buy(items) is cube
            assert cube.buy_amount == 2

    def test_after_unlock_remaining_copies_follow_the_filter(self):
        ship = goods('ShipSSR', 8000, 4, 5, tag='unobtained')
        shop = make_shop(ended=True, pt=8000)
        assert shop.shop_get_item_to_buy([ship]) is None
        shop.config.EventShop_PresetFilter = 'all'
        assert shop.shop_get_item_to_buy([ship]) is ship
        assert ship.buy_amount == 1


class TestOilPurchase:
    @pytest.mark.parametrize('readings, quantity', [(('', '24000'), 1), (('', ''), 5), (('0', '0'), 5)])
    def test_oil_retries_low_readings_and_uses_the_final_amount(self, monkeypatch, readings, quantity):
        shop = make_shop(ended=False)
        shop.device = Mock()
        shop.appear = Mock(return_value=True)
        monkeypatch.setattr('module.base.timer.time', lambda: 1 + shop.device.screenshot.call_count)
        monkeypatch.setattr(Digit, 'ocr',
                            lambda ocr, image: ocr.after_process(readings[shop.device.screenshot.call_count]))

        assert shop.calculate_affordable_amount(goods('Oil', 450, 5, 5), 2250) == quantity

    def test_oil_quantity_respects_capacity_and_ssr_reservation(self):
        ssr = goods('ShipSSR', 8000, 5, 5, tag='unobtained')
        oil = goods('Oil', 450, 5, 5)
        shop = make_shop(ended=False, pt=8900)
        shop.config.EventShop_CustomFilter = 'Oil'
        shop.get_oil = Mock(side_effect=[24000, 25000])

        assert shop.shop_get_item_to_buy([ssr, oil]) is oil
        assert oil.buy_amount == 1
        assert shop.shop_get_item_to_buy([ssr, oil]) is None


class TestURpt:
    @pytest.mark.parametrize('ended, pt, stock, expected', [
        (False, 60000, 500, (0, 60000)),
        (False, 60000, 150, (0, 22500)),
        (True, 60000, 500, (400, 0)),
        (True, 15000, 500, (100, 0)),
        (True, 14999, 500, (0, 0)),
    ])
    def test_urpt_budget_for_two_ships(self, ended, pt, stock, expected):
        shop = make_shop(ended=ended, pt=pt, urpt=100, ships=2)
        first = goods('ShipUR', 200)
        token = goods('URpt', 150, stock, 500)

        assert shop._urpt_budget(first, token, 500) == expected

    @pytest.mark.parametrize('npc', [False, True])
    @pytest.mark.parametrize('ended', [False, True])
    def test_budget_for_both_ur_ships_and_unobtained_ssr(self, npc, ended):
        shop = make_shop(ended=ended, pt=68500, urpt=100, ships=2)
        shop.is_npc_shop = npc
        first, second = goods('ShipUR', 200), goods('ShipUR', 300)
        token = goods('URpt', 150, 500, 500)
        cube = goods('Cube', 500, 10, 10)
        ssr = goods('ShipSSR', 8000, tag='unobtained')
        items = [cube, ssr, token, first] if npc else [cube, ssr, token, second, first]
        shop.shop_prepare_items(items)

        if ended:
            assert shop.shop_get_item_to_buy(items) is token
            assert token.buy_amount == 400
        else:
            assert shop.shop_get_item_to_buy(items) is cube
            assert cube.buy_amount == 1

    @pytest.mark.parametrize('npc', [False, True])
    @pytest.mark.parametrize('target', [1, 2])
    def test_ur_ship_target_counts_the_first_purchase(self, npc, target):
        shop = make_shop(ended=False, urpt=500, ships=target)
        shop.is_npc_shop = npc
        first, second = goods('ShipUR', 200), goods('ShipUR', 300)
        items = [first] if npc else [second, first]
        shop.shop_prepare_items(items)
        assert shop.shop_get_item_to_buy(items) is first
        shop.shop_update_items(items, items.index(first), 1)
        shop.urpt -= 200

        remaining = [item for item in items if item]
        assert len(remaining) == 1 and remaining[0].price == 300
        assert len(items) == (1 if npc else 2)
        assert shop.shop_get_item_to_buy(remaining) is (remaining[0] if target == 2 else None)

    def test_surplus_exchange_follows_the_regular_coin_offer(self):
        shop = make_shop(ended=True, pt=2800, urpt=10)
        shop.config.EventShop_CustomFilter = 'Coin'
        exchange = goods('Coin', 1, 30, 350)
        token = goods('URpt', 150, 2, 500)
        regular = goods('Coin', 500, 5, 5)

        assert shop.shop_get_item_to_buy([exchange, token, regular]) is regular
        assert shop.shop_get_item_to_buy([exchange, token]) is token
        assert shop.shop_get_item_to_buy([exchange]) is exchange
        assert exchange.buy_amount == 10


class TestMetaCrystal:
    def test_meta_replaces_its_ship_only_when_a_locked_crystal_was_scanned(self):
        shop = make_shop(ended=True)
        shop.is_npc_shop = False
        ship = goods('ShipSSR', 8000, tag='unobtained')
        cube = goods('Cube', 500)
        crystal = goods('Meta', 2000, 4, 4)
        crystal.is_valid = False
        items = [ship, cube, goods('Chip', 300, 0, 10), crystal, goods('Oil', 450, 0, 5)]
        shop.shop_prepare_items(items)
        assert items == [ship, cube, None, None, None]

        shop.shop_update_items(items, 0, 1)
        assert items == [crystal, cube, None, None, None]
        assert not crystal.matches(crystal)
        assert crystal.matches(goods('Meta', 2000, 4, 4))

    @pytest.mark.parametrize('unlocked', [False, True])
    def test_single_limit_ssr_has_no_implicit_crystal(self, unlocked):
        shop = make_shop(ended=True)
        shop.is_npc_shop = False
        ship = goods('ShipSSR', 8000, tag=None if unlocked else 'unobtained')
        items = [ship, goods('Meta', 2000, 4, 4)] if unlocked else [ship]
        shop.shop_prepare_items(items)
        assert ship.next_item is None
        if unlocked:
            assert items[1].name == 'Meta'


class TestShopBuy:
    @staticmethod
    def shop_with_sections(sections, *, ended, pt_readings, npc=False):
        shop = make_shop(ended=ended)
        shop.is_npc_shop = npc
        shop.event_shop_load_ensure = Mock()
        shop.scan_all = Mock(return_value=sections)
        shop.event_shop_get_pt = Mock(side_effect=pt_readings)
        shop.shop_buy_execute = Mock()
        return shop

    @pytest.mark.parametrize('npc', [False, True])
    def test_only_npc_shop_reorders_on_non_ship_purchase(self, npc, unmatched_item):
        first, second = goods('EventItem', 2000), goods('EventItem', 2000)
        unknown = unmatched_item(2000, 3)
        items = [first, unknown, goods('Cube', 500, count=0), second]
        shop = self.shop_with_sections([(items, [(0., 239)])], ended=False, pt_readings=[2000, 0], npc=npc)

        assert shop.shop_buy()
        assert items == ([unknown, second, None, None] if npc else [None, unknown, None, second])

    def test_ship_purchase_sorts_both_sections_without_moving_offers_between_them(self):
        book, ship = goods('ExpBookT1', 200), goods('ShipSSR', 8000, tag='unobtained')
        cube = goods('Cube', 500)
        catchup = [goods('Chip', 300, 0, 10), book]
        regular = [ship, cube]
        sections = [(catchup, [(0., 302)]), (regular, [(0.1, 427)])]
        shop = self.shop_with_sections(sections, ended=True, pt_readings=[8200, 200, 0])
        shop.config.EventShop_CustomFilter = 'ExpBookT1'

        assert shop.shop_buy()
        assert shop.shop_buy_execute.call_args_list == [
            call(ship, (0.1, 427), 0), call(book, (0., 302), 0)]
        assert regular == [cube, None]
        assert catchup == [None, None]
        shop.scan_all.assert_called_once_with()

    def test_one_scan_keeps_global_priority_and_measures_actual_max_quantity(self):
        cube = goods('Cube', 300, 10, 10)
        first, second = goods('EventItem', 2000), goods('EventItem', 2000)
        rows = [(0., 239), (0., 463)]
        items = [cube, goods('Oil', 450, 0, 5), first, goods('Chip', 300, 0, 10),
                 goods('PR', 500, 0, 30), second]
        shop = self.shop_with_sections([(items, rows)], ended=False, pt_readings=[7000, 5000, 3000, 900, 0])
        shop.config.EventShop_PresetFilter = 'all'

        assert shop.shop_buy()
        shop.scan_all.assert_called_once_with()
        assert shop.shop_buy_execute.call_args_list == [
            call(first, rows[0], 2), call(second, rows[1], 0), call(cube, rows[0], 0), call(cube, rows[0], 0)]
        assert items == [None] * 6

    def test_recheck_failure_rescans_before_spending_and_uses_both_balances(self):
        shop = make_shop(ended=True, urpt=0, ships=1)
        shop.is_npc_shop = False
        shop.event_shop_load_ensure = Mock()
        shop.device = Mock()
        row = (0., 239)
        ship = goods('ShipUR', 200)
        token = goods('URpt', 150, 500, 500)
        cube = goods('Cube', 500)
        shop.scan_all = Mock(side_effect=[
            [([cube], [row])],
            [([ship, goods('ShipUR', 300), token, cube], [row])],
        ])
        shop.event_shop_get_pt = Mock(side_effect=[15500, 15500, 500, 500, 0])
        shop.event_shop_get_urpt = Mock(side_effect=[100, 100, 200, 0, 0])
        shop.shop_buy_execute = Mock(side_effect=[ItemNotFoundError(), None, None, None])

        assert shop.shop_buy()
        assert shop.shop_buy_execute.call_args_list == [
            call(cube, row, 0), call(token, row, 2), call(ship, row, 0), call(cube, row, 2)]
        assert token.count == 400
        assert shop.scan_all.call_count == 2

    def test_no_debit_stops_without_consuming_stock(self):
        shop = make_shop(ended=True, pt=500)
        shop.shop_buy_execute = Mock()
        shop.shop_currency = Mock()
        cube = goods('Cube', 500)
        assert not shop.shop_buy_one([cube], [(0., 239)], 0)
        assert cube.count == 1
