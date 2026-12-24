from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.daemon.benchmark import Benchmark, BenchmarkTool
from module.device.device import Device


@pytest.mark.parametrize('sdk, air, supported', [
    (22, False, False), (23, False, True), (32, False, True),
    (33, False, True), (33, True, False), (34, False, False),
])
def test_automatic_screenshot_candidates(monkeypatch, sdk, air, supported):
    config = SimpleNamespace(is_actual_task=False, multi_set=nullcontext,
                             Benchmark_DeviceType='emulator', Benchmark_TestScene='screenshot',
                             Emulator_ControlMethod='MaaTouch')
    device = SimpleNamespace(config=config, sdk_ver=sdk, is_bluestacks_air=air, is_chinac_phone_cloud=False,
                             nemu_ipc_available=lambda: False, ldopengl_available=lambda: False,
                             resolution_check_uiautomator2=lambda: None, disable_stuck_detection=Mock())
    candidates = []

    def measure(self, screenshot, click):
        candidates.extend(screenshot)
        return screenshot[-1], None

    monkeypatch.setattr(Benchmark, 'benchmark', measure)
    Device.run_simple_screenshot_benchmark(device)
    device.disable_stuck_detection.assert_not_called()
    assert ('DroidCast' in candidates) == supported
    assert ('DroidCast_raw' in candidates) == supported
    assert tuple(candidates) == BenchmarkTool(config, device).get_test_methods()[0]
    Device.method_check(device)
    assert config.Emulator_ScreenshotMethod == candidates[-1]


def test_android_13_air_still_allows_manual_droidcast():
    config = SimpleNamespace(Emulator_ControlMethod='MaaTouch', Emulator_ScreenshotMethod='DroidCast_raw')
    Device.method_check(SimpleNamespace(config=config, sdk_ver=33, is_bluestacks_air=True))
    assert config.Emulator_ScreenshotMethod == 'DroidCast_raw'
