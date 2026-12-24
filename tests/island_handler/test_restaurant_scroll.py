from types import SimpleNamespace

import numpy as np
import pytest

from module.island_handler.assets import ISLAND_RESTAURANT_SCROLL_BOTTOM, ISLAND_RESTAURANT_SCROLL_TOP
from module.island_handler.restaurant import IslandRestaurant
from module.testing.screenshot_device import ScreenshotDevice


def menu_frame(main, bottom, bounce=False):
    # Use the shipped endpoint templates and the card notches, without OCR or a game client.
    frame = np.full((720, 1280, 3), 240, dtype=np.uint8)
    dx = main._restaurant_offset_x
    frame[207:407, 1040 + dx:1043 + dx] = 205
    y = 207 if bottom else 257
    frame[y:y + 150, 1040 + dx:1043 + dx] = 119
    marker = ISLAND_RESTAURANT_SCROLL_BOTTOM if bottom else ISLAND_RESTAURANT_SCROLL_TOP
    marker.ensure_template()
    left, top, right, end = marker.area
    frame[top:end, left + dx:right + dx] = marker.image
    grid = main.restaurant_grid.move((0, 24)) if bottom else main.restaurant_grid
    for row in range(2):
        for col in range(5):
            x, y = grid[col, row].area[:2]
            y += 4 + row + (3 if bounce else 0)
            frame[y:y + 4, x + 27:x + 58] = (32, 68, 94)
    return frame


@pytest.mark.parametrize('bottom', [True, False])
@pytest.mark.parametrize('dx', [0, 150])
@pytest.mark.parametrize('arrived', [True, False])
def test_missed_scrollbar_tap_uses_list_swipe(monkeypatch, bottom, dx, arrived):
    main = object.__new__(IslandRestaurant)
    main._restaurant_offset_x = dx
    start_frame = menu_frame(main, not bottom)
    main.device = ScreenshotDevice(start_frame)
    bouncing = menu_frame(main, bottom, bounce=True)
    ready = menu_frame(main, bottom)

    def loop(timeout):
        for frame in (start_frame, start_frame, bouncing, ready if arrived else bouncing):
            main.device.image = frame
            yield frame

    main.loop = loop
    monkeypatch.setattr('module.island_handler.restaurant.Timer.reached_and_reset', lambda self: True)

    assert main._restaurant_menu_to_end(bottom) is arrived
    assert len(main.device.clicks) == 1
    start, end = main.device.swipes[0]
    assert len(main.device.swipes) == 1
    assert start[0] == end[0] == 800 + dx
    assert (start[1] > end[1]) == bottom
    if arrived:
        assert main.device.image is ready


def test_third_row_added_once_after_a_missed_tap(monkeypatch):
    main = object.__new__(IslandRestaurant)
    main._restaurant_offset_x = 0
    top = menu_frame(main, False)
    bottom = menu_frame(main, True)
    main.device = ScreenshotDevice(top)

    def loop(timeout):
        for _ in range(4):
            main.device.image = bottom if main.device.swipes else top
            yield main.device.image

    def scan(grid):
        rows = ('second', 'third') if grid.origin[1] == 232 else ('first', 'second')
        return [SimpleNamespace(name=name) for name in rows]

    main.loop = loop
    main.scan_item_grid = scan
    monkeypatch.setattr('module.island_handler.restaurant.Timer.reached_and_reset', lambda self: True)
    assert [item.name for item in main.scan_all_items()] == ['first', 'second', 'third']
