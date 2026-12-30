from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest

from module.exception import MapWalkError
from module.map.map_grids import SelectedGrids
from module.os.fleet import BossFleet, OSFleet
from module.os.map import OSMap
from module.os.radar import Radar


@pytest.fixture
def main():
    obj = object.__new__(OSMap)
    obj.device = Mock()
    obj.config = MagicMock()
    obj.config.task.command = 'OpsiExplore'
    obj.zone = SimpleNamespace(is_port=False)
    obj.radar = Mock()
    obj.radar.predict_question.return_value = (0, -1)
    obj.view = Mock()
    obj.fleet_selector = Mock()
    for name in ('os_goto', 'handle_info_bar', 'handle_tb_message',
                 'update_os', 'predict', 'predict_radar', 'appear', 'appear_then_click'):
        setattr(obj, name, Mock(return_value=False))
    obj.convert_radar_to_local = Mock(side_effect=lambda location: location)
    return obj


def replay_radar(main, *frames):
    frames = iter(frames)

    def scan():
        main.radar = Radar(main.config)
        for location, marker in next(frames).items():
            setattr(main.radar[location], marker, True)

    main.predict_radar = scan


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


class TestMonthBoss:
    def test_first_fleet_steps_on_switch_until_boss_appears(self, main):
        replay_radar(main,
                     {(-2, 2): 'is_question', (-1, -3): 'is_question'},
                     {(-1, 4): 'is_question', (0, -1): 'is_question'},
                     {(-1, 5): 'is_question', (0, -3): 'is_enemy'})
        main.os_goto.return_value = 'stopped'
        main.month_boss_approach(drop='record')
        assert main.os_goto.call_args_list == [call((-1, -2), drop='record'), call((0, -1), drop='record')]

    def test_next_fleet_tracks_boss_after_one_question(self, main):
        prepare_boss_fleet(main)
        # Once the switch has disappeared, one move puts the boss in radar range.
        visible = {(-1, 4): 'is_question', (0, -4): 'is_enemy'}
        replay_radar(main, {(-1, 2): 'is_question'}, visible, visible, {(0, -2): 'is_enemy'}, {})
        main.os_goto.side_effect = ['stopped', 'stopped', 'combat']
        assert not main.boss_clear(is_month=True)
        drop = main.stat.new.return_value.__enter__.return_value
        assert main.os_goto.call_args_list == [
            call((0, -2), drop=drop),
            call((0, -2), wait_for='stop', drop=drop),
            call((0, -2), wait_for='combat', drop=drop),
        ]
        main.map_exit.assert_not_called()

    def test_low_resolve_fleet_follows_boss_to_standby_without_engaging(self, main):
        fleet = prepare_boss_fleet(main, low_resolve=True)
        fleet.standby_loca = (0, -1)
        replay_radar(main, {(0, 2): 'is_question'}, {(0, -4): 'is_enemy'}, {(0, -2): 'is_enemy'},
                     {(-1, 0): 'is_enemy'}, {(0, 1): 'is_enemy'})
        main.os_goto.return_value = 'stopped'
        assert not main.boss_clear(is_month=True)
        drop = main.stat.new.return_value.__enter__.return_value
        assert main.os_goto.call_args_list == [
            call((1, -2), drop=drop),
            call((0, -2), wait_for='stop', drop=drop),
            call((1, -2), wait_for='stop', drop=drop),
            call((-1, -1), wait_for='stop', drop=drop),
        ]

    def test_low_resolve_without_standby_slot_skips_attack(self, main):
        prepare_boss_fleet(main, low_resolve=True)
        assert not main.boss_clear(is_month=True)
        main.os_goto.assert_not_called()

    def test_approach_combat_does_not_chase_exit(self, main):
        prepare_boss_fleet(main)
        exit_marker = {(0, 1): 'is_question'}
        replay_radar(main, {(0, 4): 'is_question'}, exit_marker, exit_marker)
        main.os_goto.return_value = 'combat'
        assert main.boss_clear(is_month=True)
        main.os_goto.assert_called_once()
        main.map_exit.assert_called_once()

    def test_no_second_approach_after_losing_sight(self, main):
        prepare_boss_fleet(main)
        boss = {(0, -4): 'is_enemy'}
        replay_radar(main, boss, boss, {}, {})
        main.os_goto.return_value = 'stopped'
        assert not main.boss_clear(is_month=True)
        main.os_goto.assert_called_once()
        main.map_exit.assert_not_called()

    @pytest.mark.parametrize('normal,marker', [(True, 'is_exclamation'), (False, 'is_question')])
    def test_room_entry_after_port_approach(self, main, normal, marker):
        main.appear.side_effect = [False, False, False, False, True]
        replay_radar(main, {(-1, 4): 'is_port'}, {(-2, 2): 'is_port'}, {(-3, 2): 'is_port'}, {(0, -2): marker})
        main.os_goto.return_value = 'stopped'
        main.go_month_boss_room(is_normal=normal)
        assert main.os_goto.call_args_list == [call((1, 2), drop=None), call((1, 0), drop=None), call((0, -2))]


