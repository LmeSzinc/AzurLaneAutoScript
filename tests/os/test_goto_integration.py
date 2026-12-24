from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest

from module.exception import MapWalkError
from module.map.map_grids import SelectedGrids
from module.os.fleet import OSFleet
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
