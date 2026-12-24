from functools import partial
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest

import module.os.fleet as fleet
from module.combat.assets import GET_ITEMS_1
from module.combat.combat import Combat as BaseCombat
from module.daemon.os_daemon import AzurLaneDaemon
from module.exception import GameStuckError, RequestHumanTakeover
from module.handler.assets import STORY_SKIP_3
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
    for name in ('handle_retirement', 'handle_os_game_tips', 'appear_then_click', 'interval_clear',
                 'update_os', 'combat', 'os_shop_buy', 'ui_click', 'ui_back'):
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


def _daemon(manual, frames, location=(0, -1), enemy=False, akashi=False, emp=False):
    main = manual(frames, cls=AzurLaneDaemon)
    main.config = MagicMock()
    main._nearest_object_click_timer = Mock()
    main.view = Mock()
    main.radar = Mock()
    main.radar.nearest_object.return_value = SimpleNamespace(location=location, is_enemy=enemy)
    main.convert_radar_to_local = Mock(return_value=SimpleNamespace(is_akashi=akashi))
    appear = main.appear

    def daemon_appear(button, **kwargs):
        if button is fleet.MAP_GOTO_GLOBE:
            return True
        if button is fleet.FLEET_EMP_DEBUFF:
            return emp
        return appear(button, **kwargs)

    main.appear = daemon_appear
    main.os_goto = Mock(wraps=main.os_goto)
    return main


class TestOSGotoWaitFor:
    @pytest.mark.parametrize('wait_for', [
        'event', 'question', 'mechanism', 'tb_message', 'tower', 'device', 'container', 'reward',
    ])
    def test_reject_destination_names_before_click(self, manual, wait_for):
        main = manual([])
        with pytest.raises(ValueError, match=f'Unknown manual walk condition: {wait_for}'):
            main.os_goto('target', wait_for=wait_for)
        main.device.click.assert_not_called()

    @pytest.mark.parametrize('wait_for', [(), ('story',), ('story', 'get_items'), 'submit', None])
    def test_requires_one_wait_condition_before_click(self, manual, wait_for):
        main = manual([])
        with pytest.raises(ValueError):
            main.os_goto('target', wait_for=wait_for)
        main.device.click.assert_not_called()

    def test_stop_only_checks_movement_through_dialogue_and_rewards(self, manual):
        main = manual(['moving', 'story_skip', 'map_get_items'] + STABLE_MAP)
        assert main.os_goto('target') == 'stopped'

    def test_incidental_popups_do_not_satisfy_conditions(self, manual):
        main = manual(['moving', 'map', 'map', 'ash_popup', 'map_archives', 'map', 'map',
                       'map_get_items'] + STABLE_MAP)
        assert main.os_goto('target', wait_for='get_items') == 'get_items'

    @pytest.mark.parametrize('wait_for', ['get_items', 'combat'])
    def test_specific_condition_requires_its_event(self, manual, wait_for):
        main = manual(['story_skip'] + STABLE_MAP)
        with pytest.raises(GameStuckError):
            main.os_goto('target', wait_for=wait_for)

    @pytest.mark.parametrize('frames,result', [
        (['story_skip'], 'story'),
        (['map_get_items'], 'get_items'),
        (['story_skip', 'map_get_items', 'story_skip'], 'get_items'),
        (['story_skip', 'shop', 'story_skip', 'map_get_items'], 'akashi'),
    ])
    def test_actual_interaction_result_after_return_to_map(self, manual, frames, result):
        main = manual(['moving'] + frames + ['loading'] + STABLE_MAP)
        assert main.os_goto('target', wait_for=result) == result
        assert main.device.image == 'map'


