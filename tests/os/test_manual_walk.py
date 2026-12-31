from functools import partial
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import numpy as np
import pytest

import module.os.fleet as fleet
from module.combat.assets import GET_ITEMS_1, GET_ITEMS_2, GET_ITEMS_3
from module.combat.combat import Combat as BaseCombat
from module.daemon.os_daemon import AzurLaneDaemon
from module.exception import RequestHumanTakeover
from module.handler.assets import STORY_SKIP_3
from module.map.camera import Camera
from module.map_detection.os_grid import OSGrid
from module.map_detection.utils_assets import ASSETS
from module.os.radar import Radar
from module.os_handler.assets import CLICK_SAFE_AREA
from module.retire.assets import RETIRE_APPEAR_1, RETIRE_APPEAR_3

STABLE_MAP = ['map'] * 4


@pytest.fixture
def frame_clock(monkeypatch):
    import module.base.timer as timer
    clock = SimpleNamespace(now=100.)
    monkeypatch.setattr(timer, 'time', lambda: clock.now)
    return clock


@pytest.fixture
def manual(frame_clock):
    return partial(_manual, frame_clock)


def _manual(clock, frames, interval=1., cls=fleet.OSFleet):
    main = object.__new__(cls)
    frames = iter(frames)
    main.device = Mock(image='map')
    main.device.screenshot.side_effect = lambda: setattr(main.device, 'image', 'map')
    main.fleet_show_index = 1
    main.view = MagicMock(backend=SimpleNamespace(lower_edge=None, upper_edge=None))
    main.update_os = Mock(return_value=None)
    for name in ('handle_retirement', 'handle_os_game_tips', 'appear_then_click', 'interval_clear',
                 'combat', 'os_shop_buy', 'ui_back'):
        setattr(main, name, Mock(return_value=False))

    def loop(skip_first=True):
        if skip_first:
            yield main.device.image
        for frame in frames:
            clock.now += interval
            main.device.image = frame
            yield frame

    main.loop = loop
    main.combat.side_effect = lambda **kw: setattr(main.device, 'image', 'map')
    main.info_bar_count = lambda: int(main.device.image in ('blocked', 'reward_tip'))
    main.walk_grid_offset = Mock(return_value=(53, 60))
    main.handle_map_get_items = lambda **kw: main.device.image == 'map_get_items'
    main.handle_map_archives = lambda **kw: main.device.image == 'map_archives'
    main.handle_guild_popup_cancel = lambda: False
    main.handle_ash_popup = lambda: main.device.image == 'ash_popup'
    main.handle_urgent_commission = lambda **kw: False

    main.handle_story_skip = lambda: main.device.image == 'story_skip'
    main.combat_appear = lambda: main.device.image == 'battle'
    main.enemy_searching_appear = lambda: main.device.image == 'searching'
    main.retirement_appear = lambda: main.device.image == 'dock_full'
    main.appear = lambda button, **kw: button is fleet.PORT_SUPPLY_CHECK and main.device.image == 'shop'
    main.tb_message_appear = lambda: main.device.image == 'tb'
    main.is_in_map = lambda: main.device.image in ('map', 'moving', 'searching', 'reward_tip', 'blocked', 'tb')
    main.match_template_color = lambda *a, **kw: main.is_in_map()
    main.walk_badge_appear = lambda: int(main.device.image == 'moving')
    return main


def _daemon(manual, frames, contacts=((0, -1),), emp=False):
    main = manual(frames, cls=AzurLaneDaemon)
    main.config = MagicMock()
    main._nearest_object_click_timer = fleet.Timer(2)
    main.convert_radar_to_local = Mock(side_effect=lambda location: location)
    scans = iter(contacts)

    def scan():
        main.radar = Radar(main.config)
        location = next(scans)
        if location is not None:
            main.radar[location].is_question = True

    main.predict_radar = scan
    appear = main.appear

    def daemon_appear(button, **kwargs):
        if button is fleet.MAP_GOTO_GLOBE:
            return True
        if button is fleet.FLEET_EMP_DEBUFF:
            return emp
        return appear(button, **kwargs)

    main.appear = daemon_appear
    return main


