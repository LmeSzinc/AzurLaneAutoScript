import io
import json
import struct
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest
import yaml

from module.device.device import Device
from module.device.method import framebus as fb
from module.exception import RequestHumanTakeover


class Stream:
    """Fragment replies to exercise exact-length reads."""
    def __init__(self, reply):
        self.incoming = io.BytesIO(reply)
        self.writes = []
        self.closed = False

    def recv(self, n):
        return self.incoming.read(min(3, n))

    def sendall(self, data):
        self.writes.append(data)

    def close(self):
        self.closed = True


@pytest.fixture
def device(tmp_path, monkeypatch):
    dev = object.__new__(Device)
    dev.serial = '127.0.0.1:5555'
    dev.config = SimpleNamespace(Emulator_ControlMethod='FrameBus', Emulator_ScreenshotMethod='FrameBus')
    dev.handle_control_check = Mock()
    dev.click_adb = Mock()
    dev.swipe_adb = Mock()
    dev.screenshot_adb = Mock()
    monkeypatch.setenv('FRAMEBUS_DEVICES', json.dumps({dev.serial: str(tmp_path)}))
    return dev


def test_opt_in_config():
    root = Path(__file__).resolve().parents[2] / 'module/config/argument'
    source = yaml.safe_load((root / 'argument.yaml').read_text(encoding='utf8'))['Emulator']
    generated = json.loads((root / 'args.json').read_text(encoding='utf8'))['Alas']['Emulator']
    for key, default in [('ScreenshotMethod', 'auto'), ('ControlMethod', 'MaaTouch')]:
        assert source[key]['value'] == generated[key]['value'] == default
        assert source[key]['option'] == generated[key]['option']
        assert generated[key]['option'][-1] == 'FrameBus'


def test_device_mapping(device, monkeypatch, tmp_path):
    assert fb.directory(device.serial) == fb.os.path.normcase(str(tmp_path))
    for value in ['{}', 'invalid', '{"a":"path","a":"path"}', '{"a":"relative"}',
                  json.dumps({'a': str(tmp_path), 'b': str(tmp_path / 'x' / '..')})]:
        monkeypatch.setenv('FRAMEBUS_DEVICES', value)
        with pytest.raises(ValueError):
            fb.directory('a')


def test_unconfigured_uses_adb(device, monkeypatch):
    monkeypatch.delenv('FRAMEBUS_DEVICES')
    monkeypatch.setattr(fb, '_connect', Mock(side_effect=AssertionError))
    assert device.screenshot_methods['FrameBus']() is device.screenshot_adb.return_value
    device.click_methods['FrameBus'](4, 7)
    device.click_adb.assert_called_once_with(4, 7)
    device.swipe((4, 7), (30, 60), duration=0.2)
    device.swipe_adb.assert_called_once_with([4, 7], [30, 60], duration=0.5)


def header(seq=1, **changes):
    fields = dict(magic=b'FB02', width=1280, height=720, mode=3, stride=5120, flags=0)
    fields.update(changes)
    return fb.HEADER.pack(*fields.values(), seq, 0, 0, 0)


@pytest.fixture
def slot(monkeypatch):
    slot = SimpleNamespace(buffer=bytearray(fb.CAPACITY), close=Mock())
    monkeypatch.setattr(fb, '_slot', lambda sock, tag: slot)
    return slot


def test_capture_ack_copy_and_release(device, slot, monkeypatch):
    device.config.Emulator_ControlMethod = 'ADB'
    stream = Stream(header() + header(2))
    monkeypatch.setattr(fb, '_connect', lambda root, channel: stream)
    slot.buffer[:3] = b'\x11\x22\x33'
    previous = device.screenshot_methods['FrameBus']()
    assert stream.writes == [b'\x04', b'\x05']
    slot.buffer[:3] = b'\0\0\0'
    assert not device.screenshot_framebus()[0, 0].any()
    assert previous.dtype == np.uint8 and previous.shape == (720, 1280, 3)
    assert list(previous[0, 0]) == [17, 34, 51]
    device.release_during_wait()
    device.release_resource()
    slot.close.assert_called_once_with()
    assert stream.closed
    device.screenshot_adb.assert_not_called()


