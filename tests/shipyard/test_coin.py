from unittest.mock import Mock

import pytest

from module.shipyard import shipyard_reward


@pytest.mark.parametrize('readings, expected', [
    ([21, 53090, 53090], 53090),
    ([4, 0, 4, 5], 0),
    ([0, 0, 21, 21], 21),
])
def test_shipyard_requires_consecutive_positive_coin_reads(monkeypatch, readings, expected):
    timer = Mock()
    timer.start.return_value.reached.side_effect = [False] * (len(readings) - 2) + [True]
    monkeypatch.setattr(shipyard_reward, 'Timer', Mock(return_value=timer))
    main = Mock()
    main.shipyard_set_focus.return_value = False
    main._shipyard_get_coin.side_effect = readings

    shipyard_reward.RewardShipyard.shipyard_run(main, series=1, index=1, count=6)

    assert main._coin_count == expected
    assert main.device.screenshot.call_count == len(readings) - 1
