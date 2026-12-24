from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest

from module.exception import MapWalkError
from module.map.map_grids import SelectedGrids
from module.map_detection.os_grid import OSGridInfo
from module.os.fleet import BossFleet, OSFleet
from module.os.map import OSMap


@pytest.fixture
def main():
    obj = object.__new__(OSMap)
    obj.device = Mock()
    obj.config = MagicMock()
    obj.config.task.command = 'OpsiExplore'
    obj.zone = SimpleNamespace(is_port=False)
    obj.radar = Mock()
    obj.view = Mock()
    obj.fleet_selector = Mock()
    obj._solved_map_event = set()
    for name in ('os_goto', 'os_auto_search_run', 'handle_info_bar', 'handle_tb_message',
                 'update_os', 'predict', 'predict_radar', 'appear', 'appear_then_click'):
        setattr(obj, name, Mock(return_value=False))
    obj.convert_radar_to_local = Mock(side_effect=lambda location: location)
    return obj


def radar_targets(*locations):
    return [SelectedGrids([SimpleNamespace(location=loc)] if loc else []) for loc in locations]


def show_event(main, event):
    grid = OSGridInfo()
    grid.location = (8, 4)
    if event:
        setattr(grid, event, True)
    main.view.select.side_effect = lambda **kw: [grid] if kw.get(event) else []
    main.radar.predict_question.return_value = (0, -1)
    main.convert_radar_to_local = Mock(return_value=grid)
    return grid


def prepare_boss_fleet(main, low_resolve=False):
    fleet = BossFleet(1)
    main.stat = MagicMock()
    main.parse_fleet_filter = Mock(return_value=[fleet])
    main.fleet_set = Mock(return_value=True)
    main.handle_os_map_fleet_lock = Mock()
    main.fleet_low_resolve_appear = Mock(return_value=low_resolve)
    main.map_exit = Mock()
    main.boss_leave = Mock()
    return fleet


class TestPortGoto:
    def test_port_rechecks_route_and_keeps_reentry_recovery(self, main):
        main.radar.port_predict.side_effect = [(6, -3), (1, 0)]
        main.os_goto.side_effect = ['recheck', 'unreachable']
        with pytest.raises(MapWalkError):
            OSFleet.port_goto(main)
        early_stop = main.os_goto.call_args.kwargs['early_stop']
        assert main.os_goto.call_args_list == [
            call((3, -2), early_stop=early_stop), call((1, 0), early_stop=early_stop),
        ]
        assert not early_stop()
        main.appear.return_value = True
        assert early_stop()
        main.device.click.assert_not_called()

    def test_port_button_is_enough_even_if_radar_lost_the_port(self, main):
        main.appear.return_value = True
        OSFleet.port_goto(main)
        main.radar.port_predict.assert_not_called()
        main.os_goto.assert_not_called()

    def test_port_radar_only_route_ignores_entrance(self, main):
        main.appear.return_value = True
        main.radar.port_predict.side_effect = [(1, 0), (0, 0)]
        OSFleet.port_goto(main, allow_port_arrive=False)
        main.os_goto.assert_called_once_with((1, 0), early_stop=None)


class TestBossGoto:
    def test_boss_waits_for_combat_only_on_final_step(self, main):
        main.radar.select.side_effect = radar_targets((3, -4), (2, -2), (1, 0))
        main.os_goto.side_effect = ['stopped', 'recheck', 'combat']
        drop = object()
        main.boss_goto(has_fleet_step=True, drop=drop)
        assert main.os_goto.call_args_list == [
            call((1, -2), wait_for='stop', drop=drop),
            call((1, -2), wait_for='stop', drop=drop),
            call((1, 0), wait_for='combat', drop=drop),
        ]
        assert main.predict_radar.call_count == 3
        main.device.click.assert_not_called()

    @pytest.mark.parametrize('side', [-1, 1])
    def test_standby_step_limit_does_not_redirect_to_boss(self, main, side):
        # The three-step limit clips (2 * side, -2) onto the boss at (side, -2).
        main.radar.select.side_effect = radar_targets((side, -2), (side, 0), (-side, 1))
        main.os_goto.return_value = 'stopped'
        assert main.boss_goto(relative_position=(side, -1), has_fleet_step=True) == 'arrived'
        assert main.os_goto.call_args_list == [
            call((0, -2), wait_for='stop', drop=None),
            call((2 * side, -1), wait_for='stop', drop=None),
        ]