class TestOSGotoWaitFor:
    def test_reject_destination_instead_of_interaction_before_click(self, manual):
        main = manual([])
        with pytest.raises(ValueError, match='Unknown manual walk condition: mechanism'):
            main.os_goto('target', wait_for='mechanism')
        main.device.click.assert_not_called()

    def test_stop_only_checks_movement_through_dialogue_and_rewards(self, manual):
        main = manual(['moving', 'story_skip', 'map_get_items'] + STABLE_MAP)
        assert main.os_goto('target') == 'stopped'

    def test_incidental_popups_without_reward_require_rescan(self, manual):
        main = manual(['moving', 'ash_popup', 'map_archives'] + ['map'] * 6)
        assert main.os_goto('target', wait_for='get_items') == 'recheck'
        main.device.click.assert_called_once_with('target')


class TestOSGotoMovement:
    @pytest.mark.parametrize('route', [
        ['moving'] * 50,
        ['moving', 'map', 'moving', 'map', 'loading'],
        ['moving', 'map', 'map', 'searching', 'searching'],
    ])
    def test_wait_for_stable_sea_after_last_interruption(self, manual, frame_clock, route):
        frames = route + STABLE_MAP
        main = manual(frames)
        assert main.os_goto('target') == 'stopped'
        assert frame_clock.now == 100 + len(frames)
        main.device.click.assert_called_once_with('target')

    def test_abyssal_scan_with_info_bar_does_not_abort_movement(self, manual):
        main = manual(['moving', 'searching', 'battle'] + STABLE_MAP)
        main.info_bar_count = lambda: int(main.device.image == 'searching')
        assert main.os_goto('target', wait_for='combat') == 'combat'
        main.device.click.assert_called_once_with('target')

    def test_dimmed_map_breaks_idle_and_grid_comparison(self, manual):
        main = manual(['map', 'dimmed'] + STABLE_MAP)
        main.is_in_map = lambda: True
        main.match_template_color = lambda *a, **kw: main.device.image != 'dimmed'
        main.walk_grid_offset.side_effect = [(53, 60)] + [(53, 23)] * 4
        assert main.os_goto('target') == 'recheck'

    @pytest.mark.parametrize('offsets,result', [
        ([(54, 60), (54, 23)] + [(54, 23), (55, 24)] * 2, 'stopped'),
        ([(68, 56), (69, 58)] * 2, 'recheck'),
    ])
    def test_distinguish_camera_scroll_from_stationary_jitter(self, manual, offsets, result):
        main = manual(['map'] * len(offsets))
        main.walk_grid_offset.side_effect = offsets
        assert main.os_goto('target') == result
        main.device.click.assert_called_once_with('target')


class TestOSGotoIdleTimeout:
    @pytest.mark.parametrize('interval,frames', [(0.25, 18), (3., 4)])
    def test_idle_needs_both_time_and_clear_frames(self, manual, frame_clock, interval, frames):
        main = manual(['map'] * frames, interval=interval)
        assert main.os_goto('target', 'story') == 'recheck'
        assert frame_clock.now == 100 + frames * interval
        main.device.click.assert_called_once_with('target')

    @pytest.mark.parametrize('interrupt', ['moving', 'offset', 'tb', 'searching', 'loading', 'lost_grid', 'dimmed'])
    def test_only_consecutive_clear_frames_count(self, manual, interrupt):
        main = manual(['map'] * 5 + [interrupt] + ['map'] * 5 + ['story_skip'] + STABLE_MAP)
        in_map = main.is_in_map
        main.is_in_map = lambda: main.device.image in ('lost_grid', 'dimmed', 'offset') or in_map()
        main.match_template_color = lambda *a, **kw: main.device.image != 'dimmed'
        if interrupt == 'offset':
            main.walk_grid_offset.side_effect = [(52, 58)] * 5 + [(52, 92)] * 10
        elif interrupt == 'lost_grid':
            main.walk_grid_offset.side_effect = lambda: None if main.device.image == 'lost_grid' else (52, 58)
        assert main.os_goto('target', 'story') == 'story'
        main.device.click.assert_called_once_with('target')

    def test_long_route_with_a_pause_cannot_satisfy_reward(self, manual, frame_clock):
        frames = ['map'] * 4 + ['moving'] * 20 + ['map'] * 5 + ['moving'] + ['map'] * 6
        main = manual(frames)
        assert main.os_goto('target', 'get_items') == 'recheck'
        assert frame_clock.now == 100 + len(frames)
        main.device.click.assert_called_once_with('target')

    def test_story_keeps_waiting_for_pending_reward(self, manual):
        main = manual(['moving', 'story_skip'] + ['map'] * 12 + ['map_get_items'] + STABLE_MAP)
        assert main.os_goto('target', 'get_items') == 'get_items'
        main.device.click.assert_called_once_with('target')

    def test_event_at_timeout_takes_priority_and_restarts_settling(self, manual, frame_clock):
        main = manual(['map'] * 17 + ['story_skip'] + ['map'] * 8, interval=0.25)
        assert main.os_goto('target', 'story') == 'story'
        assert frame_clock.now == 106.5
        main.device.click.assert_called_once_with('target')


