from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from adbutils.errors import AdbError

from module.device import connection
from module.device.connection import Connection
from module.exception import RequestHumanTakeover


@pytest.fixture
def device(monkeypatch):
    monkeypatch.setenv('ANDROID_ADB_SERVER_PORT', '5051')
    monkeypatch.setattr(connection, 'retry_sleep', lambda attempt: 0)
    device = object.__new__(Connection)
    device.config = SimpleNamespace(DEVICE_OVER_HTTP=False, Emulator_AdbRestart=True)
    device.adb_client = Mock()
    device.adb_binary = 'adb.exe'
    return device


@pytest.mark.parametrize('error', [ConnectionResetError(10054, 'reset'), connection.socket.timeout()])
def test_retry_device_query_without_reentering_reconnect(device, error):
    response = MagicMock()
    response.__enter__.return_value.read_string_block.return_value = '127.0.0.1:16384\tdevice\n'
    device.adb_client._connect.side_effect = [error, response]
    device.adb_reconnect = Mock()
    devices = device.list_device()
    assert device.adb_client._connect.call_count == 2
    device.adb_client._connect.assert_called_with(timeout=5)
    assert devices.first_or_none().serial == '127.0.0.1:16384'
    device.adb_reconnect.assert_not_called()


@pytest.mark.parametrize('error', [ConnectionResetError(10054, 'reset'), AdbError('connection closed')])
def test_failed_device_query_is_not_an_empty_list(device, error):
    device.adb_client._connect.side_effect = error
    with pytest.raises(RequestHumanTakeover):
        device.list_device()
    assert device.adb_client._connect.call_count == connection.RETRY_TRIES


@pytest.mark.parametrize('restart, listening, expected', [
    (True, False, ['release_resource', 'adb_connect', 'detect_device']),
    (True, True, ['list_device', 'adb_restart', 'adb_connect', 'detect_device']),
    (False, False, ['adb_disconnect', 'adb_connect', 'detect_device']),
])
def test_reconnect_does_not_kill_a_fresh_server(device, monkeypatch, restart, listening, expected):
    device.config.Emulator_AdbRestart = restart
    probe = Mock(return_value=listening)
    monkeypatch.setattr(connection, 'is_port_using', probe)
    actions = Mock()
    for name in ('release_resource', 'adb_connect', 'detect_device', 'list_device', 'adb_restart', 'adb_disconnect'):
        setattr(device, name, getattr(actions, name))
    actions.list_device.return_value = []
    device.adb_reconnect()
    assert [call[0] for call in actions.mock_calls] == expected
    if restart:
        probe.assert_called_once_with(5051)
    else:
        probe.assert_not_called()