class TestMonthBoss:
    def test_month_boss_standby_can_follow_visible_boss_for_multiple_steps(self, main):
        fleet = prepare_boss_fleet(main, low_resolve=True)
        fleet.standby_loca = (0, -1)
        main.radar.select.side_effect = radar_targets(None, (0, 2), (0, -4), (0, -2), (-1, 0), (0, 1))
        main.os_goto.return_value = 'stopped'
        assert not main.boss_clear(is_month=True)
        drop = main.stat.new.return_value.__enter__.return_value
        assert main.os_goto.call_args_list == [
            call((1, -2), drop=drop),
            call((0, -2), wait_for='stop', drop=drop),
            call((1, -2), wait_for='stop', drop=drop),
            call((-1, -1), wait_for='stop', drop=drop),
        ]
        assert main.radar.select.call_args_list.count(call(is_question=True)) == 1

    @pytest.mark.parametrize('outcome', ['stopped', 'recheck', 'combat'])
    def test_month_boss_standby_only_uses_one_question(self, main, outcome):
        main.radar.select.side_effect = radar_targets(None, (-1, 5))
        main.os_goto.return_value = outcome
        main.month_boss_approach(relative_position=(0, -1))
        main.os_goto.assert_called_once_with((0, -2), drop=None)

    def test_month_boss_visible_skips_approach(self, main):
        main.radar.select.side_effect = radar_targets((0, -2))
        main.month_boss_approach()
        main.radar.select.assert_called_once_with(is_enemy=True)
        main.os_goto.assert_not_called()

    def test_month_boss_after_approach_combat_does_not_chase_exit(self, main):
        prepare_boss_fleet(main)
        main.radar.select.side_effect = radar_targets(None, (0, 4), None, None, (0, 1))
        main.os_goto.return_value = 'combat'
        assert main.boss_clear(is_month=True)
        main.os_goto.assert_called_once()
        main.map_exit.assert_called_once()

    def test_month_boss_skips_current_cell_on_approach(self, main):
        main.radar.select.side_effect = radar_targets(None, (-1, 5))
        main.month_boss_approach(relative_position=(0, 1))
        main.update_os.assert_not_called()
        main.os_goto.assert_not_called()

    @pytest.mark.parametrize('normal,exclamation', [(True, True), (False, True), (False, False)])
    def test_month_room_uses_current_entrance_and_waits_for_exit_button(self, main, normal, exclamation):
        main.appear.side_effect = [False, False, False, True]
        targets = radar_targets((-2, 4), (-3, 2), (0, -2))
        if not exclamation:
            targets.insert(2, SelectedGrids([]))
        main.radar.select.side_effect = targets
        main.os_goto.side_effect = ['recheck', 'stopped']
        main.go_month_boss_room(is_normal=normal)
        assert main.os_goto.call_args_list == [call((1, 2), drop=None), call((0, -2))]
        expected = call(is_exclamation=True) if exclamation else call(is_question=True)
        assert main.radar.select.call_args_list[-1] == expected
        assert main.update_os.call_count == 2

    @pytest.mark.parametrize('approach', ['stopped', 'recheck', 'combat'])
    def test_month_boss_attacks_when_visible_after_approach(self, main, approach):
        prepare_boss_fleet(main)
        targets = [None, (0, 5), (0, -2)]
        if approach != 'combat':
            targets.append((0, -2))
        main.radar.select.side_effect = radar_targets(*targets, None, (0, 1))
        main.os_goto.side_effect = [approach, 'combat']
        assert main.boss_clear(is_month=True)
        drop = main.stat.new.return_value.__enter__.return_value
        assert main.os_goto.call_args_list == [
            call((1, -1), drop=drop), call((0, -2), wait_for='combat', drop=drop),
        ]

    def test_month_boss_does_not_repeat_approach_after_losing_sight(self, main):
        prepare_boss_fleet(main)
        main.radar.select.side_effect = radar_targets((0, -4), (0, -4), None)
        main.os_goto.return_value = 'stopped'
        assert not main.boss_clear(is_month=True)
        main.os_goto.assert_called_once()
        main.device.screenshot.assert_not_called()
        main.map_exit.assert_not_called()

    @pytest.mark.parametrize('second,waypoint', [(None, (1, -2)), ((-1, 0), (-1, 0))])
    def test_month_boss_uses_second_question_or_offset(self, main, second, waypoint):
        questions = [SimpleNamespace(location=(0, 5))]
        if second:
            questions.append(SimpleNamespace(location=second))
        main.radar.select.side_effect = radar_targets(None, (0, 5), None) + [SelectedGrids(questions)]
        main.os_goto.side_effect = ['stopped', 'combat']
        assert main.month_boss_approach(drop='record') == 'combat'
        assert main.os_goto.call_args_list == [call((1, -1), drop='record'), call(waypoint, drop='record')]


