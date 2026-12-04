'''Touch and mouse-wheel injection on an Android device.

The gestures themselves (randomised clicks, curved drags, timed paths) are the ones of the
Google Play Games backend and are inherited unchanged; only the primitives below differ.
The left button becomes a finger on the touchscreen, the wheel stays a mouse wheel.
'''
from __future__ import annotations
import random
import time
from app.services.android import scrcpy
from app.services.win32.input import InputService as _GestureBase
from app.services.win32.window import MK_LBUTTON
from app.utils.logger import setup_logger
logger = setup_logger('InputService')

# A finger that goes down and up in the same instant is dropped by some games.
_TAP_HOLD_SECONDS = 0.03


class InputService(_GestureBase):
    '''Handles touch and wheel injection through the scrcpy control channel.'''

    def __init__(self, window_service, stop_event = None):
        self.window_service = window_service
        self.stop_event = stop_event
        self._held = False

    def _send(self, payload):
        serial = getattr(self.window_service, 'serial', '')
        if not serial:
            return False
        return scrcpy.get_control(serial).send(payload)

    def _size(self):
        return self.window_service.get_outer_pixel_size() or (0, 0)

    def _touch(self, action, x, y):
        (xc, yc) = self._clamp_to_capture(x, y)
        (w, h) = self._size()
        return self._send(scrcpy.pack_touch(action, xc, yc, w, h))

    def _inject_click(self, x, y):
        if not self.window_service.hwnd:
            return None
        if self._held:
            # A click while a drag is held would be a second "down" for the same finger.
            self.mouse_up(x, y)
        self._touch(scrcpy.ACTION_DOWN, x, y)
        time.sleep(_TAP_HOLD_SECONDS)
        self._touch(scrcpy.ACTION_UP, x, y)

    def mouse_down(self, x, y):
        if not self.window_service.hwnd:
            return None
        if self._held:
            self._touch(scrcpy.ACTION_UP, x, y)
        self._held = bool(self._touch(scrcpy.ACTION_DOWN, x, y))

    def mouse_up(self, x, y):
        '''Lift the finger. The bot also calls this "just in case"; with no finger down
        there is nothing to lift.'''
        if not self._held:
            return None
        self._held = False
        self._touch(scrcpy.ACTION_UP, x, y)

    def move(self, x, y, wparam = 0):
        '''A move with the button held drags the finger; a plain hover has no touch
        equivalent and is skipped.'''
        if not (wparam & MK_LBUTTON) or not self._held:
            return None
        self._touch(scrcpy.ACTION_MOVE, x, y)

    def scroll(self, x, y, amount, *, upward = False, pause = (0.05, 0.2)):
        '''``amount`` wheel clicks at (x, y), ``pause`` = (min, max) seconds between them.'''
        if not self.window_service.hwnd:
            return None
        (xc, yc) = self._clamp_to_capture(x, y)
        (w, h) = self._size()
        payload = scrcpy.pack_scroll(xc, yc, w, h, 1 if upward else -1)
        for _ in range(amount):
            if not self._send(payload):
                return None
            time.sleep(random.uniform(*pause))