class TestOSGotoMovement:
    def test_unconfirmed_movement_does_not_repeat_the_click(self, manual, frame_clock):
        main = manual(STABLE_MAP)
        assert main.os_goto('target') == 'recheck'
        assert frame_clock.now == 104
        main.device.click.assert_called_once_with('target')
        main.update_os.assert_not_called()

    def test_movement_has_no_fixed_deadline(self, manual):
        main = manual(['moving'] * 50 + STABLE_MAP)
        main.match_template_color = Mock(wraps=main.match_template_color)
        assert main.os_goto('target') == 'stopped'
        assert main.match_template_color.call_count == 4
        assert main.walk_grid_offset.call_count == 4

    def test_abyssal_scan_interrupts_stop_confirmation(self, manual, frame_clock):
        frames = ['moving', 'map', 'map', 'searching', 'searching', 'map', 'loading'] + STABLE_MAP
        main = manual(frames)
        assert main.os_goto('target') == 'stopped'
        assert frame_clock.now == 100 + len(frames)
        main.device.click.assert_called_once_with('target')

    def test_abyssal_scan_takes_priority_over_info_bar_during_fade(self, manual):
        main = manual(['moving', 'searching', 'loading'] + STABLE_MAP)
        main.match_template_color = lambda *a, **kw: main.device.image == 'map'
        main.info_bar_count = lambda: int(main.device.image == 'searching')
        assert main.os_goto('target') == 'stopped'
        main.device.click.assert_called_once_with('target')

    def test_dimmed_map_breaks_idle_and_grid_comparison(self, manual):
        main = manual(['map', 'dimmed'] + STABLE_MAP)
        main.is_in_map = lambda: True
        main.match_template_color = lambda *a, **kw: main.device.image != 'dimmed'
        main.walk_grid_offset.side_effect = [(53, 60)] + [(53, 23)] * 4
        assert main.os_goto('target') == 'recheck'
        assert main.walk_grid_offset.call_count == 5

    def test_grid_shift_without_badge_counts_as_movement(self, manual):
        main = manual(['map', 'map'] + STABLE_MAP)
        main.walk_grid_offset.side_effect = [(54, 60), (54, 23)] + [(54, 23), (55, 24)] * 2
        assert main.os_goto('target') == 'stopped'
        assert main.walk_grid_offset.call_count == 6

    def test_stable_dragged_view_does_not_imply_movement(self, manual):
        main = manual(STABLE_MAP)
        main.walk_grid_offset.side_effect = [(68, 56), (69, 58)] * 2
        assert main.os_goto('target') == 'recheck'

    def test_badge_disappears_only_on_consecutive_map_frames(self, manual):
        main = manual(['moving', 'map', 'moving', 'map', 'loading'] + STABLE_MAP)
        main.walk_badge_appear = Mock(wraps=main.walk_badge_appear)
        assert main.os_goto('target') == 'stopped'
        assert main.walk_badge_appear.call_count == 8
        main.update_os.assert_not_called()

    def test_no_handlers_during_movement_and_wait_for_camera(self, manual, frame_clock):
        main = manual(['moving'] + ['map'] * 8, interval=0.25)
        main.handle_map_event = Mock(wraps=main.handle_map_event)
        assert main.os_goto('target') == 'stopped'
        assert main.handle_map_event.call_count == 8
        main.handle_retirement.assert_not_called()
        main.device.screenshot_interval_set.assert_not_called()
        assert frame_clock.now == pytest.approx(102.25)


