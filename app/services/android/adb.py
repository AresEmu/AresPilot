'''Thin wrapper around the ``adb`` command line: devices, shell commands, screenshots.'''
from __future__ import annotations
import os
import re
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
import cv2
import numpy as np
from app.utils.logger import setup_logger
logger = setup_logger('Adb')

# Address Waydroid's container listens on for ADB (same on every install).
WAYDROID_ADB_ADDRESS = '192.168.240.112:5555'
_RGBA_8888 = 1


class AdbError(RuntimeError):
    '''adb is missing, the device went away, or a command failed.'''


@dataclass
class AdbDevice:
    serial: str
    state: str            # 'device' when usable; 'unauthorized', 'offline', ...
    model: str = ''

    @property
    def ready(self):
        return self.state == 'device'


def _no_window_kwargs():
    '''Keep adb from flashing a console window when spawned by the windowed exe.'''
    if sys.platform != 'win32':
        return {}
    return {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)}


def find_adb():
    '''Path of the adb binary: ``ARESPILOT_ADB``, then ``PATH``, then the usual SDK folders.'''
    forced = os.environ.get('ARESPILOT_ADB')
    if forced:
        return forced
    found = shutil.which('adb')
    if found:
        return found
    exe = 'adb.exe' if sys.platform == 'win32' else 'adb'
    roots = [os.environ.get('ANDROID_HOME'), os.environ.get('ANDROID_SDK_ROOT'), str(Path.home() / 'Android' / 'Sdk')]
    for root in roots:
        if root and (Path(root) / 'platform-tools' / exe).is_file():
            return str(Path(root) / 'platform-tools' / exe)
    return None


def adb_command(args, serial = None):
    adb = find_adb()
    if not adb:
        raise AdbError('adb not found. Install it with: sudo apt install adb  (or set ARESPILOT_ADB to its full path).')
    cmd = [adb]
    if serial:
        cmd += ['-s', serial]
    return cmd + list(args)


def run(args, serial = None, timeout = 15.0, check = True):
    '''Run an adb command and return its stdout as bytes.'''
    cmd = adb_command(args, serial)
    try:
        proc = subprocess.run(cmd, stdout = subprocess.PIPE, stderr = subprocess.PIPE, timeout = timeout, **_no_window_kwargs())
    except subprocess.TimeoutExpired:
        raise AdbError(f'adb {args[0]} timed out after {timeout:.0f}s') from None
    except OSError as e:
        raise AdbError(f'could not run adb: {e}') from None
    if check and proc.returncode != 0:
        err = proc.stderr.decode('utf-8', 'replace').strip() or proc.stdout.decode('utf-8', 'replace').strip()
        raise AdbError(f'adb {args[0]} failed: {err}')
    return proc.stdout


def shell(command, serial, timeout = 15.0):
    '''Run a shell command on the device and return its output as stripped text.'''
    return run(['shell', command], serial, timeout).decode('utf-8', 'replace').strip()


def _parse_devices(text):
    devices = []
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or line.startswith('*'):
            continue
        model = ''
        for extra in parts[2:]:
            if extra.startswith('model:'):
                model = extra[len('model:'):].replace('_', ' ')
        devices.append(AdbDevice(serial = parts[0], state = parts[1], model = model))
    return devices


_waydroid_tried = False


def devices() -> List[AdbDevice]:
    '''Devices adb knows about. With none listed and Waydroid installed, its container is
    connected once (it does not show up in ``adb devices`` on its own).'''
    global _waydroid_tried
    found = _parse_devices(run(['devices', '-l'], timeout = 20.0).decode('utf-8', 'replace'))
    if not found and not _waydroid_tried and shutil.which('waydroid'):
        _waydroid_tried = True
        try:
            run(['connect', WAYDROID_ADB_ADDRESS], timeout = 5.0, check = False)
            found = _parse_devices(run(['devices', '-l'], timeout = 20.0).decode('utf-8', 'replace'))
        except AdbError:
            pass
    return found


def _decode_raw(data) -> Optional[np.ndarray]:
    '''``screencap`` raw dump: width, height, pixel format (and a colour space word on
    Android 9+) as little-endian uint32, then the pixels.'''
    if len(data) < 16:
        return None
    (width, height, fmt) = struct.unpack_from('<III', data, 0)
    if fmt != _RGBA_8888 or width <= 0 or height <= 0 or width > 16384 or height > 16384:
        return None
    header = len(data) - width * height * 4
    if header not in (12, 16):
        return None
    rgba = np.frombuffer(data, dtype = np.uint8, count = width * height * 4, offset = header).reshape(height, width, 4)
    return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR)


def screencap(serial) -> np.ndarray:
    '''Current screen as a BGR image at the device's own resolution and rotation.'''
    frame = _decode_raw(run(['exec-out', 'screencap'], serial, timeout = 20.0))
    if frame is not None:
        return frame
    # Unusual pixel format or a device that pads the dump: let it encode a PNG instead.
    png = run(['exec-out', 'screencap', '-p'], serial, timeout = 20.0)
    frame = cv2.imdecode(np.frombuffer(png, dtype = np.uint8), cv2.IMREAD_COLOR) if png else None
    if frame is None:
        raise AdbError('screencap returned no image (is the screen on and unlocked?)')
    return frame


_SIZE_RE = re.compile(r'(\d+)x(\d+)')


def wm_size(serial):
    '''``(physical, override)`` sizes from ``wm size``; ``override`` is None when unset.
    Both are in the device's natural orientation (portrait on a phone).'''
    physical = None
    override = None
    for line in shell('wm size', serial).splitlines():
        m = _SIZE_RE.search(line)
        if not m:
            continue
        size = (int(m.group(1)), int(m.group(2)))
        if line.lower().startswith('override'):
            override = size
        else:
            physical = size
    return (physical, override)


def getprop(serial, name):
    try:
        return shell(f'getprop {name}', serial, timeout = 5.0)
    except AdbError:
        return ''