class TestOSGotoTapArea:
    @staticmethod
    def grid(box):
        grid = object.__new__(OSGrid)
        grid.location = (6, 0)
        grid.button = box
        return grid

    def test_g1_next_to_radar(self, manual, monkeypatch):
        # NumPy 1.16 requires mode even for zero padding.
        pad = np.pad

        def legacy_pad(array, pad_width, mode, **kwargs):
            return pad(array, pad_width, mode=mode, **kwargs)

        monkeypatch.setattr(np, 'pad', legacy_pad)
        main = manual(['story_skip'] + STABLE_MAP)
        grid = self.grid((1056, 82, 1123, 128))
        assert main.os_goto(grid, 'story') == 'story'
        main.device.click.assert_called_once()
        button = main.device.click.call_args.args[0]
        assert str(button) == 'G1'
        x1, y1, x2, y2 = button.button
        assert 1056 <= x1 < x2 <= 1123 and 82 <= y1 < y2 <= 128
        mask = ASSETS.ui_mask_os_in_map
        assert not mask[111, 1090]
        assert mask[y1 - 6:y2 + 7, x1 - 6:x2 + 7].all()

    def test_clear_grid_keeps_original_button(self, manual):
        main = manual(STABLE_MAP)
        grid = self.grid((800, 250, 860, 295))
        assert main.os_goto(grid) == 'recheck'
        assert main.device.click.call_args.args[0] is grid

    @pytest.mark.parametrize('box,mechanism,expected', [
        ((300, 180, 360, 215), False, 'map'),
        ((800, 250, 860, 295), False, 'tb'),
        ((800, 250, 860, 295), True, 'map'),
    ])
    def test_wait_for_tb_only_on_covered_tap_or_mechanism(self, manual, box, mechanism, expected):
        main = manual(['tb', 'map', 'map', 'moving'] + STABLE_MAP)
        main.device.image = 'reward_tip'
        main.device.screenshot.side_effect = lambda: setattr(main.device, 'image', 'tb')
        clicked_on = []
        main.device.click.side_effect = lambda grid: clicked_on.append(main.device.image)
        assert main.os_goto(self.grid(box), early_stop=main.tb_message_appear if mechanism else None) == 'stopped'
        assert clicked_on == [expected]

    @pytest.mark.parametrize('box', [(1100, 165, 1160, 200), (985, 162, 1060, 198), (-1, 240, 40, 292)])
    def test_no_safe_area_requests_rescan_without_click(self, manual, box):
        main = manual([])
        assert main.os_goto(self.grid(box), 'story') == 'recheck'
        main.device.click.assert_not_called()
        main.device.screenshot.assert_not_called()


