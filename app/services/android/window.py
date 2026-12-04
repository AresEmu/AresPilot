'''Game capture on an Android device over ADB.

Same public surface as the Google Play Games ``WindowService`` so the bot, the config
and the Settings page do not care which one they talk to. The "window" here is a device:
``hwnd`` is only a non-zero marker meaning "a device is selected".
'''
from __future__ import annotations
import time
from dataclasses import dataclass
from app.services.android import adb
from app.services.android.adb import AdbError
from app.utils.logger import setup_logger
from app.utils.window_settings_store import WindowSelection, load_window_selection
logger = setup_logger('WindowService')

GAME_PACKAGE = 'com.supercell.clashofclans'
_DEVICE_CLASS = 'adb'


def _redact_title(title):
    '''Same contract as the Google Play Games backend: drop what follows " - " in a title.'''
    (head, sep, _account) = str(title).partition(' - ')
    return f'{head}{sep}***' if sep else head


# Handles the Settings page passes back to us, mapped to the device they stand for.
_handles = {}


def _handle_for(serial):
    for (handle, known) in _handles.items():
        if known == serial:
            return handle
    handle = len(_handles) + 1
    _handles[handle] = serial
    return handle


@dataclass
class WindowCandidate:
    '''A device listed by ``adb devices``.'''
    top_hwnd: int = 0
    title: str = ''
    top_class: str = ''
    child_hwnd: int = 0
    child_class: str = ''
    state: str = 'device'

    @property
    def is_game(self):
        '''True when the device is authorised and online, so it can be captured.'''
        return self.child_hwnd != 0

    def to_selection(self):
        return WindowSelection(title = self.title, top_class = self.top_class, child_class = self.child_class)

    def display_label(self):
        name = self.title or 'Android device'
        if self.is_game:
            return f'{name}  —  {self.child_class}'
        return f'{name}  —  {self.child_class} ({self.state})'


@dataclass
class DescendantInfo:
    '''One line of the Info dialog: a device property.'''
    hwnd: int
    cls: str
    title: str
    width: int = 0
    height: int = 0
    depth: int = 0
    is_surface: bool = False

    def display_label(self):
        return f'{self.cls}: {self.title}'


class WindowService:
    '''Finds the Android device and captures its screen with ``screencap``.'''
    # A lost device is searched again at most this often (a failed search logs a warning).
    _REFIND_INTERVAL_SECONDS = 2.0

    def __init__(self, window_name = 'Clash of Clans', child_class = ''):
        self.window_name = window_name
        self.hwnd = 0
        self.serial = ''
        self._size = None
        self._last_find_attempt = 0.0
        try:
            self.find_window()
        except Exception as e:
            logger.warning(f'Device search failed: {e}')

    def find_window(self):
        '''Select the device: the one pinned in Settings when connected, else the first
        device that is online.'''
        self.hwnd = 0
        self.serial = ''
        self._size = None
        try:
            ready = [d for d in adb.devices() if d.ready]
        except AdbError as e:
            logger.warning(f'Android device not found: {e}')
            return False
        selection = load_window_selection()
        pinned = selection.child_class.strip() if selection and selection.top_class == _DEVICE_CLASS else ''
        chosen = next((d for d in ready if d.serial == pinned), None)
        if chosen is None and pinned and ready:
            logger.warning(f'Pinned device {pinned} is not connected; using {ready[0].serial} instead.')
        if chosen is None and ready:
            chosen = ready[0]
        if chosen is None:
            logger.warning('No Android device found. Start Waydroid or the emulator, or plug the phone in with USB debugging on, then check "adb devices". Settings → Game device lists what adb sees.')
            return False
        self.serial = chosen.serial
        self.hwnd = _handle_for(chosen.serial)
        logger.info(f'Android device selected: {chosen.serial}' + (f' ({chosen.model})' if chosen.model else ''))
        return True

    def _ensure_hwnd(self):
        '''True when a device is selected; a lost one is searched again, not on every call.'''
        if self.hwnd:
            return True
        now = time.monotonic()
        if now - self._last_find_attempt < self._REFIND_INTERVAL_SECONDS:
            return False
        self._last_find_attempt = now
        return bool(self.find_window())

    def screenshot(self):
        '''Current screen as a BGR image, or None when the device cannot be captured.'''
        if not self._ensure_hwnd():
            return None
        try:
            frame = adb.screencap(self.serial)
        except AdbError as e:
            logger.error(f'Screenshot failed: {e}')
            # Searched again at the next capture, once the refind interval has passed.
            self.hwnd = 0
            self._last_find_attempt = time.monotonic()
            return None
        (h, w) = frame.shape[:2]
        self._size = (int(w), int(h))
        return frame

    def get_outer_pixel_size(self):
        '''Screen size in pixels, same basis as :meth:`screenshot` (rotation included).
        The size of the last capture is reused: every click asks for it.'''
        if not self._ensure_hwnd():
            return None
        if self._size is None:
            self.screenshot()
        return self._size

    def window_pixel_size(self, hwnd):
        '''Screen size of the device behind a Settings-page handle (takes one capture).'''
        serial = _handles.get(hwnd)
        if not serial:
            return None
        try:
            (h, w) = adb.screencap(serial).shape[:2]
            return (int(w), int(h))
        except AdbError as e:
            logger.warning(f'Could not capture {serial}: {e}')
            return None

    def enumerate_windows(self):
        '''Devices adb knows about, usable ones first, for the Settings picker.'''
        candidates = []
        for dev in adb.devices():
            handle = _handle_for(dev.serial)
            candidates.append(WindowCandidate(top_hwnd = handle, title = dev.model, top_class = _DEVICE_CLASS, child_hwnd = handle if dev.ready else 0, child_class = dev.serial, state = dev.state))
        candidates.sort(key = lambda c: (not c.is_game, c.child_class))
        return candidates

    def enumerate_descendants(self, root_hwnd):
        '''Device facts for the Info dialog: model, Android version, display, foreground app.'''
        serial = _handles.get(root_hwnd)
        if not serial:
            return []
        rows = [('Serial', serial)]
        rows.append(('Model', f"{adb.getprop(serial, 'ro.product.manufacturer')} {adb.getprop(serial, 'ro.product.model')}".strip()))
        rows.append(('Android', f"{adb.getprop(serial, 'ro.build.version.release')} (API {adb.getprop(serial, 'ro.build.version.sdk')})"))
        try:
            (physical, override) = adb.wm_size(serial)
            if physical:
                rows.append(('Physical size', f'{physical[0]}x{physical[1]}'))
            rows.append(('Override size', f'{override[0]}x{override[1]}' if override else 'none'))
            rows.append(('Density', adb.shell('wm density', serial).replace('\n', ', ')))
            installed = adb.shell(f'pm path {GAME_PACKAGE}', serial)
            rows.append(('Clash of Clans', 'installed' if installed.startswith('package:') else 'NOT installed'))
            focus = adb.shell('dumpsys window | grep -E "mCurrentFocus|mFocusedApp" | head -n 2', serial)
            rows.append(('In front', 'Clash of Clans' if GAME_PACKAGE in focus else 'another app (open Clash of Clans)'))
        except AdbError as e:
            rows.append(('Error', str(e)))
        return [DescendantInfo(hwnd = root_hwnd, cls = key, title = value) for (key, value) in rows]
