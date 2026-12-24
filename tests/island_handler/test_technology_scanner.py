from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.base.utils import load_image
from module.exception import GameStuckError
from module.island_handler.production_planner import IslandProductionPlanner
from module.island_handler.technology_scanner import (
    DIC_ISLAND_TECHNOLOGY, IslandTechnologyScanner, LEFT_STRIP, TECHNOLOGY_LENGTH,
)


def make_scanner():
    scanner = object.__new__(IslandTechnologyScanner)
    scanner.device = SimpleNamespace(image=np.full((720, 1280, 3), 210, dtype=np.uint8),
                                     screenshot=Mock(), click_record_remove=Mock())
    scanner.ui_ensure = Mock()
    scanner.config = Mock()
    return scanner


def test_all_tabs_use_real_chart_positions():
    # Reconstruct a viewport from each reference chart, including a missed drag.
    scanner = make_scanner()

    def render():
        frame = scanner.device.image
        frame.fill(70)
        view = scanner.chart[:, scanner.x:scanner.x + 1280 - LEFT_STRIP]
        frame[:, LEFT_STRIP:][view > 0] = 230

    def select(tab):
        scanner.tab = tab
        scanner.chart = load_image(f'./assets/island/technology/technology_chart_{tab}.png')
        scanner.x = 0
        scanner.missed = False
        return True

    def swipe(forward):
        if scanner.tab == 5 and not scanner.missed and scanner.x == 600 and forward:
            scanner.missed = True
            return
        scanner.x = min(max(0, scanner.x + (600 if forward else -600)), TECHNOLOGY_LENGTH[str(scanner.tab)])

    scanner.device.screenshot = render
    scanner._island_technology_side_navbar_get_active = lambda: scanner.tab
    scanner.island_technology_side_navbar_ensure = Mock(side_effect=select)
    scanner._island_technology_swipe = swipe
    status = scanner.scan_all()
    assert set(status) == {key for key, info in DIC_ISLAND_TECHNOLOGY.items() if 2 <= info['tech_belong'] <= 6}
    assert status[550204]
    assert scanner.island_technology_side_navbar_ensure.call_count == 5


def test_blank_chart_is_not_an_origin():
    scanner = make_scanner()
    scanner.device.image.fill(70)
    assert scanner.get_technology_view_position(5) is None


def test_retry_discards_partial_results_and_only_rescans_failed_tab(monkeypatch):
    scanner = make_scanner()
    monkeypatch.setattr('module.island_handler.technology_scanner.DIC_ISLAND_TECHNOLOGY', {
        1: dict(tech_belong=2, axis=(1, 3)), 2: dict(tech_belong=5, axis=(1, 3)),
        3: dict(tech_belong=5, axis=(37, 3)),
    })
    tabs = []

    def select(tab):
        tabs.append(tab)
        scanner.device.image.fill(80 if len(tabs) == 3 else 220)
        scanner.x = 0
        return True

    def swipe(forward):
        if len(tabs) == 3 and forward:
            scanner.x = TECHNOLOGY_LENGTH['5']

    scanner.island_technology_side_navbar_ensure = select
    scanner._island_technology_side_navbar_get_active = lambda: tabs[-1]
    scanner._island_technology_swipe = swipe
    scanner.get_technology_view_position = lambda tab: scanner.x
    assert scanner.scan_all() == {1: True, 2: False, 3: False}
    assert tabs == [2, 5, 5]


def test_stalled_scan_does_not_write_or_solve(monkeypatch):
    scanner = make_scanner()
    scanner.island_technology_side_navbar_ensure = Mock(return_value=True)
    scanner._island_technology_side_navbar_get_active = lambda: 5
    scanner._island_technology_swipe = Mock()
    scanner.get_technology_view_position = lambda tab: 0
    monkeypatch.setattr('module.island_handler.technology_scanner.DIC_ISLAND_TECHNOLOGY', {
        1: dict(tech_belong=5, axis=(1, 3)), 2: dict(tech_belong=5, axis=(37, 3)),
    })
    planner = object.__new__(IslandProductionPlanner)
    planner.config = scanner.config
    planner.device = scanner.device
    planner.config.cross_get.side_effect = ['1: true', True]
    monkeypatch.setattr('module.island_handler.production_planner.IslandTechnologyScanner', lambda *args: scanner)
    with pytest.raises(GameStuckError, match='tab 5'):
        planner.run()
    scanner.config.cross_set.assert_not_called()
    scanner.config.multi_set.assert_not_called()
    assert scanner.island_technology_side_navbar_ensure.call_count == 2


def test_fully_observed_locked_nodes_are_valid():
    scanner = make_scanner()
    scanner.device.image.fill(100)
    scanner._island_technology_side_navbar_get_active = lambda: 5
    scanner.island_technology_side_navbar_ensure = lambda tab: True
    scanner.get_technology_view_position = lambda tab: 0
    assert scanner._scan_technology_tab(5, {1: (135, 106)}) == {1: False}