class TestOSGotoInfoBar:
    def test_wait_for_existing_info_bar_before_click(self, manual):
        main = manual(['shop'] + STABLE_MAP)
        main.device.image = 'reward_tip'
        frames = iter(['reward_tip', 'map'])
        main.device.screenshot.side_effect = lambda: setattr(main.device, 'image', next(frames))
        assert main.os_goto('target', 'akashi') == 'akashi'
        main.device.assert_has_calls([call.screenshot(), call.screenshot(), call.click('target')])
        main.walk_grid_offset.assert_not_called()

    def test_new_bar_immediately_after_click_interrupts_move(self, manual):
        main = manual(['blocked'])
        main.device.image = 'reward_tip'
        assert main.os_goto('target', 'akashi') == 'unreachable'
        main.device.assert_has_calls([call.screenshot(), call.click('target')])

    @pytest.mark.parametrize('bar', ['blocked', 'reward_tip'])
    def test_any_new_map_info_bar_interrupts_move(self, manual, bar):
        main = manual([bar])
        assert main.os_goto('target') == 'unreachable'
        main.device.screenshot.assert_called_once_with()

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

    @pytest.mark.parametrize('after_stop, outcome', [
        ('map', 'stopped'),
        ('blocked', 'unreachable'),
    ])
    def test_info_bar_is_checked_only_after_movement(self, manual, after_stop, outcome):
        main = manual(['reward_tip', after_stop] + STABLE_MAP)
        main.walk_badge_appear = lambda: main.device.image == 'reward_tip'
        checked = []

        def info_bar_count():
            checked.append(main.device.image)
            return int(main.device.image in ('reward_tip', 'blocked'))

        main.info_bar_count = info_bar_count
        assert main.os_goto('target') == outcome
        assert 'reward_tip' not in checked
        assert main.device.image == 'map'


class TestOSGotoTBMessage:
    def test_handle_info_bar_then_tb_once_before_click(self, manual):
        main = manual([])
        actions = Mock()
        main.handle_info_bar = actions.info_bar
        main.handle_tb_message = actions.tb_message
        main.device.click = actions.click
        main._os_goto_wait = Mock(return_value='stopped')
        assert main.os_goto('target') == 'stopped'
        assert actions.mock_calls == [call.info_bar(), call.tb_message(), call.click('target')]

    def test_handled_messages_do_not_skip_or_repeat_the_move(self, manual):
        main = manual(['loading', 'moving'] + STABLE_MAP)
        main.device.image = 'reward_tip'
        main.device.screenshot.side_effect = lambda: setattr(main.device, 'image', 'tb')
        assert main.os_goto('target') == 'stopped'
        main.device.click.assert_called_once_with('target')

    @pytest.mark.parametrize('frames,outcome', [
        (['moving'] + ['tb'] * 4, 'stopped'),
        (['tb'] * 4, 'recheck'),
    ])
    def test_waypoint_leaves_tb_check_to_caller(self, manual, frames, outcome):
        main = manual(frames)
        main.handle_tb_message = Mock(wraps=main.handle_tb_message)
        assert main.os_goto('target') == outcome
        main.handle_tb_message.assert_called_once_with()
        assert main.tb_message_appear()

    def test_tb_does_not_complete_items_or_shop(self, manual):
        for wait_for, frame in [('get_items', 'map_get_items'), ('akashi', 'shop')]:
            main = manual(['tb', 'tb', frame] + STABLE_MAP)
            assert main.os_goto('target', wait_for=wait_for) == wait_for
            assert main.device.image == 'map'


