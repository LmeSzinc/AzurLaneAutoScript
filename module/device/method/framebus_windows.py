"""Windows local byte pipes and read-only sections for FrameBus."""
import _winapi as win
import ctypes
import os
import re
import stat
import weakref
from ctypes import wintypes
from pathlib import Path

kernel = ctypes.WinDLL('kernel32', use_last_error=True)
kernel.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
kernel.GetDriveTypeW.restype = wintypes.UINT
open_mapping = kernel.OpenFileMappingW
open_mapping.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
open_mapping.restype = wintypes.HANDLE
map_view = kernel.MapViewOfFile
map_view.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
map_view.restype = ctypes.c_void_p
unmap = kernel.UnmapViewOfFile
unmap.argtypes = [ctypes.c_void_p]


def _token(data):
    if not re.fullmatch(rb'[0-9a-f]{32}', data):
        raise ValueError('Invalid FrameBus token')
    return data.decode('ascii')


def _marker(root):
    marker = Path(root) / 'framebus.win'
    if not re.fullmatch(r'[a-zA-Z]:', marker.drive) or not marker.is_absolute():
        raise ValueError('FrameBus requires a local drive')
    if kernel.GetDriveTypeW(marker.anchor) not in (2, 3, 6):
        raise PermissionError('FrameBus requires a local drive')
    for part in (*reversed(marker.parents), marker):
        info = part.lstat()
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise PermissionError('FrameBus marker path contains a reparse point')
    if not stat.S_ISREG(info.st_mode) or info.st_size > 34:
        raise ValueError('Invalid FrameBus marker')
    with marker.open('rb') as stream:
        return _token(stream.read(35).rstrip(b'\r\n'))


class Pipe:
    def __init__(self, root, channel):
        self.prefix = os.environ.get('FRAMEBUS_WIN_PREFIX', 'framebus')
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', self.prefix):
            raise ValueError('Invalid FrameBus IPC prefix')
        name = rf'\\.\pipe\{self.prefix}-{_marker(root)}-{channel}'
        # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION prevents impersonation.
        self.handle = win.CreateFile(name, win.GENERIC_READ | win.GENERIC_WRITE, 0, 0, win.OPEN_EXISTING,
                                     win.FILE_FLAG_OVERLAPPED | 0x110000, 0)
        self.close = weakref.finalize(self, win.CloseHandle, self.handle)

    def _transfer(self, action, data):
        operation, status = action(self.handle, data, overlapped=True)
        if status == win.ERROR_IO_PENDING:
            try:
                if win.WaitForSingleObject(operation.event, 3000) != win.WAIT_OBJECT_0:
                    raise TimeoutError('FrameBus pipe timed out')
            except BaseException:
                operation.cancel()
                operation.GetOverlappedResult(True)
                raise
        count, error = operation.GetOverlappedResult(False)
        if error:
            raise ctypes.WinError(error)
        return operation, count

    def recv(self, size):
        operation, count = self._transfer(win.ReadFile, size)
        return bytes(operation.getbuffer()[:count])

    def sendall(self, data):
        _, count = self._transfer(win.WriteFile, data)
        if count != len(data):
            raise ConnectionError('Incomplete FrameBus write')

    def slot(self, size):
        from module.device.method.framebus import _read
        if _read(self, 1) != b'\x01':
            raise ValueError('Invalid FrameBus mapping tag')
        name = 'Local\\' + self.prefix + '-' + _token(_read(self, 32))
        return Slot(name, size)


class Slot:
    def __init__(self, name, size):
        handle = open_mapping(4, False, name)  # FILE_MAP_READ
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            writable = open_mapping(2, False, name)  # FILE_MAP_WRITE
            if writable:
                win.CloseHandle(writable)
                raise PermissionError('Expected a read-only FrameBus section')
            if ctypes.get_last_error() != 5:
                raise ctypes.WinError(ctypes.get_last_error())
            address = map_view(handle, 4, 0, 0, size)
            if not address:
                raise ctypes.WinError(ctypes.get_last_error())
            self.close = weakref.finalize(self, unmap, address)
            self.buffer = (ctypes.c_ubyte * size).from_address(address)
        finally:
            win.CloseHandle(handle)
