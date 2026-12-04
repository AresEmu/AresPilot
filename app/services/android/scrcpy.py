'''Control-only client for the scrcpy server (https://github.com/Genymobile/scrcpy).

The server is started on the device through ADB with video and audio off; what is left is
its control socket, which injects touch and mouse-wheel events with shell privileges (no
root). With no video the server takes the coordinates as raw display pixels, the same
ones ``screencap`` returns.

The wire format belongs to one server version: ``SERVER_VERSION`` and the vendored jar
must change together.
'''
from __future__ import annotations
import atexit
import os
import random
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path
from app.services.android import adb
from app.services.android.adb import AdbError
from app.utils.common import get_resource_path
from app.utils.logger import setup_logger
logger = setup_logger('Scrcpy')

SERVER_VERSION = '3.3.4'
SERVER_FILE = f'app/services/android/vendor/scrcpy-server-v{SERVER_VERSION}'
_DEVICE_JAR = '/data/local/tmp/arespilot-scrcpy-server.jar'
_CONNECT_TIMEOUT_SECONDS = 15.0

_TYPE_INJECT_TOUCH_EVENT = 2
_TYPE_INJECT_SCROLL_EVENT = 3
ACTION_DOWN = 0
ACTION_UP = 1
ACTION_MOVE = 2
# scrcpy's "generic finger": injected as a touchscreen pointer, not as a mouse.
_POINTER_ID_FINGER = 0xFFFFFFFFFFFFFFFE


def pack_touch(action, x, y, screen_w, screen_h):
    pressure = 0 if action == ACTION_UP else 0xFFFF
    return struct.pack('>BBQiiHHHII', _TYPE_INJECT_TOUCH_EVENT, action, _POINTER_ID_FINGER, int(x), int(y), screen_w & 0xFFFF, screen_h & 0xFFFF, pressure, 0, 0)


def pack_scroll(x, y, screen_w, screen_h, vscroll):
    '''``vscroll`` in wheel clicks, positive = wheel away from the user. The server reads a
    signed 16-bit fixed-point value whose full range is 16 clicks.'''
    clicks = max(-16.0, min(16.0, float(vscroll)))
    fixed = max(-0x8000, min(0x7FFF, int(round(clicks / 16.0 * 0x8000))))
    return struct.pack('>BiiHHhhI', _TYPE_INJECT_SCROLL_EVENT, int(x), int(y), screen_w & 0xFFFF, screen_h & 0xFFFF, 0, fixed, 0)


def server_jar():
    forced = os.environ.get('ARESPILOT_SCRCPY_SERVER')
    path = Path(forced) if forced else get_resource_path(SERVER_FILE)
    if not path.is_file():
        raise AdbError(f'scrcpy server not found at {path}')
    return path


class ScrcpyControl:
    '''One running scrcpy server and its control socket for a device.'''

    def __init__(self, serial):
        self.serial = serial
        self._lock = threading.RLock()
        self._sock = None
        self._proc = None

    def is_connected(self):
        return self._sock is not None and self._proc is not None and self._proc.poll() is None

    def _start(self):
        self.close()
        adb.run(['push', str(server_jar()), _DEVICE_JAR], self.serial, timeout = 30.0)
        scid = random.randint(1, 0x7FFFFFFF)
        socket_name = f'scrcpy_{scid:08x}'
        port = int(adb.run(['forward', 'tcp:0', f'localabstract:{socket_name}'], self.serial).decode().strip())
        try:
            command = (f'CLASSPATH={_DEVICE_JAR} app_process / com.genymobile.scrcpy.Server {SERVER_VERSION} '
                       f'scid={scid:08x} log_level=info video=false audio=false control=true tunnel_forward=true '
                       'cleanup=false clipboard_autosync=false send_device_meta=false')
            self._proc = subprocess.Popen(adb.adb_command(['shell', command], self.serial), stdin = subprocess.DEVNULL, stdout = subprocess.PIPE, stderr = subprocess.STDOUT, **adb._no_window_kwargs())
            threading.Thread(target = self._log_server_output, args = (self._proc,), daemon = True).start()
            self._sock = self._connect(port)
        except Exception:
            self.close()
            raise
        finally:
            try:
                adb.run(['forward', '--remove', f'tcp:{port}'], self.serial, check = False)
            except AdbError:
                pass
        threading.Thread(target = self._drain, args = (self._sock,), daemon = True).start()
        logger.info('Input channel ready on %s (scrcpy server %s)', self.serial, SERVER_VERSION)

    def _connect(self, port):
        '''adb accepts the local connection before the server listens on the device, so a
        connection only counts once the server's first byte arrives.'''
        deadline = time.monotonic() + _CONNECT_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise AdbError('the scrcpy server stopped right after starting (see the log lines above)')
            sock = None
            try:
                sock = socket.create_connection(('127.0.0.1', port), timeout = 2.0)
                if sock.recv(1) == b'\x00':
                    sock.settimeout(None)
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    return sock
            except OSError:
                pass
            if sock is not None:
                sock.close()
            time.sleep(0.1)
        raise AdbError('could not reach the scrcpy server on the device')

    @staticmethod
    def _log_server_output(proc):
        try:
            for raw in proc.stdout:
                line = raw.decode('utf-8', 'replace').strip()
                if line:
                    logger.info('server: %s', line)
        except (OSError, ValueError):
            pass

    @staticmethod
    def _drain(sock):
        '''Discard what the server sends back, so its side never blocks on a full buffer.'''
        try:
            while sock.recv(4096):
                pass
        except OSError:
            pass

    def send(self, payload):
        '''Send one control message, (re)starting the server when it is not running.
        Returns False when the device cannot be reached.'''
        with self._lock:
            for attempt in (1, 2):
                try:
                    if not self.is_connected():
                        self._start()
                    self._sock.sendall(payload)
                    return True
                except (OSError, AdbError, ValueError) as e:
                    self.close()
                    if attempt == 2:
                        logger.error('Input not sent to %s: %s', self.serial, e)
            return False

    def close(self):
        with self._lock:
            (sock, proc) = (self._sock, self._proc)
            self._sock = None
            self._proc = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout = 3)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()


_controls = {}
_controls_lock = threading.Lock()


def get_control(serial):
    '''Shared control channel for a device: one server per device for the whole session.'''
    with _controls_lock:
        control = _controls.get(serial)
        if control is None:
            control = ScrcpyControl(serial)
            _controls[serial] = control
        return control


@atexit.register
def close_all():
    with _controls_lock:
        controls = list(_controls.values())
        _controls.clear()
    for control in controls:
        control.close()
