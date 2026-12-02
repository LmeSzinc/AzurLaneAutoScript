from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.base.button import Button
from module.island.assets import (
    ISLAND_ORDER_ACCEPT,
    ISLAND_ORDER_COOLDOWN_SPEED_UP,
    ISLAND_ORDER_REJECT,
    ISLAND_ORDER_REQUIREMENTS_CHECK,
    ISLAND_ORDER_SPEED_UP_CLOSE,
)
from module.island.order import IslandOrder
from module.island.ui import IslandUI


def make_order(monkeypatch, panels, selected_from=0):
    state = SimpleNamespace(now=100.0, frame=-1, clicks=[])
    monkeypatch.setattr('module.base.timer.time', lambda: state.now)
    monkeypatch.setattr(Button, 'match', lambda button, image, **kwargs: button in image)
    monkeypatch.setattr(Button, 'match_template_color', Button.match)
    monkeypatch.setattr(IslandUI, 'handle_island_additional', lambda self: False)
    main = object.__new__(IslandOrder)
    main.interval_timer = {}
    main.next_runtime = []

    def screenshot():
        state.now += 0.25
        state.frame += 1
        assert state.now < 150, 'Order operation did not stop within 50 seconds'
        main.device.image = panels[min(state.frame, len(panels) - 1)]

    main.device = SimpleNamespace(
        image=panels[0],
        screenshot=screenshot,
        click=lambda button: state.clicks.append((state.frame, button)),
        stuck_record_add=lambda button: None,
    )
    main.is_order_selected = lambda button: state.frame >= selected_from

    def cooldown_ocr(image):
        assert ISLAND_ORDER_COOLDOWN_SPEED_UP in image
        return timedelta(seconds=27)

    monkeypatch.setattr(IslandOrder, 'cooldown_time_ocr', property(
        lambda self: SimpleNamespace(ocr=cooldown_ocr)))
    return main, state


@pytest.mark.parametrize('panel', [ISLAND_ORDER_REQUIREMENTS_CHECK, ISLAND_ORDER_COOLDOWN_SPEED_UP])
def test_click_order_waits_for_target_selection(monkeypatch, panel):
    main, state = make_order(monkeypatch, [{panel}], selected_from=4)
    target = object()

    assert main.click_order(target) is True
    assert state.frame == 4
    assert state.clicks == [(0, target)]


def test_click_order_retries_wrong_type_and_reports_timeout(monkeypatch):
    main, state = make_order(monkeypatch, [{ISLAND_ORDER_ACCEPT}])
    target = object()

    assert main.click_order(target, is_urgent=True) is False
    assert len(state.clicks) >= 3
    assert all(button is target for _, button in state.clicks)
    assert state.now >= 105


def test_cooldown_check_reuses_selected_frame(monkeypatch):
    cooldown = {ISLAND_ORDER_COOLDOWN_SPEED_UP}
    main, _ = make_order(monkeypatch, [cooldown, cooldown, {ISLAND_ORDER_REQUIREMENTS_CHECK}])
    match = Mock(wraps=ISLAND_ORDER_COOLDOWN_SPEED_UP.match)
    monkeypatch.setattr(ISLAND_ORDER_COOLDOWN_SPEED_UP, 'match', match)

    assert main.click_order(object())
    assert main.handle_order_cooldown()
    assert match.call_count == 1

    main.device.screenshot()
    assert not main.handle_order_cooldown()
    assert match.call_count == 2


def test_execute_order_does_not_read_unconfirmed_requirements():
    main = object.__new__(IslandOrder)
    main.handle_island_additional = lambda: False
    main.handle_info_bar = lambda: False
    main.click_order = lambda *args, **kwargs: False
    main.appear = lambda *args, **kwargs: pytest.fail('Unconfirmed order panel inspected')
    main.scan_current_order_requirements = lambda: pytest.fail('Unconfirmed requirements scanned')

    assert main.execute_order(object()) is False


def test_cooldown_fallback_does_not_read_unconfirmed_panel(monkeypatch):
    main = object.__new__(IslandOrder)
    delays = []
    main.config = SimpleNamespace(task_delay=lambda **kwargs: delays.append(kwargs))
    main.device = SimpleNamespace(image=object())
    main.ui_ensure = lambda page: None
    main.detect_all_orders = lambda: None
    main.run_any_order = lambda: False
    main.season_orders = [object()]
    main.regular_cooldown_orders = [object()]
    main.get_order_remain_time = lambda button: timedelta(0)
    main.click_order = lambda button: False
    monkeypatch.setattr(IslandOrder, 'cooldown_time_ocr', property(
        lambda self: pytest.fail('Unconfirmed cooldown scanned')))

    main.run()

    assert main.next_runtime == []
    assert delays == [{'server_update': True}]


def test_reject_order_waits_for_cooldown_without_clicking_stale_requirements(monkeypatch):
    requirements = {ISLAND_ORDER_REQUIREMENTS_CHECK, ISLAND_ORDER_REJECT}
    cooldown = {ISLAND_ORDER_COOLDOWN_SPEED_UP}
    main, state = make_order(monkeypatch, [requirements] * 9 + [cooldown])

    assert main.reject_order() == timedelta(seconds=27)
    assert state.now >= 102
    assert [button for _, button in state.clicks] == [ISLAND_ORDER_REJECT]


def test_reject_order_closes_speedup_popup_before_reading_cooldown(monkeypatch):
    main, state = make_order(monkeypatch, [
        {ISLAND_ORDER_SPEED_UP_CLOSE},
        {ISLAND_ORDER_COOLDOWN_SPEED_UP},
    ])

    assert main.reject_order() == timedelta(seconds=27)
    assert [button for _, button in state.clicks] == [ISLAND_ORDER_SPEED_UP_CLOSE]


def test_reject_order_times_out_when_click_has_no_effect(monkeypatch):
    main, state = make_order(monkeypatch, [
        {ISLAND_ORDER_REQUIREMENTS_CHECK, ISLAND_ORDER_REJECT},
    ])

    assert main.reject_order() is None
    assert [button for _, button in state.clicks] == [ISLAND_ORDER_REJECT]
    assert 120 <= state.now < 125


def test_execute_order_retries_failed_rejection_later():
    main = object.__new__(IslandOrder)
    main.config = SimpleNamespace(Scheduler_ServerUpdate='00:00')
    main.handle_island_additional = lambda: False
    main.handle_info_bar = lambda: False
    main.click_order = lambda *args, **kwargs: True
    main.handle_order_cooldown = lambda: False
    main.scan_current_order_requirements = lambda: {2000: (0, 1, -1)}
    main.is_order_satisfied = lambda *args, **kwargs: False
    main.reject_order = lambda: None
    main.next_runtime = []
    started = datetime.now()

    assert main.execute_order(object()) is False
    assert len(main.next_runtime) == 1
    assert started + timedelta(minutes=1) <= main.next_runtime[0] <= datetime.now() + timedelta(minutes=1)


def test_submit_order_refreshes_stale_requirements_before_clicking(monkeypatch):
    main, state = make_order(monkeypatch, [{ISLAND_ORDER_COOLDOWN_SPEED_UP}])
    main.device.image = {ISLAND_ORDER_REQUIREMENTS_CHECK, ISLAND_ORDER_ACCEPT}
    started = datetime.now()

    assert main.submit_order() is False
    assert state.clicks == []
    assert len(main.next_runtime) == 1
    assert started + timedelta(seconds=27) <= main.next_runtime[0] <= datetime.now() + timedelta(seconds=27)