class TestBossClear:
    @pytest.mark.parametrize('is_month', [True, False])
    def test_unfinished_boss_leaves_and_uses_direct_standby_move(self, main, is_month):
        fleet = prepare_boss_fleet(main)
        fleet.standby_loca = (-1, -1)
        actions = Mock()
        main.month_boss_approach = actions.approach
        main.boss_goto = actions.goto
        main.boss_leave = actions.leave
        main.boss_goto.side_effect = ['combat', 'arrived']
        main.radar.select.return_value = SelectedGrids([])
        assert not main.boss_clear(is_month=is_month)
        drop = main.stat.new.return_value.__enter__.return_value
        expected = [call.approach((0, 0), True, drop)] if is_month else []
        assert actions.mock_calls == expected + [
            call.goto((0, 0), True, drop), call.leave(),
            call.goto(relative_position=(-1, -1), has_fleet_step=True, drop=drop),
        ]
        main.map_exit.assert_not_called()

    @pytest.mark.parametrize('standby', [(0, -1), (0, 0)])
    def test_low_resolve_fleet_only_moves_to_assigned_standby(self, main, standby):
        fleet = prepare_boss_fleet(main, low_resolve=True)
        fleet.standby_loca = standby
        main.radar.select.side_effect = radar_targets(None, (-1, 5), None)
        main.os_goto.return_value = 'stopped'
        assert not main.boss_clear(is_month=True)
        if standby == (0, 0):
            main.os_goto.assert_not_called()
        else:
            main.os_goto.assert_called_once_with((0, -2), drop=main.stat.new.return_value.__enter__.return_value)
        main.map_exit.assert_not_called()

    @pytest.mark.parametrize('result,enemy,cleared', [
        ('unreachable', None, False),
        ('combat', (0, -2), False),
        ('combat', None, True),
    ])
    def test_month_boss_clear_requires_combat_and_no_remaining_enemy(self, main, result, enemy, cleared):
        prepare_boss_fleet(main)
        main.month_boss_approach = Mock(return_value=None)
        main.boss_goto = Mock(return_value=result)
        main.radar.select.side_effect = lambda **kw: radar_targets(enemy if kw.get('is_enemy') else (0, 1))[0]
        assert main.boss_clear(is_month=True) is cleared
        assert main.map_exit.called is cleared
        assert main.boss_leave.called is not cleared


class TestRelativeGoto:
    def test_relative_goto_keeps_offset_and_step_limit(self, main):
        main.radar.select.side_effect = radar_targets((-1, 4))
        main.relative_goto(is_port=True, relative_position=(3, -2), has_fleet_step=True)
        main.os_goto.assert_called_once_with((1, 2), drop=None)
        main.device.click.assert_not_called()

    def test_relative_goto_rejects_missing_second_target(self, main):
        main.radar.select.side_effect = radar_targets((0, 1))
        with pytest.raises(IndexError):
            main.relative_goto(is_question=True, index=1)
        main.os_goto.assert_not_called()

    @pytest.mark.parametrize('target', [None, (0, 1)])
    def test_missing_grid_skips_goto(self, main, target):
        main.radar.select.side_effect = radar_targets(target, None, target, None)
        main.convert_radar_to_local = Mock(return_value=None)
        main.relative_goto(is_port=True)
        main.month_boss_approach(relative_position=(0, -1), drop='record')
        main.os_goto.assert_not_called()
        assert main.device.screenshot.call_count == (2 if target else 1)
        main.device.click.assert_not_called()


class TestQuestionGoto:
    def test_abyssal_question_refreshes_view_after_stopping(self, main):
        main.radar.select.side_effect = radar_targets((0, -4), (0, -2), None)
        main.view.select.return_value = SelectedGrids([object()])
        main.os_goto.side_effect = ['stopped', 'recheck']
        main.question_goto(has_fleet_step=True)
        assert main.os_goto.call_count == 2
        assert main.predict_radar.call_count == 3
        assert main.update_os.call_count == main.predict.call_count == 3

    def test_abyssal_question_rescans_after_refocusing(self, main):
        main.view.select.side_effect = [SelectedGrids([]), SelectedGrids([object()])]
        main.fleet_reset_view = Mock(return_value=True)
        main.wait_until_camera_stable = Mock()
        main.radar.select.side_effect = radar_targets((1, -2))
        main.os_goto.return_value = 'unreachable'
        main.question_goto()
        main.wait_until_camera_stable.assert_called_once_with()
        assert main.predict.call_count == 2
        main.os_goto.assert_called_once_with((1, -2))

    @pytest.mark.parametrize('missing', [None, KeyError((6, 2))])
    def test_abyssal_question_rechecks_missing_grid_without_clicking(self, main, missing):
        main.radar.select.side_effect = radar_targets((1, -2), None)
        main.view.select.return_value = SelectedGrids([object()])
        main.convert_radar_to_local.side_effect = [missing]
        main.question_goto()
        main.device.screenshot.assert_called_once_with()
        main.os_goto.assert_not_called()

    def test_abyssal_question_refreshes_radar_on_unreachable(self, main):
        main.radar.select.side_effect = radar_targets((-4, -2))
        main.view.select.return_value = SelectedGrids([object()])
        main.os_goto.return_value = 'unreachable'
        main.question_goto(has_fleet_step=True)
        main.os_goto.assert_called_once_with((-1, -2))
        assert main.predict_radar.call_count == 2