class TestOSGotoInfoBar:
    def test_only_a_new_bar_blocks_the_move(self, manual):
        main = manual(['blocked'])
        main.device.image = 'reward_tip'
        assert main.os_goto('target', 'akashi') == 'unreachable'
        assert main.device.method_calls == [call.screenshot(), call.click('target'), call.screenshot()]

    def test_info_bar_during_map_fade_does_not_interrupt_move(self, manual):
        main = manual(['moving', 'reward_tip', 'battle'] + STABLE_MAP)
        main.match_template_color = lambda *a, **kw: main.device.image != 'reward_tip'
        assert main.os_goto('target', 'combat') == 'combat'
        main.device.screenshot.assert_not_called()

    @pytest.mark.parametrize('wait_for,frames', [
        ('story', ['story_skip', 'reward_tip']),
        ('get_items', ['map_get_items', 'reward_tip']),
        ('akashi', ['story_skip', 'reward_tip', 'shop']),
    ])
    def test_info_bar_after_interaction_does_not_mean_unreachable(self, manual, wait_for, frames):
        main = manual(['moving'] + frames + STABLE_MAP)
        assert main.os_goto('target', wait_for) == wait_for

    def test_incidental_popup_does_not_hide_blocked_route(self, manual):
        main = manual(['map_archives', 'blocked'])
        assert main.os_goto('target') == 'unreachable'

    def test_info_bar_during_movement_is_not_a_blocked_route(self, manual):
        main = manual(['reward_tip'] + STABLE_MAP)
        main.walk_badge_appear = lambda: main.device.image == 'reward_tip'
        assert main.os_goto('target') == 'stopped'
        main.device.screenshot.assert_not_called()


class TestOSGotoTBMessage:
    def test_scan_waits_through_a_gap_between_messages(self, manual, monkeypatch):
        main = manual(['map', 'tb', 'map', 'clear'], interval=0.35)
        main.is_in_map = lambda: True
        main.device.image = 'tb'
        main.view = SimpleNamespace(backend=SimpleNamespace(lower_edge=451, upper_edge=None))
        scan = Mock(return_value=True)
        monkeypatch.setattr(Camera, '_update_view', scan)
        assert not main._update_view()
        scan.assert_called_once()
        assert main.device.image == 'clear'
        assert main._update_view()
        assert scan.call_count == 2

    def test_message_away_from_map_edge_does_not_delay_scan(self, manual, monkeypatch):
        main = manual(['clear'])
        main.device.image = 'tb'
        main.view = SimpleNamespace(backend=SimpleNamespace(lower_edge=50, upper_edge=None))
        monkeypatch.setattr(Camera, '_update_view', lambda self: True)
        assert main._update_view()
        assert main.device.image == 'tb'

    def test_update_os_leaves_tb_frame_for_caller(self, manual):
        main = manual(['map', 'map'])
        del main.update_os
        main.device.image = 'tb'
        main.view.backend.lower_edge = 451

        assert main.update_os() is None
        main.view.load.assert_called_once_with('tb')
        assert main.device.image == 'tb'

    @pytest.mark.parametrize('target,expected,waypoint', [
        ((1, 0), 'tb', (1, 0)),
        ((0, -2), 'map', (0, 1)),
    ])
    def test_manual_waypoint_rescans_only_if_tb_hides_target(self, manual, target, expected, waypoint):
        main = manual(['map'])
        main.device.image = 'tb'
        del main.update_os
        main.view.backend.lower_edge = 451
        main.predict = Mock()
        main.radar = Mock()
        main.radar.port_predict.side_effect = lambda image: target if image == 'tb' else (0, 1)
        # The false edge clips the row two tiles above the fleet.
        main.convert_radar_to_local = {(1, 0): (1, 0), (0, 1): (0, 1)}.__getitem__
        main.os_goto = Mock(return_value='unreachable')

        with pytest.raises(fleet.MapWalkError):
            main.port_goto(allow_port_arrive=False)
        assert main.device.image == expected
        main.os_goto.assert_called_once_with(waypoint, early_stop=None)

    def test_portrait_behind_story_does_not_block_dialogue(self, manual):
        main = manual(['story_skip'])
        main.device.image = 'tb'
        main.tb_message_appear = lambda: True
        assert main.handle_tb_message()
        assert main.device.image == 'story_skip'
        assert not main.handle_tb_message()

    @pytest.mark.parametrize('wait_for,event', [('get_items', 'map_get_items'), ('akashi', 'shop')])
    def test_tb_does_not_complete_items_or_shop(self, manual, wait_for, event):
        main = manual(['tb'] * 5 + [event] + STABLE_MAP)
        assert main.os_goto('target', wait_for=wait_for) == wait_for
        assert main.device.image == 'map'


