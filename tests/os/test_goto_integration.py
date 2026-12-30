from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest

from module.exception import MapWalkError
from module.map.map_grids import SelectedGrids
from module.os.fleet import OSFleet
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
    @pytest.mark.parametrize('normal,marker', [(True, 'is_exclamation'), (False, 'is_question')])
    def test_room_entry_after_port_approach(self, main, normal, marker):
        main.appear.side_effect = [False, False, False, False, True]
        replay_radar(main, {(-1, 4): 'is_port'}, {(-2, 2): 'is_port'}, {(-3, 2): 'is_port'}, {(0, -2): marker})
        main.os_goto.return_value = 'stopped'
        main.go_month_boss_room(is_normal=normal)
        assert main.os_goto.call_args_list == [call((1, 2), drop=None), call((1, 0), drop=None), call((0, -2))]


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
