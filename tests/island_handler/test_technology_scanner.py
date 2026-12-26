from unittest.mock import Mock

import numpy as np
import pytest

from module.exception import GameStuckError
from module.island_handler.technology_scanner import IslandTechnologyScanner, TECHNOLOGY_LENGTH


def scanner_with_positions(tab_five):
    scanner = Mock(spec=IslandTechnologyScanner)
    scanner.device = Mock(image=np.full((720, 1280, 3), 255, dtype=np.uint8))
    scanner.loop.side_effect = lambda: range(30)
    positions = {}
    for tab in range(2, 7):
        end = TECHNOLOGY_LENGTH[str(tab)]
        positions[tab] = iter([*range(0, end, 600), end, end])
    positions[5] = iter(tab_five)
    scanner.get_technology_view_position.side_effect = lambda tab: next(positions[tab])
    scanner.scan_all.side_effect = lambda: IslandTechnologyScanner.scan_all(scanner)
    return scanner


def test_missed_swipe_does_not_end_the_tab():
    scanner = scanner_with_positions([0, 0, *range(600, 4300, 600), 4349, 4349])
    assert scanner.scan_all()[550204]


def test_incomplete_scan_is_not_saved():
    scanner = scanner_with_positions([0] * 30)
    scanner.config = Mock()
    with pytest.raises(GameStuckError):
        IslandTechnologyScanner.get_technology_status(scanner, dump_key='status')
    scanner.config.cross_set.assert_not_called()