class TestOSGotoCombat:
    def test_movement_skips_combat_detection(self, manual):
        main = manual(['moving', 'map', 'map', 'battle'] + STABLE_MAP)
        main.walk_grid_offset.side_effect = [(53, 60), (53, 30), (53, 60), (53, 60)]
        checked = []

        def combat_appear():
            checked.append(main.device.image)
            return main.device.image == 'battle'

        main.combat_appear = combat_appear
        assert main.os_goto('target', 'combat') == 'combat'
        assert checked == ['map', 'battle']

    @pytest.mark.parametrize('frame', ['blocked', 'story_skip'])
    def test_combat_takes_priority_over_map_events(self, manual, frame):
        main = manual([frame] + STABLE_MAP)
        main.combat_appear = lambda: main.device.image == frame
        handled = []
        main.handle_map_event = lambda drop: handled.append(main.device.image)
        assert main.os_goto('target', 'combat') == 'combat'
        main.combat.assert_called_once()
        assert frame not in handled

    @pytest.mark.parametrize('wait_for', [
        'stop', 'story', 'get_items', 'akashi', 'combat',
    ])
    def test_combat_confirms_arrival_for_any_target(self, manual, wait_for):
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

    @pytest.mark.parametrize('wait_for', ['combat', 'story', 'get_items'])
    def test_manual_combat_returns_to_map_before_delayed_progress_rewards(self, manual, monkeypatch, wait_for):
        # Battle status disappears by itself. Only the last map interval is stable.
        status = ['status', 'map']
        rewards = ['options', 'options', 'story_skip', 'map_get_items', 'map', 'map', 'map'] * 6
        main = manual(['battle'] + status + ['map', 'map', 'reward_tip'] + rewards + ['map', 'map'], interval=0.5)
        main.is_in_map = lambda: main.device.image in ('map', 'options', 'reward_tip')
        main.appear = lambda button, **kw: button is STORY_SKIP_3 and main.device.image == 'options'
        # Options over the map must not trigger a second battle, even on a false match.
        main.combat_appear = lambda: main.device.image in ('battle', 'options')
        main.walk_grid_offset = Mock(side_effect=AssertionError('No walking after combat'))
        drop = Mock()
        received = []
        status_frames = []

        def collect(drop):
            if main.device.image == 'map_get_items':
                received.append(drop)
                return True
            return False

        def combat(self, save_get_items, expected_end, **kwargs):
            assert self.device.image == 'battle'
            self.combat_status(drop=save_get_items, expected_end=expected_end)

        def combat_status(self, drop, expected_end):
            for image in self.loop(skip_first=False):
                status_frames.append(image)
                if expected_end():
                    return
            pytest.fail('Combat never returned to the map')

        main.handle_map_get_items = collect
        del main.combat
        monkeypatch.setattr(BaseCombat, 'combat', combat)
        monkeypatch.setattr(BaseCombat, 'combat_status', combat_status)
        assert main.os_goto('target', wait_for, drop) == 'combat'
        assert status_frames == status
        assert received == [drop] * 6
        assert main.device.click_record_clear.call_count == 1 + len(received)
        main.device.click.assert_called_once_with('target')