class TestOSGotoCombat:
    def test_same_reward_is_recorded_and_dismissed_once_after_combat(self, manual, frame_clock):
        main = manual([])
        del main.handle_map_get_items
        main.interval_timer = {}
        main.device.image = 'map_get_items'
        # Both templates match this layout. Saving the drop may take the full click interval.
        main.appear = lambda button, **kw: button in (GET_ITEMS_2, GET_ITEMS_3)
        drop = Mock()

        def save_drop(main, before):
            frame_clock.now += 2.5

        drop.handle_add.side_effect = save_drop
        # The end check and the battle status handler see the same screenshot.
        assert main.handle_map_event(drop=drop) == 'map_get_items'
        assert not main.handle_get_items(drop=drop)
        drop.handle_add.assert_called_once_with(main=main, before=2)
        main.device.click.assert_called_once_with(CLICK_SAFE_AREA)

    def test_no_combat_while_badge_or_camera_is_moving(self, manual):
        main = manual(['moving', 'map', 'scrolling'] + STABLE_MAP)
        main.is_in_map = lambda: True
        main.walk_grid_offset.side_effect = [(53, 60), (53, 30)] + [(53, 30)] * 4
        main.combat_appear = lambda: main.device.image in ('moving', 'scrolling')
        assert main.os_goto('target') == 'stopped'
        main.combat.assert_not_called()

    @pytest.mark.parametrize('wait_for', ['stop', 'get_items', 'akashi'])
    def test_ambush_takes_priority_over_destination(self, manual, wait_for):
        main = manual(['moving', 'battle'] + STABLE_MAP)
        drop = Mock()
        assert main.os_goto('target', wait_for=wait_for, drop=drop) == 'combat'
        main.combat.assert_called_once_with(expected_end=main._os_goto_combat_end, fleet_index=1, save_get_items=drop)
        main.os_shop_buy.assert_not_called()

    @pytest.mark.parametrize('between', [
        [],
        ['map', 'map_get_items', 'map', 'map'] + ['tb'] * 4 + ['map', 'map'],
    ])
    def test_continuous_ambush_before_or_after_map_reward(self, manual, monkeypatch, between):
        main = manual(['battle'] + between + ['battle', 'map', 'map_get_items'] + STABLE_MAP)
        del main.combat, main.handle_map_get_items
        main.interval_timer = {}
        main.appear = lambda button, **kw: button is GET_ITEMS_1 and main.device.image == 'map_get_items'
        actions = Mock()

        def fight(self, expected_end, fleet_index, save_get_items):
            assert self.device.image == 'battle'
            actions.battle(fleet_index, save_get_items)
            next(self.loop(skip_first=False))
            assert expected_end()

        monkeypatch.setattr(BaseCombat, 'combat', fight)
        assert main.os_goto('target', 'combat', actions) == 'combat'
        battle = call.battle(1, actions)
        reward = call.handle_add(main=main, before=2)
        assert actions.mock_calls == [battle] + ([reward] if between else []) + [battle, reward]
        assert main.device.click.call_args_list == [call('target')] + [call(CLICK_SAFE_AREA)] * (2 if between else 1)
        main.walk_grid_offset.assert_not_called()

    def test_monthly_boss_waits_for_all_five_rewards(self, manual, monkeypatch):
        # Four progress notices, then a final dialogue with a choice before the last reward.
        notice = ['story_skip', 'story_skip', 'map_get_items', 'map', 'map', 'map']
        final = ['story_skip', 'options', 'story_skip', 'map_get_items']
        main = manual(['battle', 'status', 'map', 'reward_tip'] + notice * 4 + final + ['map'] * 5, interval=0.5)
        del main.combat, main.handle_map_get_items
        main.interval_timer = {}
        main.is_in_map = lambda: main.device.image in ('map', 'options', 'reward_tip')
        main.appear = lambda button, **kw: (button is STORY_SKIP_3 and main.device.image == 'options') or (
            button is GET_ITEMS_1 and main.device.image == 'map_get_items')
        main.combat_appear = lambda: main.device.image in ('battle', 'options')

        def fight(self, expected_end, **kwargs):
            assert self.device.image == 'battle'
            for image in self.loop(skip_first=False):
                if expected_end():
                    assert image == 'map'
                    return
            pytest.fail('Combat never returned to the map')

        monkeypatch.setattr(BaseCombat, 'combat', fight)
        drop = Mock()
        assert main.os_goto('target', 'combat', drop) == 'combat'
        assert drop.handle_add.call_count == 5
        assert main.device.click.call_args_list == [call('target')] + [call(CLICK_SAFE_AREA)] * 5
        assert main.device.click_record_clear.call_count == 6


