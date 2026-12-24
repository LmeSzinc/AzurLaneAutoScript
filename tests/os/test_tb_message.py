from types import SimpleNamespace
from unittest.mock import Mock

import module.base.timer as timer_module
from module.map.camera import Camera
from module.os.map import OSMap
from module.os_handler.assets import IN_MAP, TB_MESSAGE


def make_map(monkeypatch, *frames):
    frames = iter(frames)
    main = object.__new__(OSMap)
    main.device = SimpleNamespace(image=next(frames))
    clock = SimpleNamespace(now=1000.)

    def screenshot():
        clock.now += 0.35
        main.device.image = next(frames)

    def match(button, offset):
        return {
            TB_MESSAGE: main.device.image != 'clear',
            IN_MAP: main.device.image != 'story',
        }[button]

    monkeypatch.setattr(timer_module, 'time', lambda: clock.now)
    main.device.screenshot = Mock(side_effect=screenshot)
    main.appear = match
    main.match_template_color = match
    return main


def test_no_tb_message_skips_wait_loop(monkeypatch):
    main = make_map(monkeypatch, 'clear')
    main.loop = Mock()
    main.match_template_color = Mock()
    assert not main.handle_tb_message()
    main.loop.assert_not_called()
    main.match_template_color.assert_not_called()


def test_tb_message_does_not_wait_behind_story(monkeypatch):
    main = make_map(monkeypatch, 'story')
    assert not main.handle_tb_message()
    main.device.screenshot.assert_not_called()


def test_tb_message_waits_through_gaps_before_scan(monkeypatch):
    main = make_map(monkeypatch, 'tb', 'clear', 'tb', 'clear', 'clear')
    scan = Mock(return_value=True)
    monkeypatch.setattr(Camera, '_update_view', scan)
    assert not main._update_view()
    scan.assert_not_called()
    assert main.device.screenshot.call_count == 4
    assert main.device.image == 'clear'
    assert main._update_view()
    scan.assert_called_once()


def test_tb_message_yields_to_story(monkeypatch):
    main = make_map(monkeypatch, 'tb', 'story')
    assert main.handle_tb_message()
    assert main.device.image == 'story'