class TestOSGotoDockFull:
    def test_full_dock_returns_control_on_stable_map(self, manual):
        main = manual(['moving', 'story_skip', 'dock_full', 'dock', 'loading'] + STABLE_MAP)
        # Opening the dock returns False. Only the following dock page returns True.
        main.handle_retirement.side_effect = lambda: main.device.image == 'dock'
        assert main._os_goto_wait('combat') == 'dock_full'
        assert main.device.image == 'map'
        main.device.click.assert_not_called()
        main.combat.assert_not_called()
        main.update_os.assert_not_called()

    @pytest.mark.parametrize('interruptions', [1, 2, 3])
    def test_retry_interrupted_combat_on_current_grid(self, manual, interruptions):
        # The reward tip is already on the first stable map frame.
        dock = ['dock_full', 'dock', 'loading', 'reward_tip'] + STABLE_MAP[1:]
        main = manual(['moving'] + dock * interruptions + ['battle'] + STABLE_MAP)
        main.handle_info_bar = Mock(wraps=main.handle_info_bar)
        main.handle_tb_message = Mock(wraps=main.handle_tb_message)
        main.handle_retirement.side_effect = lambda: main.device.image == 'dock'
        targets = [Mock(predict_caught_by_siren=lambda: True) for _ in range(interruptions)]
        sea = Mock(predict_caught_by_siren=lambda: False)
        views = iter([[sea, target] for target in targets])
        main.update_os.side_effect = lambda: setattr(main, 'view', next(views))
        drop = Mock()
        assert main.os_goto('target', 'combat', drop) == 'combat'
        main.handle_info_bar.assert_called_once_with()
        main.handle_tb_message.assert_called_once_with()
        assert main.device.click.call_args_list == [call('target')] + [call(target) for target in targets]
        main.combat.assert_called_once_with(expected_end=main._os_goto_combat_end, fleet_index=1, save_get_items=drop)

    @pytest.mark.parametrize('count', [0, 2])
    def test_no_blind_retry_after_dock(self, manual, count):
        main = manual(['dock_full', 'dock'] + STABLE_MAP)
        main.view = [Mock(predict_caught_by_siren=lambda: True) for _ in range(count)]
        assert main.os_goto('target', 'combat') == 'recheck'
        main.device.click.assert_called_once_with('target')

    def test_full_dock_during_map_fade(self, manual):
        main = manual(['dock_full', 'dock'] + STABLE_MAP)
        # The dimmed map can still match by luminance behind the dock prompt.
        main.is_in_map = lambda: main.device.image in ('dock_full', 'map')
        main.match_template_color = lambda *a, **kw: main.device.image == 'map'
        main.view = []
        assert main.os_goto('target', 'combat') == 'recheck'
        main.update_os.assert_called_once_with()

    def test_retirement_failure_stops_combat_retry(self, manual):
        main = manual(['dock_full', 'ash_popup', 'dock'])
        main.handle_retirement.side_effect = [False, False, RequestHumanTakeover]
        with pytest.raises(RequestHumanTakeover):
            main.os_goto('target', 'combat')
        main.device.click.assert_called_once_with('target')
        main.update_os.assert_not_called()

    def test_interaction_after_dock_can_still_complete(self, manual):
        main = manual(['dock_full', 'dock', 'map', 'map_get_items'] + STABLE_MAP)
        main.handle_retirement.side_effect = lambda: main.device.image == 'dock'
        assert main.os_goto('target', 'get_items') == 'get_items'

    def test_combat_after_dock_takes_priority_over_recheck(self, manual):
        main = manual(['moving', 'dock_full', 'dock', 'map', 'battle'] + STABLE_MAP)
        main.handle_retirement.side_effect = lambda: main.device.image == 'dock'
        assert main.os_goto('target', 'combat') == 'combat'
        main.combat.assert_called_once()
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

    def test_dock_tips_alone_do_not_interrupt_wait(self, manual):
        main = manual(['tips', 'map', 'map', 'battle'] + STABLE_MAP)
        assert main.os_goto('target', 'combat') == 'combat'
        main.handle_retirement.assert_not_called()


class TestOSGotoAkashi:
    def test_akashi_waits_through_pause_and_other_events(self, manual):
        main = manual(['map'] * 10 + ['moving', 'story_skip', 'map', 'map',
                                     'shop', 'loading'] + STABLE_MAP)
        grid = 'akashi'
        assert main.os_goto(grid, 'akashi') == 'akashi'
        main.device.click.assert_called_once_with(grid)
        main.ui_click.assert_not_called()
        main.os_shop_buy.assert_called_once_with(select_func=main.os_shop_get_item_to_buy_in_akashi)
        main.ui_back.assert_called_once_with(appear_button=fleet.PORT_SUPPLY_CHECK, check_button=main.is_in_map,
                                             skip_first_screenshot=True)
        assert main.device.image == 'map'

    def test_adjacent_akashi_needs_no_movement(self, manual):
        main = manual(['story_skip', 'shop'] + STABLE_MAP)
        assert main.os_goto('grid', wait_for='akashi') == 'akashi'
        main.device.click.assert_called_once_with('grid')
        main.os_shop_buy.assert_called_once_with(select_func=main.os_shop_get_item_to_buy_in_akashi)
        main.ui_back.assert_called_once()

    def test_no_shop_no_success(self, manual):
        main = manual(['story_skip'] + STABLE_MAP)
        with pytest.raises(GameStuckError):
            main.os_goto('target', 'akashi')
        main.device.screenshot_interval_set.assert_not_called()

    def test_regular_map_events_do_not_open_shop(self, manual):
        main = manual([])
        main.device.image = 'shop'
        assert not main.handle_map_event()
        main.os_shop_buy.assert_not_called()

    def test_queue_end_still_waits_for_shop(self, manual):
        main = manual(['moving', 'map', 'map', 'story_skip', 'shop'] + STABLE_MAP)
        assert main.os_goto('target', 'akashi') == 'akashi'
        main.os_shop_buy.assert_called_once()


