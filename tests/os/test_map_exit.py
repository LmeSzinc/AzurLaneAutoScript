from unittest.mock import Mock

import pytest

from module.os.assets import MAP_EXIT, MAP_GOTO_GLOBE
from module.os.map_operation import OSMapOperation


@pytest.mark.parametrize('frames, clicks', [
    # Portal already returned the fleet to a regular zone.
    (['regular'] * 4, 0),
    # A missing retreat button alone is inconclusive. Restart the timer
    # after losing the map or the overview button during a transition.
    (['regular'] * 3 + ['loading'] + ['regular'] * 3 + ['unknown'] * 4 + ['regular'] * 4, 0),
    # An actual retreat still needs the map event, even with transient detections.
    (['regular', 'special'] + ['regular'] * 4 + ['event'] + ['unknown'] * 4, 1),
])
def test_map_exit(monkeypatch, frames, clicks):
    task = Mock()
    now = 100
    monkeypatch.setattr('module.base.timer.time', lambda: now)
    visited = []

    def loop():
        nonlocal now
        for frame in frames:
            visited.append(frame)
            yield frame
            now += 0.5
        pytest.fail('map_exit kept waiting after reaching the regular map')

    def appear(button, **kwargs):
        if button == MAP_EXIT:
            return visited[-1] == 'special'
        if button == MAP_GOTO_GLOBE:
            assert kwargs['offset'] == (20, 20)
            return visited[-1] == 'regular'
        return False

    clicked = []

    def appear_then_click(button, **kwargs):
        if appear(button, **kwargs):
            clicked.append(button)
            return True
        return False

    task.loop = loop
    task.appear = appear
    task.is_in_special_zone.side_effect = lambda: OSMapOperation.is_in_special_zone(task)
    task.is_in_map.side_effect = lambda: visited[-1] not in ('loading', 'event')
    task.appear_then_click = appear_then_click
    task.handle_popup_confirm.return_value = False
    task.handle_map_event.side_effect = lambda: visited[-1] == 'event'

    OSMapOperation.map_exit(task)

    assert visited == frames
    assert clicked == [MAP_EXIT] * clicks
    task.zone_init.assert_called_once_with()