class TestOSGotoDockFull:
    def test_retry_interrupted_combat_on_current_grid(self, manual):
        # The reward tip is already on the first stable map frame.
        dock = ['dock_full', 'dock', 'loading', 'reward_tip'] + STABLE_MAP[1:]
        main = manual(['moving'] + dock + ['battle'] + STABLE_MAP)
        main.handle_retirement.side_effect = lambda: main.device.image == 'dock'
        engaged = Mock(predict_caught_by_siren=lambda: True)
        sea = Mock(predict_caught_by_siren=lambda: False)

        def update_os():
            main.view.__iter__.return_value = [sea, engaged]

        main.update_os.side_effect = update_os
        drop = Mock()
        assert main.os_goto('F3', 'combat', drop) == 'combat'
        assert main.device.click.call_args_list == [call('F3'), call(engaged)]
        main.combat.assert_called_once_with(expected_end=main._os_goto_combat_end, fleet_index=1, save_get_items=drop)

    @pytest.mark.parametrize('count', [0, 2])
    def test_no_blind_retry_when_dock_prompt_overlays_map(self, manual, count):
        main = manual(['dock_full', 'dock'] + STABLE_MAP)
        # The dimmed map can still match by luminance behind the dock prompt.
        main.is_in_map = lambda: main.device.image in ('dock_full', 'map')
        main.match_template_color = lambda *a, **kw: main.device.image == 'map'
        main.view.__iter__.return_value = [Mock(predict_caught_by_siren=lambda: True) for _ in range(count)]
        assert main.os_goto('target', 'combat') == 'recheck'
        main.device.click.assert_called_once_with('target')

    def test_retirement_failure_stops_combat_retry(self, manual):
        main = manual(['dock_full', 'ash_popup', 'dock'])
        main.handle_retirement.side_effect = [False, False, RequestHumanTakeover]
        with pytest.raises(RequestHumanTakeover):
            main.os_goto('target', 'combat')
        main.device.click.assert_called_once_with('target')
        main.update_os.assert_not_called()

    @pytest.mark.parametrize('event,expected', [('map_get_items', 'get_items'), ('battle', 'combat')])
    def test_interaction_after_dock_takes_priority_over_retry(self, manual, event, expected):
        main = manual(['moving', 'dock_full', 'dock', 'map', event] + STABLE_MAP)
        main.handle_retirement.side_effect = lambda: main.device.image == 'dock'
        assert main.os_goto('target', expected) == expected
        main.device.click.assert_called_once_with('target')

    @pytest.mark.parametrize('mode,button', [
        ('one_click_retire', RETIRE_APPEAR_1),
        ('old_retire', RETIRE_APPEAR_1),
        ('enhance', RETIRE_APPEAR_3),
    ])
    def test_full_dock_uses_configured_action(self, manual, mode, button):
        main = manual(['dock_full'] + STABLE_MAP)
        main.config = SimpleNamespace(Retirement_RetireMode=mode)
        main.handle_game_tips = Mock(return_value=False)
        main.interval_reset = Mock()
        main.map_cat_attack_timer = Mock()
        main.appear_then_click.side_effect = lambda *a, **kw: main.device.image == 'dock_full'
        del main.handle_retirement  # Exercise the configured handler instead of the fixture mock.
        assert main._os_goto_wait('combat') == 'dock_full'
        assert main.appear_then_click.call_args_list[0] == call(button, offset=(20, 20), interval=3)


class TestOSGotoAkashi:
    def test_idle_before_approach_requires_rescan(self, manual):
        main = manual(['map'] * 10 + ['shop'] + STABLE_MAP)
        assert main.os_goto('akashi', 'akashi') == 'recheck'
        main.device.click.assert_called_once_with('akashi')
        main.os_shop_buy.assert_not_called()

    @pytest.mark.parametrize('approach', [
        ['story_skip', 'map', 'map'],
        ['map'] * 10 + ['moving', 'story_skip'],
        ['moving', 'map', 'map', 'story_skip'],
    ])
    def test_wait_for_shop_after_dialogue(self, manual, approach):
        main = manual(approach + ['map'] * 13 + ['shop', 'loading'] + ['map'] * 6, interval=0.35)
        assert main.os_goto('akashi', 'akashi') == 'akashi'
        main.device.click.assert_called_once_with('akashi')
        main.os_shop_buy.assert_called_once_with(select_func=main.os_shop_get_item_to_buy_in_akashi)
        main.ui_back.assert_called_once()
        assert main.device.image == 'map'

    def test_regular_map_events_do_not_open_shop(self, manual):
        main = manual([])
        main.device.image = 'shop'
        assert not main.handle_map_event()
        main.os_shop_buy.assert_not_called()


