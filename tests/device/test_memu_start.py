from subprocess import TimeoutExpired
from unittest.mock import Mock

from module.device.platform.emulator_windows import EmulatorInstance
from module.device.platform.platform_windows import PlatformWindows


def memu_platform():
    platform = object.__new__(PlatformWindows)
    instance = EmulatorInstance('127.0.0.1:21533', 'MEmu_3', 'C:/Program Files/Microvirt/MEmu/MEmu.exe')
    platform.emulator_instance = instance
    return platform


def test_memu_cold_start_and_retry_are_serialized():
    platform = memu_platform()
    actions = []

    def execute(command):
        actions.append('stop' if 'stop -n MEmu_3' in command else 'start')
        return Mock(wait=lambda timeout: actions.append('wait') or 0)

    platform.execute = execute
    platform.emulator_start_watch = Mock(side_effect=[False, True])
    assert platform.emulator_start()
    assert actions == ['start', 'stop', 'wait', 'start']


def test_memu_does_not_relaunch_during_pending_stop():
    platform = memu_platform()
    platform.execute = Mock()
    platform.execute.return_value.wait.side_effect = [TimeoutExpired('memuc', 30), 0]
    platform.emulator_start_watch = Mock(return_value=False)
    assert not platform.emulator_start()
    assert platform.emulator_start_watch.call_count == 1
    assert platform.execute.call_count == 2
    platform.execute.return_value.kill.assert_called_once_with()
