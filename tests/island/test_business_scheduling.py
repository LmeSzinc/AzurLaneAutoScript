from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from module.base.button import Button
import module.island.business as business
import module.island_handler.restaurant as restaurant


NOW = datetime(2026, 10, 29, 10, 0, 0)


class FixedDateTime:
    @classmethod
    def now(cls):
        return NOW


class FakeButton:
    def crop(self, area):
        return self


def make_business(monkeypatch, states, outcomes, midnight_offsets):
    restaurant_ids = tuple(business.RESTAURANT_IDS)
    states = {restaurant_id: states.get(restaurant_id, 'skip')
              for restaurant_id in restaurant_ids}
    monkeypatch.setattr(business, 'datetime', FixedDateTime)
    monkeypatch.setattr(business.IslandBusiness, 'restaurant_buttons',
                        [(restaurant_id, FakeButton()) for restaurant_id in restaurant_ids])
    offsets = iter(midnight_offsets)
    monkeypatch.setattr(
        business,
        'get_server_next_update',
        lambda _: NOW + next(offsets),
    )

    main = object.__new__(business.IslandBusiness)
    state = SimpleNamespace(index=0, flags=[], delays=[])
    main.config = SimpleNamespace(task_delay=lambda target: state.delays.append(target))
    main.skip_restaurant = {
        restaurant_id: states[restaurant_id] == 'skip'
        for restaurant_id in restaurant_ids
    }
    main.device = SimpleNamespace(click=lambda button: None)
    main.loop = lambda **kwargs: [0]
    main.ui_ensure = lambda *args, **kwargs: None
    main.island_manage_side_navbar_ensure = lambda **kwargs: None
    main.handle_restaurant_popup = lambda: None
    main.restaurant_swipe_to_top = lambda: True
    main.restaurant_swipe_to_bottom = lambda: True
    main.ui_back = lambda *args, **kwargs: None
    main._wait_for_restaurant_list = lambda visible_count: True
    main.current_restaurant_button = lambda: (
        FakeButton() if state.index < len(restaurant_ids) else None
    )
    main.get_restaurant_id = lambda button: restaurant_ids[state.index]
    main.get_restaurant_button = lambda restaurant_id: FakeButton()
    main.next_restaurant = lambda: setattr(state, 'index', state.index + 1)
    main.is_restaurant_running = lambda button: states[restaurant_ids[state.index]] == 'running'
    main.is_restaurant_resting = lambda button: states[restaurant_ids[state.index]] == 'resting'
    main.appear = lambda button, **kwargs: False
    main.restaurant_layout_ready = lambda: True

    def fake_restaurant_run(module):
        restaurant_id = module.working_restaurant_id
        state.flags.append((restaurant_id, module.waitress_occupied))
        outcome = outcomes[restaurant_id]
        if outcome == 'occupied':
            module.waitress_occupied = True
        return outcome == 'success'

    monkeypatch.setattr(restaurant.IslandRestaurant, 'run', fake_restaurant_run)
    return main, state


def test_occupied_failure_schedules_eight_hour_retry(monkeypatch):
    main, state = make_business(
        monkeypatch,
        {601: 'ready'},
        {601: 'occupied'},
        [timedelta(hours=12)],
    )

    main.run()

    assert state.delays == [NOW + timedelta(hours=8)]
    assert state.flags == [(601, False)]


def test_occupied_retry_keeps_earlier_daily_deadline(monkeypatch):
    main, state = make_business(
        monkeypatch,
        {601: 'ready'},
        {601: 'occupied'},
        [timedelta(hours=4)],
    )

    main.run()

    assert state.delays == [NOW + timedelta(hours=4)]


def test_ordinary_failure_keeps_midnight_deadline(monkeypatch):
    main, state = make_business(
        monkeypatch,
        {601: 'ready'},
        {601: 'failed'},
        [timedelta(hours=12)],
    )

    main.run()

    assert state.delays == [NOW + timedelta(hours=12)]
    assert state.flags == [(601, False)]


def test_running_restaurant_earlier_completion_wins_over_occupied_retry(monkeypatch):
    main, state = make_business(
        monkeypatch,
        {601: 'running', 602: 'ready'},
        {601: 'failed', 602: 'occupied'},
        [timedelta(hours=12), timedelta(hours=12)],
    )
    main.get_remain_time = {601: timedelta(hours=2)}.__getitem__

    main.run()

    assert state.delays == [NOW + timedelta(hours=2)]
    assert state.flags == [(602, False)]


def test_busy_flag_resets_before_each_restaurant(monkeypatch):
    main, state = make_business(
        monkeypatch,
        {601: 'ready', 602: 'ready'},
        {601: 'occupied', 602: 'failed'},
        [timedelta(hours=12), timedelta(hours=4)],
    )

    main.run()

    assert state.delays == [NOW + timedelta(hours=4)]
    assert state.flags == [(601, False), (602, False)]