class TestOSGotoStoryAndRewards:
    def test_question_scan_waits_for_reward_to_close(self, manual, monkeypatch):
        main = manual(['reward', 'fade'] + STABLE_MAP)
        main.device.image = 'reward'
        main.interval_timer = {}
        del main.appear
        monkeypatch.setattr(fleet.Button, 'match',
                            lambda button, image, **kw: button is fleet.AUTO_SEARCH_REWARD and image == 'reward')
        main.ensure_no_info_bar = Mock(return_value=True)
        main.predict = Mock()
        main.radar = Radar(MagicMock())
        scans = []
        main.predict_radar = lambda: scans.append(main.device.image)

        main.question_goto()

        main.device.click.assert_called_once_with(fleet.AUTO_SEARCH_REWARD)
        assert scans == ['map']

    @pytest.fixture
    def story_walk(self, manual, monkeypatch):
        # Numbers are the option counts seen on successive dialogue frames.
        def match(button, image, **kwargs):
            if button is fleet.PORT_SUPPLY_CHECK:
                return image == 'shop'
            return button is STORY_SKIP_3 and isinstance(image, int)

        monkeypatch.setattr(fleet.Button, 'match', match)

        def build(frames):
            main = manual(frames, interval=0.2)
            del main.handle_story_skip, main.appear, main.interval_clear
            main.config = SimpleNamespace(STORY_ALLOW_SKIP=False, STORY_OPTION=-2)
            main.device.click_record = []
            main.interval_timer = {}
            for name in ('story_popup_timeout', '_story_confirm', '_story_option_timer', '_story_option_confirm'):
                timer = getattr(main, name)
                setattr(main, name, fleet.Timer(timer.limit, count=timer.count))
            main._is_story_black = lambda: False
            main._story_option_buttons_2 = lambda: list(range(1, main.device.image + 1))
            return main

        return build

    def test_scan_waits_for_options_after_walking(self, story_walk):
        main = story_walk(['map'] + ['moving'] * 10 + [0, 0, 1, 5, 5, 5] + ['map'] * 10)
        assert main.os_goto('D7', wait_for='story') == 'story'
        assert main.device.click.call_args_list == [call('D7'), call(4)]

    def test_akashi_dialogue_selects_enter_shop_before_buying(self, story_walk):
        main = story_walk([0, 2, 2, 2, 'shop'] + ['map'] * 10)
        assert main.os_goto('D7', wait_for='akashi') == 'akashi'
        assert main.device.click.call_args_list == [call('D7'), call(1)]
        main.os_shop_buy.assert_called_once_with(select_func=main.os_shop_get_item_to_buy_in_akashi)

    def test_auto_resolved_choices_do_not_click_or_carry_over(self, story_walk):
        main = story_walk(['map', 1, 2, 1] + ['map'] * 8 + [1, 3, 3, 'map'])
        for _ in main.loop(skip_first=False):
            assert not main.handle_map_event()
        main.device.click.assert_not_called()

    def test_persistent_dialogue_without_choices_advances(self, story_walk):
        main = story_walk([0] * 5)
        events = [main.handle_map_event() for _ in main.loop(skip_first=False)]
        assert events == ['', '', '', 'story_skip', '']
        main.device.click.assert_called_once_with(CLICK_SAFE_AREA)

    def test_box_confirmation_is_part_of_story_before_reward(self, manual):
        main = manual(['confirmation', 'map', 'map', 'map_get_items'] + STABLE_MAP)
        # Resume just after choosing the option to use a storage device.
        del main.handle_story_skip
        main.story_popup_timeout = fleet.Timer(10).start()
        main.handle_popup_confirm = Mock(return_value=True)
        main.interval_reset = Mock()
        main._is_story_black = Mock(return_value=False)
        main._story_confirm = Mock()
        assert main._os_goto_wait('get_items') == 'get_items'
        main.handle_popup_confirm.assert_called_once_with('STORY_SKIP')

    def test_batch_scan_waits_for_camera_to_stop_after_dialogue(self, manual, frame_clock):
        main = manual(['story_skip'] + ['map'] * 7)
        main.walk_grid_offset.side_effect = [(53, 60), (53, 20)] + [(53, 60)] * 5
        assert main.os_goto('target', 'story') == 'story'
        assert frame_clock.now == 108

    @pytest.mark.parametrize('between,clears', [
        (['map', 'map', 'story_skip', 'map', 'map'], 1),  # Destroy device, then intercept.
        (['map', 'searching', 'loading'], 1),
        (['map_archives', 'reward_tip'], 0),
    ])
    def test_only_story_rewards_clear_click_history(self, manual, between, clears):
        main = manual(['moving', 'story_skip'] + between + ['map_get_items'] + STABLE_MAP)
        assert main.os_goto('target', 'get_items') == 'get_items'
        assert main.device.click_record_clear.call_count == clears
        main.device.click.assert_called_once_with('target')