class TestBossClear:
    @pytest.mark.parametrize('side', [-1, 1])
    def test_step_limit_does_not_redirect_standby_to_boss(self, main, side):
        replay_radar(main, {(side, -2): 'is_enemy'}, {(side, 0): 'is_enemy'}, {(-side, 1): 'is_enemy'})
        main.os_goto.return_value = 'stopped'
        assert main.boss_goto(relative_position=(side, -1), has_fleet_step=True) == 'arrived'
        assert main.os_goto.call_args_list == [
            call((0, -2), wait_for='stop', drop=None), call((2 * side, -1), wait_for='stop', drop=None),
        ]

    @pytest.mark.parametrize('result,enemy,cleared', [
        ('unreachable', False, False),
        ('combat', True, False),
        ('combat', False, True),
    ])
    def test_exit_requires_combat_and_no_remaining_enemy(self, main, result, enemy, cleared):
        prepare_boss_fleet(main)
        boss = {(0, -2): 'is_enemy'}
        last = {(0, 1): 'is_question'}
        if enemy:
            last.update(boss)
        replay_radar(main, boss, boss, last)
        main.os_goto.return_value = result
        assert main.boss_clear(is_month=True) is cleared
        assert main.map_exit.called is cleared
        assert main.boss_leave.called is not cleared

    def test_unfinished_abyssal_boss_leaves_then_moves_to_standby(self, main):
        fleet = prepare_boss_fleet(main)
        fleet.standby_loca = (-1, -1)
        replay_radar(main, {(0, -1): 'is_enemy'}, {}, {(0, -1): 'is_enemy'}, {(1, 1): 'is_enemy'})
        main.os_goto.side_effect = ['combat', 'stopped']
        assert not main.boss_clear()
        main.boss_leave.assert_called_once()
        drop = main.stat.new.return_value.__enter__.return_value
        assert main.os_goto.call_args_list == [
            call((0, -1), wait_for='combat', drop=drop), call((-1, -2), wait_for='stop', drop=drop),
        ]


class TestQuestionGoto:
    def test_abyssal_question_tracks_new_position_after_refocus(self, main):
        main.view.select.side_effect = [SelectedGrids([])] + [SelectedGrids([object()])] * 3
        main.fleet_reset_view = Mock(return_value=True)
        main.wait_until_camera_stable = Mock()
        replay_radar(main, {}, {(0, -4): 'is_question'}, {(0, -2): 'is_question'}, {})
        main.os_goto.side_effect = ['stopped', 'recheck']
        main.question_goto(has_fleet_step=True)
        main.wait_until_camera_stable.assert_called_once_with()
        assert main.os_goto.call_args_list == [call((0, -2)), call((0, -2))]

    def test_question_offscreen_rechecks_without_click(self, main):
        replay_radar(main, {(1, -2): 'is_question'}, {})
        main.view.select.return_value = SelectedGrids([object()])
        main.convert_radar_to_local.side_effect = KeyError((6, 2))
        main.question_goto()
        main.device.screenshot.assert_called_once_with()
        main.os_goto.assert_not_called()

    def test_no_retry_after_unreachable_question(self, main):
        replay_radar(main, {(-4, -2): 'is_question'}, {})
        main.view.select.return_value = SelectedGrids([object()])
        main.os_goto.return_value = 'unreachable'
        main.question_goto(has_fleet_step=True)
        main.os_goto.assert_called_once_with((-1, -2))
