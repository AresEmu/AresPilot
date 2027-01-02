import ctypes
import time
import random
import math
from typing import Tuple
from app.services.window import WindowService, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, MK_LBUTTON, WM_MOUSEWHEEL, WHEEL_DELTA
from app.utils.logger import setup_logger
logger = setup_logger('InputService')
# How long a tap keeps the button down. Troop placement taps skip it: they
# come every 70-100 ms, so it would make every deployment 1.6-3.2 s longer (measured).
_TAP_HOLD = (0.04, 0.13)
# Before a click on something just seen on the screen (button, popup, card).
_REACTION = (0.15, 0.5)

class InputService:
    '''Handles mouse and keyboard injection.'''
    
    def __init__(self, window_service, stop_event = None):
        self.window_service = window_service
        self.stop_event = stop_event
        self.user32 = ctypes.windll.user32

    
    def _clamp_to_capture(self, x, y):
        '''
Clamp client-style coordinates into the current captured window rectangle
(:meth:`WindowService.get_outer_pixel_size`, same outer size as screenshots).
'''
        sz = self.window_service.get_outer_pixel_size()
        if not sz:
            return (int(x), int(y))
        (w, h) = sz
        if w <= 1 or h <= 1:
            return (int(x), int(y))
        cx = max(0, min(w - 1, int(x)))
        cy = max(0, min(h - 1, int(y)))
        return (cx, cy)

    
    def _make_lparam(self, x, y):
        (xc, yc) = self._clamp_to_capture(x, y)
        return yc << 16 | xc & 65535

    
    def _client_to_screen(self, x, y):
        '''Map capture/client coords to screen coords for ``WM_MOUSEWHEEL``.'''
        hwnd = self.window_service.hwnd
        if not hwnd:
            return self._clamp_to_capture(x, y)
        (xc, yc) = self._clamp_to_capture(x, y)
        
        class POINT(ctypes.Structure):
            _fields_ = [
                ('x', ctypes.c_long),
                ('y', ctypes.c_long)]

        pt = POINT(xc, yc)
        if not self.user32.ClientToScreen(hwnd, ctypes.byref(pt)):
            return (xc, yc)
        return (int(pt.x), int(pt.y))

    
    def _make_wheel_lparam(self, screen_x, screen_y):
        '''``WM_MOUSEWHEEL`` lParam uses signed screen coordinates.'''
        sx = int(screen_x) & 65535
        sy = int(screen_y) & 65535
        return sy << 16 | sx

    
    def react(self):
        '''The moment between seeing something and tapping it.'''
        time.sleep(random.uniform(*_REACTION))

    
    def click(self, x, y, pause = 1, rand = True, react = True):
        '''Performs a click with optional randomization and delay. ``rand = False`` is for
        battle taps (cards, drops, abilities): exact point, no reaction time, no hold, so the
        deployment keeps its own pace. ``react = False``: a tap on empty ground, not on
        something seen on the screen.'''
        if rand:
            x += random.randint(-15, 15)
            y += random.randint(-15, 15)
            if react:
                self.react()
        self._inject_click(x, y, hold = rand)
        sleep_time = random.uniform(pause - pause * 0.2, pause + pause * 0.2)
        time.sleep(max(0.1, sleep_time))

    
    def _inject_click(self, x, y, hold = True):
        hwnd = self.window_service.hwnd
        if not hwnd:
            return None
        lparam = self._make_lparam(int(x), int(y))
        self.user32.SendMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam)
        if hold:
            time.sleep(random.uniform(*_TAP_HOLD))
        self.user32.SendMessageW(hwnd, WM_LBUTTONUP, 0, lparam)

    
    def click_at(self, x, y, rand = False, hold = False):
        '''Single mouse down/up at (x, y) with no delay (for chained clicks with custom timing).
        ``hold``: keep the button down for _TAP_HOLD; off for troop placement.'''
        if rand:
            x += random.randint(-15, 15)
            y += random.randint(-15, 15)
        self._inject_click(int(x), int(y), hold = hold)

    
    def mouse_down(self, x, y):
        hwnd = self.window_service.hwnd
        if not hwnd:
            return None
        self.user32.SendMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, self._make_lparam(x, y))

    
    def mouse_up(self, x, y):
        hwnd = self.window_service.hwnd
        if not hwnd:
            return None
        self.user32.SendMessageW(hwnd, WM_LBUTTONUP, 0, self._make_lparam(x, y))

    
    def move(self, x, y, wparam = 0):
        '''WM_MOUSEMOVE. Use ``wparam=MK_LBUTTON`` only while simulating a held drag (see ``human_move``).'''
        hwnd = self.window_service.hwnd
        if not hwnd:
            return None
        self.user32.SendMessageW(hwnd, WM_MOUSEMOVE, wparam, self._make_lparam(x, y))

    
    def human_move(self, x1, y1, x2, y2, duration = 0.5):
        '''Simulates human-like mouse movement using a Bezier curve and easing.'''
        hwnd = self.window_service.hwnd
        if not hwnd:
            return None
        mx = (x1 + x2) / 2
        my = (y1 + y2) / 2
        dist = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        offset = dist * random.uniform(0.02, 0.15)
        cx = mx + random.uniform(-offset, offset)
        cy = my + random.uniform(-offset, offset)
        start_time = time.perf_counter()
        while True:  # [recovered: decompiler collapsed this while-loop into an `if`, so the drag sent only ~2 move events -> troops never spread]
            if self.stop_event and self.stop_event.is_set():
                break
            current_time = time.perf_counter()
            elapsed = current_time - start_time
            if elapsed >= duration:
                break
            t = elapsed / duration
            ease = -(math.cos(math.pi * t) - 1) / 2
            u = 1 - ease
            x = u ** 2 * x1 + 2 * u * ease * cx + ease ** 2 * x2
            y = u ** 2 * y1 + 2 * u * ease * cy + ease ** 2 * y2
            self.move(int(x), int(y), MK_LBUTTON)
            if self.stop_event:
                self.stop_event.wait(0.005)
            else:
                time.sleep(0.005)
        self.move(x2, y2, MK_LBUTTON)

    def drag_path(self, points, duration = 1.0, *, speed_jitter = 0.3, speeds = None):
        '''Held-button move along a polyline in about ``duration`` seconds. Each span
        gets its own speed (±``speed_jitter``), times ``speeds[i]`` when given (the
        caller's per-span factor, e.g. faster near the corners).'''
        hwnd = self.window_service.hwnd
        if not hwnd or len(points) < 2:
            return None
        spans = []
        for (i, ((x1, y1), (x2, y2))) in enumerate(zip(points, points[1:])):
            length = math.hypot(x2 - x1, y2 - y1)
            speed = random.uniform(1 - speed_jitter, 1 + speed_jitter)
            if speeds is not None and i < len(speeds):
                speed *= speeds[i]
            spans.append((x1, y1, x2, y2, length / speed))
        total = sum(s[4] for s in spans) or 1.0
        scale = duration / total
        start_time = time.perf_counter()
        span_start = 0.0
        for (x1, y1, x2, y2, cost) in spans:
            span_time = cost * scale
            while True:
                if self.stop_event and self.stop_event.is_set():
                    return None
                elapsed = time.perf_counter() - start_time - span_start
                if elapsed >= span_time:
                    break
                t = elapsed / span_time if span_time > 0 else 1.0
                self.move(int(x1 + (x2 - x1) * t), int(y1 + (y2 - y1) * t), MK_LBUTTON)
                if self.stop_event:
                    self.stop_event.wait(0.005)
                else:
                    time.sleep(0.005)
            span_start += span_time
            self.move(int(x2), int(y2), MK_LBUTTON)


    def scroll(self, x, y, amount, *, upward = False, pause = (0.05, 0.2)):
        '''``amount`` wheel clicks at (x, y), ``pause`` = (min, max) seconds between them.'''
        hwnd = self.window_service.hwnd
        if not hwnd:
            return None
        delta = int(WHEEL_DELTA if upward else -WHEEL_DELTA)
        wparam = delta << 16
        (sx, sy) = self._client_to_screen(x, y)
        lparam = self._make_wheel_lparam(sx, sy)
        for _ in range(amount):
            self.user32.SendMessageW(hwnd, WM_MOUSEWHEEL, wparam, lparam)
            time.sleep(random.uniform(*pause))