@pytest.mark.parametrize('changes', [dict(magic=b'FB01'), dict(width=720), dict(height=1280),
                                     dict(stride=1), dict(mode=2), dict(flags=16), dict(flags=2)])
def test_bad_frame_no_ack(device, slot, monkeypatch, changes):
    stream = Stream(header(**changes))
    monkeypatch.setattr(fb, '_connect', lambda root, channel: stream)
    assert fb.screenshot(device) is device.screenshot_adb.return_value
    assert stream.closed and stream.writes == [b'\x04']
    assert not hasattr(device, '_framebus_capture')


@pytest.mark.parametrize('recover', [True, False])
def test_reconnect_once(device, slot, monkeypatch, recover):
    first, second = Stream(b''), Stream(header() if recover else b'')
    connect = Mock(side_effect=[first, second])
    monkeypatch.setattr(fb, '_connect', connect)
    result = fb.screenshot(device)
    assert first.closed and connect.call_count == 2
    if recover:
        assert result.shape == (720, 1280, 3)
        device.screenshot_adb.assert_not_called()
    else:
        assert second.closed and result is device.screenshot_adb.return_value
    fb.release(device)


HELLO = b'INP1\0' + struct.pack('!HH', 1280, 720)


@pytest.mark.parametrize('response', [b'BAD!', b'INP1\1', b'INP1\0' + struct.pack('!HH', 720, 1280)])
def test_input_fallback_before_down(device, monkeypatch, response):
    stream = Stream(response)
    monkeypatch.setattr(fb, '_connect', lambda root, channel: stream)
    device.click_framebus(1, 2)
    assert stream.closed and all(data[0] == 10 for data in stream.writes)
    device.click_adb.assert_called_once_with(1, 2)


@pytest.mark.parametrize('response', [b'', b'\x01', b'\0', b'\0\x01'])
def test_never_repeat_after_down(device, monkeypatch, response):
    stream = Stream(HELLO + response)
    monkeypatch.setattr(fb, '_connect', lambda root, channel: stream)
    with pytest.raises(RequestHumanTakeover):
        device.click_framebus(8, 9)
    assert stream.closed and [p[0] for p in stream.writes].count(1) == 1
    device.click_adb.assert_not_called()


def test_gestures(device, monkeypatch):
    device.config.Emulator_ScreenshotMethod = 'ADB'
    streams = [Stream(HELLO + bytes(32)) for _ in range(4)]
    monkeypatch.setattr(fb, '_connect', Mock(side_effect=streams))
    sleep = Mock()
    monkeypatch.setattr(fb.time, 'sleep', sleep)
    monkeypatch.setattr('module.device.control.random_rectangle_point', lambda area: (10, 12))
    button = SimpleNamespace(button=(8, 9, 12, 15))
    device.click(button)
    device.long_click(button, duration=4)
    assert sleep.call_args_list == [call(.04), call(3), call(1)]
    device.swipe((10, 12), (70, 72), duration=.1)
    device.drag((70, 72), (10, 12), swipe_duration=.1, hold_duration=.2)
    assert [[p[0] for p in s.writes] for s in streams] == [
        [10, 1, 3], [10, 1, 9, 3], [10, 1] + [2] * 6 + [3], [10, 1] + [2] * 6 + [3]]
    assert streams[2].writes[-1] == struct.pack('!BBHHH', 3, 0, 70, 72, 0)
    assert sleep.call_args == call(.2)
    assert all(s.closed for s in streams)
    device.click_adb.assert_not_called()
    device.swipe_adb.assert_not_called()


def test_coordinates_rejected_locally(device, monkeypatch):
    monkeypatch.setattr(fb, '_connect', Mock(side_effect=AssertionError))
    with pytest.raises(ValueError):
        fb.gesture(device, np.array([1, 2]), np.array([1280, 720]))