class TestOSGotoStoryAndRewards:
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

    def test_batch_scan_can_end_on_the_map_without_an_exit_option(self, manual):
        main = manual(['story_skip'] + ['map'] * 3 + STABLE_MAP)
        main.walk_grid_offset.side_effect = [(53, 60), (53, 20)] + [(53, 60)] * 5
        assert main.os_goto('target', wait_for='story') == 'story'
        assert main.walk_grid_offset.call_count == 7
        main.device.click.assert_called_once_with('target')

    def test_get_items_waits_through_dialogue_and_map_gaps(self, manual):
        main = manual(['story_skip', 'map', 'map', 'story_skip', 'map', 'map',
                       'map_get_items'] + STABLE_MAP)
        assert main.os_goto('target', wait_for='get_items') == 'get_items'
        main.device.click_record_clear.assert_called_once_with()

    def test_destroy_device_and_intercept_use_map_events(self, manual):
        main = manual(['moving', 'story_skip', 'map', 'story_skip', 'map_get_items'] + STABLE_MAP)
        events = []
        handle_map_event = main.handle_map_event

        def record_event(drop):
            event = handle_map_event(drop=drop)
            if event:
                events.append(event)
            return event

        main.handle_map_event = record_event
        main.handle_popup_confirm = Mock()
        assert main.os_goto('target', 'get_items') == 'get_items'
        main.handle_popup_confirm.assert_not_called()
        assert events == ['story_skip', 'story_skip', 'map_get_items']
        main.device.click.assert_called_once_with('target')

    @pytest.mark.parametrize('between', [[], ['map', 'searching', 'loading']])
    def test_story_reward_clears_click_history(self, manual, between):
        main = manual(['story_skip'] + between + ['map_get_items'] + STABLE_MAP)
        assert main.os_goto('target', wait_for='get_items') == 'get_items'
        main.device.click_record_clear.assert_called_once_with()

    def test_intervening_popup_breaks_story_reward_sequence(self, manual):
        main = manual(['story_skip', 'map_archives', 'reward_tip', 'map_get_items'] + STABLE_MAP)
        assert main.os_goto('target', 'get_items') == 'get_items'
        main.device.click_record_clear.assert_not_called()


class TestOSGotoEarlyStop:
    def test_early_stop_on_idle_map_after_movement(self, manual):
        main = manual(['tb', 'moving', 'tb'])
        check = Mock(wraps=main.tb_message_appear)
        assert main.os_goto('target', early_stop=check) == 'stopped'
        check.assert_called_once_with()
        main.device.click.assert_called_once_with('target')

    def test_early_stop_falls_back_to_stable_map(self, manual, frame_clock):
        main = manual(['moving'] + STABLE_MAP)
        assert main.os_goto('target', early_stop=main.tb_message_appear) == 'stopped'
        assert frame_clock.now == 105

    def test_early_stop_does_not_override_interactions(self, manual):
        main = manual(['moving', 'tb', 'map_get_items'] + STABLE_MAP)
        check = Mock(return_value=True)
        assert main.os_goto('target', 'get_items', early_stop=check) == 'get_items'
        check.assert_not_called()

    def test_early_stop_does_not_skip_combat_settlement(self, manual):
        main = manual(['moving', 'battle'] + STABLE_MAP)
        check = Mock(return_value=True)
        assert main.os_goto('target', early_stop=check) == 'combat'
        check.assert_not_called()