def test_menu_layout_is_cached_until_the_next_restaurant(monkeypatch):
    main, _ = make_business(monkeypatch, {601: 'ready', 602: 'ready'}, {},
                            [timedelta(hours=12), timedelta(hours=12)])
    event_checks = []
    origins = []

    def appear(button, **kwargs):
        if button == restaurant.ISLAND_RESTAURANT_EVENT_CHECK:
            event_checks.append(main.working_restaurant_id)
            return main.working_restaurant_id == 602
        return False

    def read_menu(module):
        grid = module.restaurant_grid
        module.device.image = object()
        assert module.restaurant_grid is grid
        origins.append((module._restaurant_offset_x, tuple(grid.origin)))
        return True

    main.appear = appear
    monkeypatch.setattr(restaurant.IslandRestaurant, 'run', read_menu)
    main.run()

    assert event_checks == [601, 602]
    assert origins == [(0, (583, 208)), (150, (733, 208))]


def test_entrance_click_relocates_the_same_restaurant(monkeypatch):
    main, state = make_business(
        monkeypatch, {601: 'ready'}, {601: 'success'}, [timedelta(hours=12)])
    original_area = (210, 88, 1203, 249)
    live_area = (210, 108, 1203, 269)
    buttons = iter(Button(area=area, color=(), button=area, name='RESTAURANT_601')
                   for area in (original_area, live_area))
    clicked = []
    appearances = iter((True, False, True))
    main.loop = lambda **kwargs: range(2)
    main.appear = lambda *args, **kwargs: next(appearances, True)
    main.device.click = clicked.append

    main.get_restaurant_button = lambda restaurant_id: next(buttons)
    main.run()

    assert [button.area for button in clicked] == [(1004, 192, 1160, 228)]
    assert state.flags == [(601, False)]


def restaurant_cards(frame):
    if frame is None:
        return []
    identity, y = frame
    area = (210, y, 1203, y + 161)
    return [(identity, Button(area=area, color=(), button=area, name=f'RESTAURANT_{identity}'))]


@pytest.mark.parametrize('cards_load', [True, False], ids=['reordered', 'timeout'])
def test_return_waits_for_cards_after_the_manage_page_appears(monkeypatch, cards_load):
    main, state = make_business(
        monkeypatch, {601: 'ready', 602: 'running'}, {601: 'success'}, [timedelta(hours=12)] * 2,
    )
    monkeypatch.setattr(business, 'RESTAURANT_IDS', (601, 602))
    del main.current_restaurant_button, main.get_restaurant_id, main.get_restaurant_button
    del main.next_restaurant, main._wait_for_restaurant_list
    original = restaurant_cards((601, 88)) + restaurant_cards((602, 265))
    reordered = restaurant_cards((602, 88)) + restaurant_cards((601, 265))
    moving = [(identity, button.move((0, 10))) for identity, button in reordered]
    frames = [[], original[:1], original[:1], original, reordered, moving, reordered, reordered]
    screenshots = iter(frames if cards_load else [[], [], []])
    main.restaurant_buttons = original
    main.is_restaurant_running = lambda button: button.name == 'RESTAURANT_602'
    main.get_remain_time = {602: timedelta(hours=1)}.__getitem__
    main.config.task_delay = lambda **kwargs: state.delays.append(kwargs)

    def ui_back(check_button):
        assert check_button is business.page_island_manage.check_button
        main.restaurant_buttons = []
        main.appear = lambda *args, **kwargs: True

    def loop(skip_first=True, **kwargs):
        if skip_first:
            yield
        for cards in screenshots:
            main.restaurant_buttons = cards
            yield

    main.ui_back = ui_back
    main.loop = loop
    main.run()

    assert state.flags == [(601, False)]
    if cards_load:
        assert state.delays == [dict(target=NOW + timedelta(hours=1))]
    else:
        assert state.delays == [dict(success=False, target=NOW + timedelta(hours=8))]
    assert list(screenshots) == []


@pytest.mark.parametrize('bottom,frames,expected', [
    (False, [(603, 85), (603, 91), (603, 88), (603, 88)], True),
    (False, [(603, 88), (604, 88), (604, 88)], True),
    (True, [(601, 525), (601, 522), (601, 522)], True),
    (False, [(603, 98)] * 3, False),
    (False, [(603, 88), (604, 88), (603, 88)], False),
    (True, [None] * 3, False),
])
def test_list_navigation_checks_the_named_complete_edge_after_swiping(bottom, frames, expected):
    main = object.__new__(business.IslandBusiness)
    operations = []
    main.device = SimpleNamespace(image=None, swipe_vector=lambda vector, **kwargs: operations.append(vector))
    main.index, main.shifted = 2, not bottom
    reads = []

    def loop(**kwargs):
        for frame in frames:
            assert operations
            main.device.image = object()
            main.restaurant_buttons = restaurant_cards(frame)
            reads.append(frame)
            yield main.device.image

    main.loop = loop
    assert main._restaurant_swipe_to_end(bottom) is expected
    assert operations and all(vector == (0, -500 if bottom else 500) for vector in operations)
    if expected:
        assert reads == frames
        assert len(operations) == 1
        assert main.index == 0
        assert main.shifted is bottom
    else:
        assert 1 <= len(operations) <= 3
        assert reads == frames * len(operations)
        assert main.index == 2
        assert main.shifted is not bottom
