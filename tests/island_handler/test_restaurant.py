"""Restaurant recognition goldens, sell-plan reporting, and item formatting."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from module.island.utils import item_name
from module.island_handler.assets import (
    ISLAND_RESTAURANT_SCROLL_BOTTOM,
    ISLAND_RESTAURANT_SCROLL_TOP,
)
from module.island_handler.restaurant import IslandRestaurant, restaurant_item_log_text
from module.testing.screenshot import image


def menu_endpoint_frames(original):
    frames = []
    for at_bottom, marker in enumerate((ISLAND_RESTAURANT_SCROLL_TOP, ISLAND_RESTAURANT_SCROLL_BOTTOM)):
        frame = original.copy()
        if at_bottom:
            frame[203:411, 583:1023] = (243, 243, 246)
            frame[227:411, 583:1023] = original[203:387, 583:1023]
        frame[197:417, 1036:1047] = (243, 243, 246)
        frame[207:407, 1040:1043] = (95, 95, 95)
        other = ISLAND_RESTAURANT_SCROLL_TOP if at_bottom else ISLAND_RESTAURANT_SCROLL_BOTTOM
        left, top, right, bottom = other.area
        frame[top:bottom, left:right] = (210, 210, 210)
        marker.ensure_template()
        left, top, right, bottom = marker.area
        frame[top:bottom, left:right] = marker.image
        frames.append(frame)
    return frames


class TestMenuJP:
    @pytest.mark.parametrize('dx', [0, 150])
    @pytest.mark.parametrize('background,track,expected', [
        (220, 95, True),
        (220, 145, True),
        (220, 220, False),
        (145, 145, False),
    ])
    @image('island/restaurant/a6e35620', server='jp')
    def test_scrollable_track_is_darker_than_its_surrounding_panel(
            self, main: IslandRestaurant, dx, background, track, expected):
        frame = main.device.image.copy()
        frame[207:407, 1036:1047] = background
        frame[207:407, 1040:1043] = track
        main.device.image = np.roll(frame, dx, axis=1)
        main._restaurant_offset_x = dx

        assert main.restaurant_menu_scrollable() is expected

    @image('island/restaurant/a6e35620', server='jp')
    def test_single_page_menu_is_scanned_once(self, main: IslandRestaurant):
        scans = []
        item = SimpleNamespace(name='single-page')
        main.loop = lambda **kwargs: [main.device.image]

        def scan(grid):
            scans.append(tuple(grid.origin))
            return [item]

        main.scan_item_grid = scan
        assert not main.restaurant_menu_scrollable()
        assert main.scan_all_items() == [item]
        assert scans == [(583, 208)]
        assert not main.device.clicks
        assert not main.device.drags

    @image('island/restaurant/a6e35620', server='jp')
    def test_single_row_menu_is_ready_on_its_first_frame(self, main: IslandRestaurant):
        frame = main.device.image.copy()
        frame[300:411, 583:1023] = (243, 243, 246)
        main.device.image = frame
        main.loop = lambda **kwargs: [frame]

        assert main.swipe_bottom_to_top()
        assert not main.swipe_top_to_bottom()
        assert len(main.scan_all_items()) == 5
        assert not main.device.clicks
        assert not main.device.drags

    @image('island/restaurant/4ea8bdac', server='jp')
    def test_layout_waits_for_horizontal_entry_to_finish(self, main: IslandRestaurant):
        settled = main.device.image
        main.device.image = np.roll(settled, -3, axis=1)
        assert not main.restaurant_layout_ready()
        main.device.image = cv2.GaussianBlur(settled, (0, 0), 4)
        assert not main.restaurant_layout_ready()
        main.device.image = settled
        assert main.restaurant_layout_ready()
        assert main._restaurant_offset_x == 150

    @pytest.mark.parametrize('reaches_bottom', [False, True])
    @image('island/restaurant/a6e35620', server='jp')
    def test_menu_scan_requires_the_observed_bottom(self, main: IslandRestaurant, reaches_bottom):
        top, bottom = menu_endpoint_frames(main.device.image)
        main.device.image = top
        scans = []

        def loop(**kwargs):
            for _ in range(4):
                frame = bottom if reaches_bottom and main.device.clicks else top
                main.device.image = frame
                yield frame

        def scan(grid):
            scans.append((tuple(grid.origin), main.device.image is bottom))
            return [SimpleNamespace(name=str(tuple(grid.origin)))]

        main.loop = loop
        main.scan_item_grid = scan
        result = main.scan_all_items()

        assert main.device.clicks
        assert not main.device.drags
        if reaches_bottom:
            assert scans == [((583, 208), False), ((583, 232), True)]
            assert len(result) == 2
        else:
            assert scans == [((583, 208), False)]
            assert result == []

    @pytest.mark.parametrize('bottom', [False, True])
    @pytest.mark.parametrize('dx', [0, 150])
    @image('island/restaurant/a6e35620', server='jp')
    def test_menu_clicks_the_scrollbar_end_and_waits_for_the_cards(self, main: IslandRestaurant, bottom, dx):
        top_frame, bottom_frame = menu_endpoint_frames(main.device.image)
        start, end = (top_frame, bottom_frame) if bottom else (bottom_frame, top_frame)
        bouncing = end.copy()
        bouncing[229:400, 583:1023] = end[208:379, 583:1023]
        start, bouncing, end = [np.roll(frame, dx, axis=1) for frame in (start, bouncing, end)]
        main.device.image = start
        main._restaurant_offset_x = dx
        arrivals = iter((bouncing, end))
        visited = []

        def loop(**kwargs):
            for _ in range(4):
                frame = start
                if main.device.clicks:
                    left, upper, right, lower = main.device.clicks[-1].button
                    assert 1040 + dx <= left <= right <= 1043 + dx
                    y1, y2 = (207, 217) if bottom else (397, 407)
                    assert y1 <= upper <= lower <= y2
                    frame = next(arrivals, end)
                main.device.image = frame
                visited.append(frame)
                yield frame

        main.loop = loop

        move = main.swipe_top_to_bottom if bottom else main.swipe_bottom_to_top
        assert move()
        assert len(visited) == 3 and main.device.image is end
        assert len(main.device.clicks) == 1
        assert not main.device.drags

    @image('island/restaurant/a6e35620', server='jp')
    def test_repeated_unaligned_cards_do_not_confirm_the_bottom_marker(self, main: IslandRestaurant):
        _, bottom = menu_endpoint_frames(main.device.image)
        bouncing = bottom.copy()
        bouncing[229:400, 583:1023] = bottom[208:379, 583:1023]
        main.device.image = bouncing
        main.loop = lambda **kwargs: [bouncing, bouncing, bouncing]

        assert not main.swipe_top_to_bottom()
        assert not main.device.clicks
        assert not main.device.drags

    @image('island/restaurant/a6e35620', server='jp')
    def test_loading_background_waits_for_a_ready_menu(self, main: IslandRestaurant):
        ready = main.device.image
        loading = np.zeros_like(ready)
        main.device.image = loading
        visited = []

        def loop(**kwargs):
            for frame in (loading, ready):
                main.device.image = frame
                visited.append(frame)
                yield frame

        main.loop = loop
        assert main.swipe_bottom_to_top()
        assert len(visited) == 2
        assert main.device.image is ready
        assert not main.device.clicks
        assert not main.device.drags

    @image('island/restaurant/66ef9055', server='jp')
    def test_full_menu_without_event(self, main: IslandRestaurant):
        items = main.scan_item_grid(main.restaurant_grid)
        actual = dict(in_restaurant=main.is_in_island_restaurant(), has_event=main.restaurant_has_event,
                      offset_x=main._restaurant_offset_x, event_buff=main.event_buff, items=[dict(
                          id=item.id, name=item.name, amount=item.amount,
                          tag=item.tag, button=item.button) for item in items])
        regions = [(entry['button'], 'item #{} id={} amount={} tag={}'.format(
            index, entry['id'], entry['amount'], entry['tag']))
            for index, entry in enumerate(actual['items'])]
        main.device.review(actual, regions)
        assert actual == {
            'event_buff': 0,
            'has_event': False,
            'offset_x': 0,
            'in_restaurant': True,
            'items': [
                {
                    'amount': 14,
                    'button': (583, 208, 666, 295),
                    'id': 3108,
                    'name': 'Berry_and_Orange_Dessert',
                    'tag': None,
                },
                {
                    'amount': 19,
                    'button': (672, 208, 755, 295),
                    'id': 3028,
                    'name': 'Strawberry_Charlotte',
                    'tag': None,
                },
                {
                    'amount': 14,
                    'button': (762, 208, 845, 295),
                    'id': 3118,
                    'name': 'Paella',
                    'tag': None,
                },
                {
                    'amount': 14,
                    'button': (852, 208, 935, 295),
                    'id': 3107,
                    'name': 'Orchard_Duo',
                    'tag': None,
                },
                {
                    'amount': 36,
                    'button': (941, 208, 1024, 295),
                    'id': 3025,
                    'name': 'Sticky_Rice_with_Mango',
                    'tag': None,
                },
                {
                    'amount': 168,
                    'button': (583, 300, 666, 387),
                    'id': 3026,
                    'name': 'Banana_Crêpe',
                    'tag': None,
                },
                {
                    'amount': 24,
                    'button': (672, 300, 755, 387),
                    'id': 3023,
                    'name': 'Corn_Cup',
                    'tag': None,
                },
                {
                    'amount': 53,
                    'button': (762, 300, 845, 387),
                    'id': 3106,
                    'name': 'Succulently_Sweet',
                    'tag': None,
                },
                {
                    'amount': 53,
                    'button': (852, 300, 935, 387),
                    'id': 3009,
                    'name': 'Apple_Pie',
                    'tag': None,
                },
                {
                    'amount': 29,
                    'button': (941, 300, 1024, 387),
                    'id': 3024,
                    'name': 'Orange_Pie',
                    'tag': None,
                },
            ],
        }

    @image('island/restaurant/4ea8bdac', server='jp')
    def test_menu_with_event(self, main: IslandRestaurant):
        items = main.scan_item_grid(main.restaurant_grid)
        actual = dict(in_restaurant=main.is_in_island_restaurant(), has_event=main.restaurant_has_event,
                      offset_x=main._restaurant_offset_x, event_buff=main.event_buff, items=[dict(
                          id=item.id, name=item.name, amount=item.amount,
                          tag=item.tag, button=item.button) for item in items])
        regions = [(entry['button'], 'item #{} id={} amount={} tag={}'.format(
            index, entry['id'], entry['amount'], entry['tag']))
            for index, entry in enumerate(actual['items'])]
        main.device.review(actual, regions)
        assert actual == {
            'event_buff': 20,
            'has_event': True,
            'in_restaurant': True,
            'offset_x': 150,
            'items': [
                {
                    'amount': 46,
                    'button': (733, 208, 816, 295),
                    'id': 3010,
                    'name': 'Strawberry_Milkshake',
                    'tag': None,
                },
                {
                    'amount': 13,
                    'button': (822, 208, 905, 295),
                    'id': 3007,
                    'name': 'Latte',
                    'tag': None,
                },
                {
                    'amount': 8,
                    'button': (912, 208, 995, 295),
                    'id': 3111,
                    'name': 'Morning_Light_Energy_Combo',
                    'tag': None,
                },
                {
                    'amount': 14,
                    'button': (1002, 208, 1085, 295),
                    'id': 3008,
                    'name': 'Citrus_Coffee',
                    'tag': None,
                },
                {
                    'amount': 33,
                    'button': (1091, 208, 1174, 295),
                    'id': 3005,
                    'name': 'Iced_Coffee',
                    'tag': 'bonus',
                },
                {
                    'amount': 54,
                    'button': (733, 300, 816, 387),
                    'id': 3059,
                    'name': 'Omelette',
                    'tag': None,
                },
                {
                    'amount': 1,
                    'button': (822, 300, 905, 387),
                    'id': 3112,
                    'name': 'The_Wake-Up_Call',
                    'tag': None,
                },
                {
                    'amount': 1,
                    'button': (912, 300, 995, 387),
                    'id': 3006,
                    'name': 'Cheese',
                    'tag': None,
                },
                {
                    'amount': 7,
                    'button': (1002, 300, 1085, 387),
                    'id': 3113,
                    'name': 'Fruity_&_Fruitier',
                    'tag': None,
                },
            ],
        }

    @image('island/restaurant/a6e35620', server='jp')
    def test_partial_menu_without_event(self, main: IslandRestaurant):
        items = main.scan_item_grid(main.restaurant_grid)
        actual = dict(in_restaurant=main.is_in_island_restaurant(), has_event=main.restaurant_has_event,
                      offset_x=main._restaurant_offset_x, event_buff=main.event_buff, items=[dict(
                          id=item.id, name=item.name, amount=item.amount,
                          tag=item.tag, button=item.button) for item in items])
        regions = [(entry['button'], 'item #{} id={} amount={} tag={}'.format(
            index, entry['id'], entry['amount'], entry['tag']))
            for index, entry in enumerate(actual['items'])]
        main.device.review(actual, regions)
        assert actual == {
            'event_buff': 0,
            'has_event': False,
            'offset_x': 0,
            'in_restaurant': True,
            'items': [
                {
                    'amount': 7,
                    'button': (583, 208, 666, 295),
                    'id': 3104,
                    'name': 'Colorful_Fruit_Paradise',
                    'tag': None,
                },
                {
                    'amount': 50,
                    'button': (672, 208, 755, 295),
                    'id': 3017,
                    'name': 'Apple_Juice',
                    'tag': None,
                },
                {
                    'amount': 17,
                    'button': (762, 208, 845, 295),
                    'id': 3020,
                    'name': 'Strawberry_Lemon_Drink',
                    'tag': None,
                },
                {
                    'amount': 17,
                    'button': (852, 208, 935, 295),
                    'id': 3103,
                    'name': 'Floral_and_Fruity',
                    'tag': None,
                },
                {
                    'amount': 138,
                    'button': (941, 208, 1024, 295),
                    'id': 3021,
                    'name': 'Lavender_Tea',
                    'tag': None,
                },
                {
                    'amount': 3,
                    'button': (583, 300, 666, 387),
                    'id': 4014,
                    'name': 'Chrysanthemum_Tea',
                    'tag': None,
                },
                {
                    'amount': 10,
                    'button': (672, 300, 755, 387),
                    'id': 3018,
                    'name': 'Banana_and_Mango_Juice',
                    'tag': None,
                },
            ],
        }


class TestMenuCN:
    @image('island/restaurant/8a146fdb', server='cn')
    def test_items_when_restaurant_page_not_detected(self, main: IslandRestaurant):
        items = main.scan_item_grid(main.restaurant_grid)
        actual = dict(in_restaurant=main.is_in_island_restaurant(), has_event=main.restaurant_has_event,
                      offset_x=main._restaurant_offset_x, event_buff=main.event_buff, items=[dict(
                          id=item.id, name=item.name, amount=item.amount,
                          tag=item.tag, button=item.button) for item in items])
        regions = [(entry['button'], 'item #{} id={} amount={} tag={}'.format(
            index, entry['id'], entry['amount'], entry['tag']))
            for index, entry in enumerate(actual['items'])]
        main.device.review(actual, regions)
        assert actual == {
            'event_buff': 0,
            'has_event': False,
            'offset_x': 0,
            'in_restaurant': False,
            'items': [
                {
                    'amount': 4,
                    'button': (583, 208, 666, 295),
                    'id': 3120,
                    'name': "Buddha's_Temptation",
                    'tag': None,
                },
                {
                    'amount': 14,
                    'button': (672, 208, 755, 295),
                    'id': 3101,
                    'name': 'Classic_Tofu_Combo',
                    'tag': None,
                },
                {
                    'amount': 6,
                    'button': (762, 208, 845, 295),
                    'id': 3102,
                    'name': 'Hearty_Meal',
                    'tag': None,
                },
                {
                    'amount': 11,
                    'button': (852, 208, 935, 295),
                    'id': 3014,
                    'name': 'Cabbage_and_Tofu_Soup',
                    'tag': None,
                },
                {
                    'amount': 4,
                    'button': (941, 208, 1024, 295),
                    'id': 3013,
                    'name': 'Omurice',
                    'tag': None,
                },
                {
                    'amount': 23,
                    'button': (583, 300, 666, 387),
                    'id': 3011,
                    'name': 'Tofu',
                    'tag': None,
                },
                {
                    'amount': 26,
                    'button': (672, 300, 755, 387),
                    'id': 4039,
                    'name': 'Amaranth_Onigiri',
                    'tag': None,
                },
                {
                    'amount': 4,
                    'button': (762, 300, 845, 387),
                    'id': 3012,
                    'name': 'Tofu_with_Minced_Meat',
                    'tag': None,
                },
                {
                    'amount': 3,
                    'button': (852, 300, 935, 387),
                    'id': 4040,
                    'name': 'Tomato_and_Egg_Stir-Fry',
                    'tag': None,
                },
            ],
        }


class RestaurantConfig:
    def __init__(self, values):
        self.values = values

    def cross_get(self, key, default=None):
        return self.values.get(key, default)


class TestSellPlanReporting:
    def test_sell_plan_logs_configured_menu_and_actual_plan(self, caplog):
        restaurant = object.__new__(IslandRestaurant)
        restaurant.config = RestaurantConfig({
            'IslandBusiness.IslandRestaurant.KoiMenu': '3006: 2',
            'IslandProduction.IslandProduction.HardFloorItems': '',
            'IslandOrder.IslandOrder.StuckSeasonOrderId': 0,
        })
        restaurant.working_restaurant_id = 601
        restaurant.restaurant_capacity = {601: 6}
        restaurant.restaurant_quantity = {601: 1}
        restaurant.event_buff = 0
        restaurant.scan_all_items = lambda: [
            SimpleNamespace(id=3006, amount=6, price=90, tag=None),
        ]

        with caplog.at_level('INFO', logger='alas'):
            restaurant.get_sell_plan()

        name = item_name(3006)
        assert 'Restaurant configured menu' in caplog.text
        assert f'{name} (3006) x2' in caplog.text
        assert 'Restaurant sell plan' in caplog.text
        assert f'{name} (3006) (stock 6, sell 6)' in caplog.text

    def test_unknown_ocr_item_keeps_detected_name(self):
        item = SimpleNamespace(id=0, name='UnknownTemplate', amount=3, tag=None)

        assert restaurant_item_log_text(item) == 'UnknownTemplate (stock 3)'
