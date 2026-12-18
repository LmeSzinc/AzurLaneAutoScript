import os
import re
import subprocess
import typing as t

import psutil

from module.base.decorator import del_cached_property, run_once
from module.base.timer import Timer
from module.device.connection import AdbDeviceWithStatus
from module.device.method.utils import get_serial_pair
from module.device.platform.emulator_macos import (
    BLUESTACKS_DATA_DIR,
    Emulator,
    EmulatorInstance,
    EmulatorManager,
)
from module.device.platform.platform_base import PlatformBase
from module.exception import EmulatorNotRunningError
from module.logger import logger


class EmulatorUnknown(Exception):
    pass


class PlatformMacOS(PlatformBase, EmulatorManager):
    @classmethod
    def execute(cls, command):
        """
        Args:
            command (list[str]):

        Returns:
            subprocess.Popen:
        """
        logger.info(f'Execute: {" ".join(command)}')
        # `start_new_session` to avoid emulator getting tree-killed when Alas gets killed
        return subprocess.Popen(command, start_new_session=True)

    @classmethod
    def _kill_processes(cls, procs: t.Sequence[psutil.Process], timeout: float = 5) -> int:
        """
        Kill given processes and wait for them to exit.

        Args:
            procs: Processes to kill
            timeout: Max seconds to wait for processes to terminate

        Returns:
            int: Number of processes killed
        """
        killed = []
        for proc in procs:
            try:
                cmdline = ' '.join(proc.cmdline())
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                cmdline = f'pid={proc.pid}'
            try:
                logger.info(f'Kill emulator: {cmdline}')
                proc.kill()
                killed.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if killed:
            _, alive = psutil.wait_procs(killed, timeout=timeout)
            if alive:
                logger.warning(f'Emulator process did not exit within {timeout}s: {[p.pid for p in alive]}')

        return len(killed)

    @classmethod
    def kill_process_by_regex(cls, regex: str, timeout: float = 5) -> int:
        """
        Kill processes with cmdline match the given regex and wait for exit.

        Args:
            regex:
            timeout: Max seconds to wait for processes to terminate

        Returns:
            int: Number of processes killed
        """
        matched = []
        for proc in psutil.process_iter():
            if proc.pid == os.getpid():
                continue
            try:
                cmdline = ' '.join(proc.cmdline())
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
            if re.search(regex, cmdline):
                matched.append(proc)
        return cls._kill_processes(matched, timeout=timeout)

    @staticmethod
    def _extract_bluestacks_instance_arg(cmdline: t.Sequence[str]) -> t.Optional[str]:
        """
        Extract `--instance <name>` or `--instance=<name>` from a process cmdline.
        """
        args = list(cmdline[1:])
        for idx, arg in enumerate(args):
            if arg == '--instance' and idx + 1 < len(args):
                return args[idx + 1]
            if arg.startswith('--instance='):
                return arg.split('=', 1)[1]
        return None

    @staticmethod
    def _detect_bluestacks_instance_from_open_files(proc: psutil.Process) -> t.Optional[str]:
        """
        Identify the running BlueStacks Air instance name from open lock/engine files.
        Works even when BlueStacks was launched from Finder without `--instance`.
        """
        engine_prefix = os.path.join(BLUESTACKS_DATA_DIR, 'Engine') + os.sep
        locks_prefix = os.path.join(BLUESTACKS_DATA_DIR, '.locks', 'bst_plr_')
        try:
            open_files = proc.open_files()
        except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
            return None

        for opened in open_files:
            path = opened.path
            if path.startswith(engine_prefix):
                rel = path[len(engine_prefix):]
                instance_name = rel.split(os.sep, 1)[0]
                if instance_name and instance_name != 'UserData':
                    return instance_name
            elif path.startswith(locks_prefix):
                rest = path[len(locks_prefix):]
                # e.g. bst_plr_Tiramisu64_nxt_mac2.lock
                m = re.match(r'^(\w+?)_(?:nxt_|takeover_|dontHandover_|status_)', rest)
                if m:
                    return m.group(1)
        return None

    def _iter_instance_processes(self, instance: EmulatorInstance) -> t.List[psutil.Process]:
        """
        Find running processes belonging to the specified emulator instance.
        """
        if instance != Emulator.BlueStacks5:
            return []

        matched = []
        for proc in psutil.process_iter():
            if proc.pid == os.getpid():
                continue
            try:
                cmdline = proc.cmdline()
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
            if not cmdline or cmdline[0] != instance.path:
                continue

            arg_instance = self._extract_bluestacks_instance_arg(cmdline)
            if arg_instance is not None:
                if arg_instance == instance.name:
                    matched.append(proc)
                continue

            # BlueStacks launched from Finder/Dock has no `--instance` argument.
            # Identify the actual running instance via its open lock/engine files.
            opened_instance = self._detect_bluestacks_instance_from_open_files(proc)
            if opened_instance is not None:
                if opened_instance == instance.name:
                    matched.append(proc)
            elif len(self.all_emulator_instances) == 1:
                # Fallback if the process just started and hasn't opened its lock file yet.
                matched.append(proc)

        return matched

    def _is_instance_running(self, instance: EmulatorInstance) -> bool:
        return bool(self._iter_instance_processes(instance))

    def adb_connect(self, wait_device=True):
        """
        Raise EmulatorNotRunningError when BlueStacks Air is not running.

        ADB on macOS reports `Connection refused`, which is not handled by
        the Windows error code in Connection.adb_connect.
        """
        # Connection.adb_connect() skips `emulator-*` when wait_device=False.
        # Map offline `emulator-*` serials to the paired TCP serial for BlueStacks Air.
        port_serial, emu_serial = get_serial_pair(self.serial)
        if (
            port_serial
            and self.serial == emu_serial
            and self.emulator_instance == Emulator.BlueStacks5
            and not self.list_device().select(serial=self.serial, status='device')
        ):
            logger.info(f'Redirect BlueStacks serial {self.serial} -> {port_serial}')
            self.serial = port_serial
            del_cached_property(self, 'adb')

        result = super().adb_connect(wait_device=wait_device)
        if result is False and self.emulator_instance == Emulator.BlueStacks5:
            # Connection.adb_connect() only recognizes the Windows error code.
            # Probe once more to distinguish Connection refused from other errors.
            msg = self.adb_client.connect(self.serial)
            logger.info(msg)
            if 'connected' in msg:
                return True
            if 'connection refused' in msg.lower() or '(10061)' in msg:
                if self._is_instance_running(self.emulator_instance):
                    logger.info(
                        f'Emulator instance "{self.emulator_instance.name}" is already running, '
                        f'waiting for ADB to become ready'
                    )
                    if self.emulator_start_watch(timeout=30):
                        return True
                    logger.warning(
                        f'Emulator instance "{self.emulator_instance.name}" is running but ADB is still unavailable, '
                        f'please check whether ADB debugging is enabled in BlueStacks settings'
                    )
                logger.warning('No such device exists, please restart the emulator or set a correct serial')
                raise EmulatorNotRunningError
        return result

    def _emulator_start(self, instance: EmulatorInstance):
        """
        Start a emulator without error handling
        """
        if instance == Emulator.BlueStacks5:
            # BlueStacks.app/Contents/MacOS/BlueStacks
            self.execute([instance.path, '--instance', instance.name])
        else:
            raise EmulatorUnknown(f'Cannot start an unknown emulator instance: {instance}')

    def _emulator_stop(self, instance: EmulatorInstance):
        """
        Stop a emulator without error handling
        """
        if instance == Emulator.BlueStacks5:
            # BlueStacks.app/Contents/MacOS/BlueStacks --instance Tiramisu64
            procs = self._iter_instance_processes(instance)
            self._kill_processes(procs)
        else:
            raise EmulatorUnknown(f'Cannot stop an unknown emulator instance: {instance}')

    def _emulator_function_wrapper(self, func: callable):
        """
        Args:
            func (callable): _emulator_start or _emulator_stop

        Returns:
            bool: If success
        """
        try:
            func(self.emulator_instance)
            return True
        except EmulatorUnknown as e:
            logger.error(e)
        except Exception as e:
            logger.exception(e)

        logger.error(f'Emulator function {func.__name__}() failed')
        return False

    def emulator_start_watch(self, timeout: float = 180):
        """
        Args:
            timeout: Max seconds to wait for emulator startup

        Returns:
            bool: True if startup completed
                False if timeout
        """
        logger.hr('Emulator start', level=2)
        serial = self.emulator_instance.serial
        if self.serial != serial:
            self.serial = serial
            del_cached_property(self, 'adb')

        @run_once
        def show_online(m):
            logger.info(f'Emulator online: {m}')

        @run_once
        def show_ping(m):
            logger.info(f'Command ping: {m}')

        @run_once
        def show_boot(m):
            logger.info(f'Android boot completed: {m}')

        @run_once
        def show_pm(m):
            logger.info(f'Package manager ready: {m}')

        interval = Timer(0.5).start()
        watch_timeout = Timer(timeout).start()
        while 1:
            interval.wait()
            interval.reset()
            if watch_timeout.reached():
                logger.warning(f'Emulator start timeout')
                return False

            # Check device connection
            devices = self.list_device().select(serial=serial)
            if devices:
                device: AdbDeviceWithStatus = devices.first_or_none()
                if device.status == 'device':
                    # Emulator online
                    pass
                elif device.status == 'offline':
                    self.adb_client.disconnect(serial)
                    self.adb_client.connect(serial)
                    continue
                else:
                    continue
            else:
                # Try to connect
                self.adb_client.connect(serial)
                continue
            show_online(devices.first_or_none())

            # Check command availability
            try:
                pong = self.adb_shell(['echo', 'pong'])
            except Exception as e:
                logger.info(e)
                continue
            if 'pong' not in pong:
                continue
            show_ping(pong)

            # Check Android boot completed
            try:
                boot = self.adb_shell(['getprop', 'sys.boot_completed']).strip()
            except Exception as e:
                logger.info(e)
                continue
            if boot != '1':
                continue
            show_boot(boot)

            # Check Package Manager availability
            try:
                pm = self.adb_shell(['pm', 'path', 'android']).strip()
            except Exception as e:
                logger.info(e)
                continue
            if 'package:' not in pm:
                continue
            show_pm(pm)

            # All check passed
            break

        logger.info('Emulator start completed')
        return True

    def emulator_start(self):
        logger.hr('Emulator start', level=1)
        for _ in range(3):
            # Stop
            if not self._emulator_function_wrapper(self._emulator_stop):
                return False
            # Start
            if self._emulator_function_wrapper(self._emulator_start):
                if self.emulator_start_watch():
                    # Success
                    return True
                else:
                    # Start command was sent but emulator didn't come online, stop and start again
                    continue
            else:
                # Failed to start, stop and start again
                if self._emulator_function_wrapper(self._emulator_stop):
                    continue
                else:
                    return False

        logger.error('Failed to start emulator 3 times, stopped')
        return False

    def emulator_stop(self):
        logger.hr('Emulator stop', level=1)
        for _ in range(3):
            # Stop
            if self._emulator_function_wrapper(self._emulator_stop):
                # Success
                return True
            else:
                # Failed to stop, start and stop again
                if self._emulator_function_wrapper(self._emulator_start):
                    continue
                else:
                    return False

        logger.error('Failed to stop emulator 3 times, stopped')
        return False


if __name__ == '__main__':
    self = PlatformMacOS('alas')
    d = self.emulator_instance
    print(d)