class TestDaemonClickNearestObject:
    @pytest.mark.parametrize('interaction', ['combat', 'akashi'])
    def test_daemon_handles_interaction_before_map_settles(self, manual, interaction):
        event = 'battle' if interaction == 'combat' else 'shop'
        main = _daemon(manual, ['moving', 'map', event] + STABLE_MAP,
                       enemy=interaction == 'combat', akashi=interaction == 'akashi')
        assert main.click_nearest_object()
        grid = main.convert_radar_to_local.return_value
        main.os_goto.assert_called_once_with(grid)
        main.config.temporary.assert_called_once_with(STORY_ALLOW_SKIP=False)
        main.device.click.assert_called_once_with(grid)
        if interaction == 'combat':
            main.combat.assert_called_once_with(
                expected_end=main._os_goto_combat_end, fleet_index=1, save_get_items=None,
            )
            main.os_shop_buy.assert_not_called()
        else:
            main.os_shop_buy.assert_called_once_with(select_func=main.os_shop_get_item_to_buy_in_akashi)
            main.ui_back.assert_called_once()
            main.combat.assert_not_called()
        main._nearest_object_click_timer.clear.assert_called_once()

    @pytest.mark.parametrize('location,emp,waypoint', [
        ((-3, -3), False, (-2, -2)),
        ((0, 2), True, (0, 1)),
        ((4, 0), False, (3, 0)),
    ])
    def test_daemon_uses_stop_at_intermediate_waypoints(self, manual, location, emp, waypoint):
        main = _daemon(manual, ['moving'] + STABLE_MAP, location=location, enemy=True, emp=emp)
        assert main.click_nearest_object()
        main.convert_radar_to_local.assert_called_once_with(waypoint)
        main.os_goto.assert_called_once_with(main.convert_radar_to_local.return_value)

    def test_daemon_unknown_object_can_open_shop(self, manual):
        main = _daemon(manual, ['moving', 'story_skip', 'shop'] + STABLE_MAP)
        assert main.click_nearest_object()
        main.os_shop_buy.assert_called_once_with(select_func=main.os_shop_get_item_to_buy_in_akashi)

    @pytest.mark.parametrize('frames', [['blocked'], STABLE_MAP])
    def test_daemon_returns_to_outer_loop_after_failed_move(self, manual, frames):
        main = _daemon(manual, frames, enemy=True)
        assert main.click_nearest_object()
        main._nearest_object_click_timer.reset.assert_called_once()
        main.device.click.assert_called_once()

    @pytest.mark.parametrize('reason', ['walking', 'tb', 'port', 'empty', 'missing', 'offscreen', 'cooldown'])
    def test_daemon_skips_invalid_moves(self, manual, reason):
        main = _daemon(manual, [])
        if reason == 'walking':
            main.device.image = 'moving'
            main.handle_tb_message = Mock()
        elif reason == 'tb':
            main.handle_tb_message = Mock(return_value=True)
        elif reason == 'port':
            main.appear = lambda *a, **kw: True
        elif reason == 'empty':
            main.radar.nearest_object.return_value = None
        elif reason == 'missing':
            main.convert_radar_to_local.return_value = None
        elif reason == 'offscreen':
            main.convert_radar_to_local.side_effect = KeyError
        else:
            main._nearest_object_click_timer.reached.return_value = False
        assert not main.click_nearest_object()
        if reason == 'walking':
            main.handle_tb_message.assert_not_called()
        main.os_goto.assert_not_called()
        main.device.click.assert_not_called()

    @pytest.mark.parametrize('target', ['enemy', 'akashi'])
    def test_daemon_rescans_after_stable_map_without_expected_interaction(self, manual, target):
        main = _daemon(manual, ['moving'] + STABLE_MAP, enemy=target == 'enemy', akashi=target == 'akashi')
        assert main.click_nearest_object()
        main.os_goto.assert_called_once_with(main.convert_radar_to_local.return_value)
        main.combat.assert_not_called()
        main.os_shop_buy.assert_not_called()
        main._nearest_object_click_timer.clear.assert_called_once()
