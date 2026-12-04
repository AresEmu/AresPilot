'''16:9 for a device whose screen has another shape.

The bot reads a 16:9 or 16:10 picture; most phones are taller than that. ``wm size`` makes
Android render into a 16:9 area (black bars on the rest) until it is reset. Unlike the
Windows display switch, the override has to stay on for as long as the bot plays, so it is
never undone automatically.
'''
from __future__ import annotations
from app.services.android import adb
from app.services.android.adb import AdbError
from app.utils.logger import setup_logger
logger = setup_logger('DisplayService')

_SUPPORTED = (16 / 9, 16 / 10)
_TOLERANCE = 0.03


def _supported(size):
    if not size or not min(size):
        return False
    ratio = max(size) / min(size)
    return any(abs(ratio - r) <= _TOLERANCE for r in _SUPPORTED)


def target_16_9(physical):
    '''Largest 16:9 area inside ``physical``, keeping its orientation. Even numbers only.'''
    (long_side, short_side) = (max(physical), min(physical))
    if long_side / short_side >= 16 / 9:
        long_side = int(round(short_side * 16 / 9))
    else:
        short_side = int(round(long_side * 9 / 16))
    (long_side, short_side) = (long_side - long_side % 2, short_side - short_side % 2)
    return (short_side, long_side) if physical[0] < physical[1] else (long_side, short_side)


class DisplayService:
    '''Switch the selected device between its own resolution and a 16:9 one.'''

    def _serial(self):
        from app.services.android.window import WindowService
        return WindowService().serial

    def current_size(self):
        try:
            serial = self._serial()
            if not serial:
                return None
            (physical, override) = adb.wm_size(serial)
            return override or physical
        except AdbError:
            return None

    def is_16_9(self):
        return _supported(self.current_size())

    def switch_to_16_9(self):
        '''Returns ``(ok, (w, h) | None, reason)`` like the Windows service.'''
        try:
            serial = self._serial()
            if not serial:
                return (False, None, 'no_device')
            (physical, override) = adb.wm_size(serial)
            if not physical:
                return (False, None, 'read_failed')
            if _supported(override or physical):
                return (True, override or physical, 'already_16_9')
            target = target_16_9(physical)
            adb.shell(f'wm size {target[0]}x{target[1]}', serial)
            logger.info(f'Device {serial} set to {target[0]}x{target[1]} (was {physical[0]}x{physical[1]})')
            return (True, target, 'ok')
        except AdbError as e:
            logger.warning(f'Could not change the device resolution: {e}')
            return (False, None, 'change_failed')

    def restore(self):
        try:
            serial = self._serial()
            if not serial:
                return (False, None, 'no_device')
            (physical, override) = adb.wm_size(serial)
            if not override:
                return (False, physical, 'nothing_to_restore')
            adb.shell('wm size reset', serial)
            logger.info(f'Device {serial} back to its own resolution')
            return (True, physical, 'ok')
        except AdbError as e:
            logger.warning(f'Could not restore the device resolution: {e}')
            return (False, None, 'change_failed')

    def has_pending_restore(self):
        return False

    def restore_if_pending(self):
        '''Nothing to do at startup: the 16:9 override is meant to outlive the app.'''
        return False
