"""Optional local FB02 capture and INP1 single-pointer input, keyed by ADB serial."""
import array
import json
import math
import mmap
import os
import socket
import struct
import sys
import threading
import time
from contextlib import closing

import numpy as np

from module.exception import RequestHumanTakeover
from module.logger import logger

SIZE = (1280, 720)
CAPACITY = SIZE[0] * SIZE[1] * 4
HEADER = struct.Struct('!4s5I4Q')


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('Duplicate FrameBus serial')
    return dict(pairs)


def directory(serial):
    devices = json.loads(os.environ.get('FRAMEBUS_DEVICES') or '{}', object_pairs_hook=_unique)
    if not isinstance(devices, dict) or not serial or serial == 'auto' or serial not in devices:
        raise ValueError(f'Set FRAMEBUS_DEVICES for ADB serial {serial}')

    def normalize(path):
        if not isinstance(path, str) or '\0' in path or not os.path.isabs(path):
            raise ValueError('Expected an absolute FrameBus directory')
        return os.path.normcase(os.path.normpath(path))

    paths = [normalize(path) for path in devices.values()]
    if len(set(paths)) != len(paths):
        raise ValueError('FrameBus devices must use separate directories')
    return normalize(devices[serial])


def _connect(root, channel):
    if sys.platform == 'win32':
        from module.device.method.framebus_windows import Pipe
        return Pipe(root, channel)
    if sys.platform != 'linux':
        raise OSError('FrameBus requires Linux or Windows')
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(3)
        sock.connect(os.path.join(root, channel + '.sock'))
        _, uid, _ = struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid not in (0, os.geteuid()):
            raise PermissionError('Unexpected FrameBus peer UID')
        return sock
    except BaseException:
        sock.close()
        raise


def _read(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError('FrameBus disconnected')
        data.extend(chunk)
    return data


def _slot(sock, tag):
    if sys.platform == 'win32':
        return sock.slot(CAPACITY)
    import fcntl

    fds = array.array('i')
    try:
        data, control, flags, _ = sock.recvmsg(1, socket.CMSG_SPACE(fds.itemsize), socket.MSG_CMSG_CLOEXEC)
        for level, kind, payload in control:
            if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                fds.frombytes(payload)
        if data != bytes([tag]) or flags & socket.MSG_CTRUNC or len(fds) != 1:
            raise ValueError('Invalid FrameBus descriptor')
        fd = fds[0]
        # F_SEAL_SEAL | SHRINK | GROW | FUTURE_WRITE. Never map a resizable file.
        seals = fcntl.fcntl(fd, getattr(fcntl, 'F_GET_SEALS', 1034))
        if seals & 0x17 != 0x17 or os.fstat(fd).st_size != CAPACITY:
            raise ValueError('Invalid FrameBus slot size or seals')
        return mmap.mmap(fd, CAPACITY, access=mmap.ACCESS_READ)
    finally:
        for fd in fds:
            os.close(fd)


class Capture:
    def __init__(self, root):
        self.root = root
        self.sequence = 0
        self.sock = _connect(root, 'capture')
        try:
            self.slots = [_slot(self.sock, 1), None]
        except BaseException:
            self.sock.close()
            raise

    def _drop(self, index):
        slot = self.slots[index]
        if slot is not None:
            self.slots[index] = None
            slot.close()

    def close(self):
        self.sock.close()
        self._drop(0)
        self._drop(1)

    def read(self):
        self.sock.sendall(b'\x04')
        magic, w, h, mode, stride, flags, seq, *_ = HEADER.unpack(_read(self.sock, HEADER.size))
        index = (flags >> 1) & 1
        if (magic != b'FB02' or (w, h) != SIZE or mode != 3 or stride < w * 4
                or seq < self.sequence or flags > 15 or (index and flags & 8)
                or (sys.platform == 'win32' and flags)):
            raise ValueError('Invalid FB02 header or unexpected resolution')
        self.sequence = seq
        if flags & 8:
            self._drop(1)
        if flags & 4:
            self._drop(index)
            self.slots[index] = _slot(self.sock, 2)
        slot = self.slots[index]
        if slot is None:
            raise ValueError('Missing FrameBus slot')
        # Stride describes the source. The shared payload is packed RGB888.
        # Copy before ACK so cached screenshots outlive the producer's next frame.
        image = np.ndarray((h, w, 3), np.uint8, buffer=getattr(slot, 'buffer', slot)).copy()
        self.sock.sendall(b'\x05')
        return image


def _release(device):
    capture = device.__dict__.pop('_framebus_capture', None)
    if capture is not None:
        capture.close()


def release(device):
    lock = device.__dict__.get('_framebus_lock')
    if lock is not None:
        with lock:
            _release(device)


def screenshot(device):
    # The Windows slot is a native pointer. Do not unmap it during numpy.copy().
    lock = device.__dict__.setdefault('_framebus_lock', threading.Lock())
    try:
        with lock:
            root = directory(device.serial)
            for attempt in range(2):
                capture = getattr(device, '_framebus_capture', None)
                if capture is None or capture.root != root:
                    _release(device)
                    capture = device._framebus_capture = Capture(root)
                try:
                    return capture.read()
                except OSError:
                    # A provider can close the idle connection between two tasks.
                    _release(device)
                    if attempt:
                        raise
    except (OSError, ValueError) as exc:
        release(device)
        _warn(device, 'capture', exc)
        return device.screenshot_adb()


def _warn(device, channel, exc):
    key = '_framebus_' + channel + '_warning'
    if device.__dict__.get(key) != str(exc):
        logger.warning(f'FrameBus {channel} unavailable, using ADB: {exc}')
        device.__dict__[key] = str(exc)


def _event(sock, op, x=0, y=0):
    sock.sendall(struct.pack('!BBHHH', op, 0, x, y, 0))
    status = _read(sock, 1)[0]
    if status:
        raise OSError(f'INP1 rejected event {op} with status {status}')


def gesture(device, start, end=None, duration=0.04, hold=0.):
    """False permits ADB fallback only before sending the first DOWN."""
    for x, y in (start, start if end is None else end):
        if not (0 <= x < SIZE[0] and 0 <= y < SIZE[1]):
            raise ValueError(f'Invalid FrameBus coordinates {(x, y)}')
    sent = False
    try:
        with closing(_connect(directory(device.serial), 'input')) as sock:
            if _read(sock, 4) != b'INP1':
                raise ValueError('Invalid FrameBus input greeting')
            _event(sock, 10)
            if struct.unpack('!HH', _read(sock, 4)) != SIZE:
                raise ValueError('Unexpected FrameBus input resolution')

            sent = True
            _event(sock, 1, *start)
            if end is None:
                end, hold = start, duration
            else:
                began = time.monotonic()
                steps = max(1, math.ceil(duration * 60))
                for i in range(1, steps + 1):
                    t = i / steps
                    time.sleep(max(0., began + duration * t - time.monotonic()))
                    _event(sock, 2, *(round(a + (b - a) * t) for a, b in zip(start, end)))
            while hold > 3:
                time.sleep(3)
                _event(sock, 9)
                hold -= 3
            time.sleep(max(0., hold))
            _event(sock, 3, *end)
            return True
    except (OSError, ValueError) as exc:
        if sent:
            # Disconnect releases the pointer. An ACK may have been lost after delivery.
            logger.error(f'FrameBus gesture interrupted, refusing to replay: {exc}')
            raise RequestHumanTakeover from exc
        _warn(device, 'input', exc)
        return False