class TestMapEvents:
    @pytest.mark.parametrize('entry,event,wait_for', [
        ('clear_question', 'is_akashi', 'akashi'),
        ('clear_question', 'is_logging_tower', 'story'),
        ('clear_question', 'is_scanning_device', 'story'),
        ('map_rescan_current', 'is_exploration_container', 'get_items'),
        ('map_rescan_current', 'is_exploration_reward', 'get_items'),
        ('map_rescan_current', 'is_akashi', 'akashi'),
        ('map_rescan_current', 'is_logging_tower', 'story'),
        ('map_rescan_current', 'is_scanning_device', 'story'),
    ])
    def test_event_requires_specific_interaction(self, main, event, wait_for, entry):
        grid = show_event(main, event)
        main.os_goto.return_value = wait_for
        drop = object()
        assert getattr(main, entry)(drop=drop)
        main.os_goto.assert_called_once_with(grid, wait_for=wait_for, drop=drop)
        options = dict(STORY_ALLOW_SKIP=False)
        if event == 'is_exploration_container':
            options['STORY_OPTION'] = 1
        if event == 'is_exploration_reward':
            main.config.temporary.assert_not_called()
        else:
            main.config.temporary.assert_called_once_with(**options)
        assert main._solved_map_event == {event}
        if event == 'is_scanning_device':
            main.os_auto_search_run.assert_called_once_with(drop=drop)
        else:
            main.os_auto_search_run.assert_not_called()
        main.device.click.assert_not_called()

    @pytest.mark.parametrize('result', ['combat', 'recheck', 'unreachable'])
    def test_device_interruption_does_not_start_auto_search(self, main, result):
        show_event(main, 'is_scanning_device')
        main.os_goto.return_value = result
        assert not main.map_rescan_current()
        assert not main._solved_map_event
        main.os_auto_search_run.assert_not_called()

    def test_unknown_question_rescans_and_accepts_actual_shop(self, main):
        grid = show_event(main, None)
        main.os_goto.side_effect = ['stopped', 'recheck', 'akashi']
        assert main.clear_question()
        assert main.os_goto.call_args_list == [call(grid, wait_for='stop', drop=None)] * 3
        assert main.view.predict.call_count == 3
        assert main._solved_map_event == {'is_akashi'}

    def test_blocked_question_does_not_repeat_click(self, main):
        show_event(main, 'is_logging_tower')
        main.os_goto.return_value = 'unreachable'
        assert not main.clear_question()
        main.os_goto.assert_called_once()
        assert not main._solved_map_event

    def test_akashi_interruption_leaves_shop_unsolved(self, main):
        grid = show_event(main, 'is_akashi')
        main.os_goto.return_value = 'combat'
        assert not main.map_rescan_current()
        main.os_goto.assert_called_once_with(grid, wait_for='akashi', drop=None)
        assert not main._solved_map_event

    def test_mechanism_accepts_stable_stop(self, main):
        grid = show_event(main, 'is_fleet_mechanism')
        main.os_goto.return_value = 'stopped'
        assert main.map_rescan_current()
        main.os_goto.assert_called_once_with(grid, drop=None, early_stop=main.tb_message_appear)
        assert main._solved_fleet_mechanism
        assert not main._solved_map_event
        main.os_auto_search_run.assert_not_called()
        assert main.map_rescan_current(drop='record')
        assert main._solved_map_event == {'is_fleet_mechanism'}
        main.os_auto_search_run.assert_called_once_with(drop='record')
        main.radar.predict_question.assert_not_called()

    @pytest.mark.parametrize('result', ['recheck', 'unreachable', 'combat'])
    def test_mechanism_does_not_count_interrupted_move(self, main, result):
        show_event(main, 'is_fleet_mechanism')
        main.os_goto.return_value = result
        assert not main.map_rescan_current()
        assert not main._solved_fleet_mechanism
        main.os_auto_search_run.assert_not_called()
