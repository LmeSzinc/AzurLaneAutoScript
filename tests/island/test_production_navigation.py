from types import SimpleNamespace

import numpy as np
import pytest

import module.base.timer as timer_module
from module.config.config import AzurLaneConfig, TaskEnd
from module.island.data import DIC_ISLAND_PRODUCTION_PLACE
from module.island.production import IslandProduction
from module.ui.page import page_island_manage


def frame(y=120, names=(201, 401, 402, 501), popup=None, tab=0):
    return SimpleNamespace(y=y, names=names, popup=popup, tab=tab)


def production_list(monkeypatch, frames, after_drag=None, control='MaaTouch'):
    main = object.__new__(IslandProduction)
    main.interval_timer = {}
    state = SimpleNamespace(frames=frames, index=0, elapsed=0., drags=[], clicks=[], removed=[], delays=[])
    monkeypatch.setattr(timer_module, 'time', lambda: 100 + state.elapsed)
    production_tab = SimpleNamespace(name='PRODUCTION_TAB')

    def current():
        return state.frames[min(state.index, len(state.frames) - 1)]

    def screenshot():
        state.index += 1
        state.elapsed = round(state.elapsed + 0.2, 2)
        main.device.image = object()
        return main.device.image

    def drag(start, end, **kwargs):
        state.drags.append((start, end, kwargs))
        if after_drag is not None:
            state.frames = after_drag
            state.index = -1

    def click(button):
        state.clicks.append(button.name)
        if button is production_tab:
            current().tab = 0

    def names():
        return list(current().names) if current().tab == 0 else []

    main.device = SimpleNamespace(image=object(), screenshot=screenshot, drag=drag, click=click,
                                  config=SimpleNamespace(Emulator_ControlMethod=control),
                                  click_record_remove=state.removed.append)
    main._get_tabs = lambda: np.array([(0., current().y - 69 + row * 183.5) for row in range(len(names()) // 2)])
    main.get_production_codename = names
    main.is_enter_window_shown = lambda: current().popup == 'entry'
    main.is_island_get_items = lambda: current().popup == 'reward'
    main.is_island_level_up = lambda: False
    main.appear = lambda *args, **kwargs: False
    main.ui_page_appear = lambda *args, **kwargs: current().popup is None
    main._island_manage_side_navbar = SimpleNamespace(grids=SimpleNamespace(buttons=[production_tab]),
                                                      get_active=lambda main: current().tab)
    main.config = SimpleNamespace(task_delay=lambda **kw: state.delays.append(kw), task_stop=AzurLaneConfig.task_stop)
    return main, state


def test_readable_page_is_reused_and_small_residual_motion_uses_current_coordinates(monkeypatch):
    main, state = production_list(monkeypatch, [frame(240)], after_drag=[frame(180), frame(160), frame(158)])
    main._production_loaded = True
    assert main.handle_production_loading()
    assert state.elapsed == 0

    assert main.next_page()

    assert state.index == 2
    slot = DIC_ISLAND_PRODUCTION_PLACE[201]['slot'][0]
    assert main._get_production_slot_button(slot).area == (254, 217, 340, 303)
    assert state.removed == ['PRODUCTION_NEXT_PAGE_SWIPE']


@pytest.mark.parametrize('following, progressed', [
    (frame(118), False),
    (frame(names=(502, 601, 602, 603)), True),
])
def test_scroll_history_distinguishes_jitter_from_a_new_page(monkeypatch, following, progressed):
    main, state = production_list(monkeypatch, [frame()], after_drag=[following])

    assert main.next_page()
    assert bool(state.removed) is progressed


def test_loading_keeps_the_positions_of_buildings_with_readable_names(monkeypatch):
    main, _ = production_list(monkeypatch, [frame(names=(None, 401, 402, 501)),
                                            frame(names=(201, None, 402, 501))])
    main._production_loaded = True

    assert main.handle_production_loading()
    assert set(main.slot_grids) == {201, 402, 501}
    assert main.slot_grids[501].buttons[0].area == (793, 363, 879, 449)


@pytest.mark.parametrize('reverse, names, positions', [
    (True, (101, 102, 201, 401), [140, 140, 140, 140, 70]),
    (False, (604, 703, 704, 705, 706, 901), [111, 119, 123]),
])
def test_boundary_accepts_the_rebound_then_stops_without_another_drag(monkeypatch, reverse, names, positions):
    main, state = production_list(monkeypatch, [frame()] + [frame(y, names) for y in positions])
    main._production_loaded = True

    assert main.handle_production_loading(skip_first=False, after_drag=True)
    assert main.production_grid.origin[1] == positions[-1]
    assert (main.prev_page if reverse else main.next_page)() is False
    assert state.drags == []


def test_page_entry_dismisses_the_window_before_switching_tabs(monkeypatch):
    main, state = production_list(monkeypatch, [frame(popup='entry', tab=1), frame(tab=1)])

    main.ensure_island_production_page()

    assert state.clicks == ['ISLAND_CLICK_SAFE_AREA', 'PRODUCTION_TAB']
    assert main.production_names == [201, 401, 402, 501]


def test_island_home_entry_waits_for_the_production_list_to_settle(monkeypatch):
    main, state = production_list(monkeypatch, [frame(names=()), frame(145), frame(130)])
    main._production_loaded = True
    entries = []

    def enter(page):
        entries.append(page)
        main.device.screenshot()

    main.ui_page_appear = lambda *args, **kwargs: state.index > 0
    main.ui_ensure = enter

    main.ensure_island_production_page()

    assert entries == [page_island_manage]
    assert main._production_loaded
    assert main.production_grid.origin[1] == 130
    assert state.drags == []


@pytest.mark.parametrize('reverse, control, dy, hold', [(False, 'MaaTouch', -372, 0.55), (True, 'ADB', 465, 0)])
def test_swipe_recovers_on_the_same_page_after_release(monkeypatch, reverse, control, dy, hold):
    # The list stays blank for over six seconds, then an entry window appears while it loads.
    following = [frame(names=())] * 32 + [frame(popup='entry'), frame(145)]
    main, state = production_list(monkeypatch, [frame()], after_drag=following, control=control)

    assert (main.prev_page if reverse else main.next_page)()

    (start, end, options), = state.drags
    assert end[1] - start[1] == dy
    assert all(682 < x < 731 for x, _ in (start, end))
    assert options['hold_duration'] == hold
    assert state.clicks == ['ISLAND_CLICK_SAFE_AREA']
    assert main.production_grid.origin[1] == 145


def test_unreadable_buildings_defer_the_task_without_swiping(monkeypatch):
    main, state = production_list(monkeypatch, [frame(names=(None,) * 4)])

    with pytest.raises(TaskEnd):
        main.next_page()

    assert state.drags == state.clicks == []
    assert state.delays == [{'success': False}]


def test_persistent_reward_after_release_retries_only_the_popup(monkeypatch):
    main, state = production_list(monkeypatch, [frame()], after_drag=[frame(popup='reward')])

    with pytest.raises(TaskEnd):
        main.next_page()

    assert len(state.drags) == 1
    assert state.delays == [{'success': False}]
    assert set(state.clicks) == {'ISLAND_CLICK_SAFE_AREA'}
    # The device stops a sequence of twelve clicks on the same button.
    assert 1 < len(state.clicks) < 12


def test_dispatch_click_uses_the_slot_position_when_the_overview_returns(monkeypatch):
    names = (101, 102, 201, 401)
    main, _ = production_list(monkeypatch, [frame(150, names, popup='entry'), frame(130, names)])
    clicks = []
    main.config = SimpleNamespace(IslandProduction_UseWorkerjuuByDefault=True)
    main.device.click = lambda button: clicks.append(button.area)
    main.is_in_island_dock = lambda: bool(clicks)
    main.appear_then_click = lambda *args, **kwargs: False
    main.match_template_color = main.ui_page_appear
    main.island_dock_select_workerjuu = lambda: None
    main.island_dock_quit = lambda: None

    main.dispatch_slot(DIC_ISLAND_PRODUCTION_PLACE[101]['slot'][0])

    assert clicks == [(254, 189, 340, 275)]


@pytest.mark.parametrize('operation', ['claim', 'dispatch'])
def test_next_slot_is_checked_at_its_current_position_after_a_window_closes(monkeypatch, operation):
    names = (101, 102, 201, 401)
    main, _ = production_list(monkeypatch, [frame(150, names), frame(130, names)])
    slots = DIC_ISLAND_PRODUCTION_PLACE[101]['slot'][:2]
    checked = []

    def check(button):
        if button.name in ('101_SLOT_GRID_0_0', '101_SLOT_GRID_1_0'):
            checked.append(button.area)
            return True
        return False

    if operation == 'dispatch':
        main.is_slot_empty = check
        main.dispatch_slot = lambda slot_id: main.device.screenshot()
        main.dispatch_place(101, slots_to_check=set(slots))
    else:
        main.claimed_slots = set()
        main.slot_finish_time = {}
        main.is_slot_finished = check
        main.is_slot_empty = lambda button: False
        main.claim_slot_reward = lambda button, slot_id: main.device.screenshot()
        main.claim_reward_in_page()
        assert main.claimed_slots == set(slots)

    assert checked == [(254, 209, 340, 295), (349, 189, 435, 275)]