class TestOSGotoEarlyStop:
    @pytest.mark.parametrize('frames,outcome', [
        (['tb', 'moving', 'tb'], 'stopped'),
        (['moving'] + STABLE_MAP, 'stopped'),
        (['moving', 'battle', 'tb'] + STABLE_MAP, 'combat'),
    ])
    def test_mechanism_can_stop_at_message_only_after_movement(self, manual, frame_clock, frames, outcome):
        main = manual(frames)
        assert main.os_goto('target', early_stop=main.tb_message_appear) == outcome
        assert frame_clock.now == 100 + len(frames)
        main.device.click.assert_called_once_with('target')


class TestDaemonClickNearestObject:
    def test_approach_distant_target_then_fight_after_rescan(self, manual):
        # The radar clips the first target to the camera edge. Only the next scan is in range.
        frames = ['moving'] + STABLE_MAP + ['battle'] + STABLE_MAP
        main = _daemon(manual, frames, contacts=[(4, 0), (1, 0)])
        assert main.click_nearest_object()
        main.combat.assert_not_called()
        assert main.click_nearest_object()
        assert main.device.click.call_args_list == [call((3, 0)), call((1, 0))]
        main.combat.assert_called_once()

    @pytest.mark.parametrize('location,emp,waypoint', [
        ((-3, -3), False, (-2, -2)),
        ((0, 2), True, (0, 1)),
    ])
    def test_intermediate_waypoint(self, manual, location, emp, waypoint):
        main = _daemon(manual, ['moving'] + STABLE_MAP, contacts=[location], emp=emp)
        assert main.click_nearest_object()
        main.device.click.assert_called_once_with(waypoint)

    def test_question_opens_shop_after_dialogue(self, manual):
        main = _daemon(manual, ['moving', 'story_skip', 'shop'] + STABLE_MAP)
        assert main.click_nearest_object()
        main.config.temporary.assert_called_once_with(STORY_ALLOW_SKIP=False)
        main.os_shop_buy.assert_called_once_with(select_func=main.os_shop_get_item_to_buy_in_akashi)
        main.ui_back.assert_called_once()

    @pytest.mark.parametrize('frames', [['blocked'], STABLE_MAP])
    def test_no_immediate_second_click_after_failed_move(self, manual, frames):
        main = _daemon(manual, frames)
        assert main.click_nearest_object()
        assert not main.click_nearest_object()
        main.device.click.assert_called_once()

    @pytest.mark.parametrize('reason', ['walking', 'tb', 'port', 'empty', 'offscreen'])
    def test_no_click_without_available_target(self, manual, reason):
        main = _daemon(manual, [], contacts=[None if reason == 'empty' else (0, -1)])
        if reason == 'walking':
            main.device.image = 'moving'
        elif reason == 'tb':
            main.device.image = 'tb'
        elif reason == 'port':
            main.appear = lambda *a, **kw: True
        elif reason == 'offscreen':
            main.convert_radar_to_local.side_effect = KeyError
        assert not main.click_nearest_object()
        main.device.click.assert_not_called()
