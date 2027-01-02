import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import numpy as np
import cv2
import time
from typing import List, Optional, Tuple
from app.utils.logger import setup_logger
from app.utils.window_settings_store import WindowSelection, load_window_selection
logger = setup_logger('WindowService')
WM_LBUTTONDOWN = 513
WM_LBUTTONUP = 514
WM_MOUSEMOVE = 512
MK_LBUTTON = 1
WM_MOUSEWHEEL = 522
WHEEL_DELTA = 120
_CHILD_CLASS_PREFIX = 'CROSVM'


def _redact_title(title):
    '''Window title for the log without the account name Google Play Games appends
    ("Clash of Clans - <account>" -> "Clash of Clans - ***"), so shared logs stay anonymous.'''
    (head, sep, _account) = str(title).partition(' - ')
    return f'{head}{sep}***' if sep else head

@dataclass
class WindowCandidate:
    '''A visible top-level window plus its resolved Google Play Games game surface (if any).'''
    # [recovered from bytecode: decompiler collapsed these fields into the docstring]
    top_hwnd: int = 0
    title: str = ''
    top_class: str = ''
    child_hwnd: int = 0
    child_class: str = ''

    @property
    def is_game(self):
        '''True when this window exposes a CROSVM game surface we can capture.'''
        return self.child_hwnd != 0

    
    def to_selection(self):
        return WindowSelection(title = self.title, top_class = self.top_class, child_class = self.child_class)

    
    def display_label(self):
        title = self.title or '(no title)'
        if self.is_game:
            return f'''{title}  —  surface: {self.child_class}'''
        return f'''{title}  —  no game surface ({self.top_class})'''



@dataclass
class DescendantInfo:
    '''A single descendant window under a top-level window (for the Info diagnostics view).'''
    # [recovered from bytecode: decompiler collapsed these fields into the docstring]
    hwnd: int
    cls: str
    title: str
    width: int
    height: int
    depth: int
    is_surface: bool

    def display_label(self):
        indent = '    ' * self.depth
        marker = '[surface] ' if self.is_surface else ''
        size = f'''{self.width}x{self.height}''' if self.width and self.height else '—'
        title = f'''  "{self.title}"''' if self.title else ''
        return f'''{indent}{marker}{self.cls}  ({size})  hwnd={self.hwnd}{title}'''



class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ('biSize', wintypes.DWORD),
        ('biWidth', ctypes.c_long),
        ('biHeight', ctypes.c_long),
        ('biPlanes', wintypes.WORD),
        ('biBitCount', wintypes.WORD),
        ('biCompression', wintypes.DWORD),
        ('biSizeImage', wintypes.DWORD),
        ('biXPelsPerMeter', ctypes.c_long),
        ('biYPelsPerMeter', ctypes.c_long),
        ('biClrUsed', wintypes.DWORD),
        ('biClrImportant', wintypes.DWORD)]


class WindowService:
    '''Handles window finding and screenshot capture using Windows API.'''
    _TOP_LEVEL_CLASS_PREFIX = 'HwndWrapper'
    
    def __init__(self, window_name = 'Clash of Clans', child_class = 'CROSVM_1'):
        self.window_name = window_name
        self.child_class = child_class
        self.hwnd = 0
        self.user32 = ctypes.windll.user32
        self.gdi32 = ctypes.windll.gdi32
        self._last_find_attempt = 0.0
        
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            self.find_window()
            return None
        except Exception:
            self.user32.SetProcessDPIAware()


    
    def find_window(self):
        '''
Resolve the game-surface HWND.

Honors a user-pinned selection (Settings → Game window) first; otherwise falls back to
auto-detection (Google Play Games window with a ``CROSVM*`` child surface).
'''
        selection = load_window_selection()
        self.hwnd = self._resolve_hwnd(selection)
        if self.hwnd:
            how = 'pinned selection' if selection.is_set() else 'auto-detect'
            logger.info(f'''Window found via {how} (HWND: {self.hwnd})''')
            return True
        if selection.is_set():
            logger.warning(f'''Pinned game window not found (title={_redact_title(selection.title)!r}, child={selection.child_class!r}); falling back to auto-detect.''')
            self.hwnd = self._auto_detect_child()
            if self.hwnd:
                logger.info(f'''Window found via auto-detect fallback (HWND: {self.hwnd})''')
                return True
        logger.warning(f'''Window not found: {self.window_name} (expect a titled window with a {_CHILD_CLASS_PREFIX!r}* surface, either as the top-level window itself or a descendant — Google Play Games). Open Settings → Game window to pick it manually.''')
        return False

    
    def _get_class(self, hwnd):
        buf = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    
    def _get_title(self, hwnd):
        length = self.user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ''
        buff = ctypes.create_unicode_buffer(length + 1)
        self.user32.GetWindowTextW(hwnd, buff, length + 1)
        return buff.value

    
    def _find_descendant(self, root_hwnd, predicate):
        '''Depth-first search for the first descendant whose class satisfies ``predicate``.'''
        EnumChildWindows = self.user32.EnumChildWindows
        EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        found = {
            'hwnd': 0,
            'class': '' }
        
        def enum_child_cb(child_hwnd, lParam):
            cls = self._get_class(child_hwnd)
            if predicate(cls):
                found['hwnd'] = child_hwnd
                found['class'] = cls
                return False
            EnumChildWindows(child_hwnd, EnumWindowsProc(enum_child_cb), 0)
            return True

        EnumChildWindows(root_hwnd, EnumWindowsProc(enum_child_cb), 0)
        return (found['hwnd'], found['class'])

    
    def _find_crosvm_descendant(self, root_hwnd, preferred_class = ''):
        '''Resolve a game-surface child: exact ``preferred_class`` first, then any ``CROSVM*``.'''
        if preferred_class:
            (hwnd, cls) = self._find_descendant(root_hwnd, (lambda c: c == preferred_class))
            if hwnd:
                return (hwnd, cls)
        return self._find_descendant(root_hwnd, (lambda c: c.upper().startswith(_CHILD_CLASS_PREFIX)))

    
    def _resolve_surface(self, top_hwnd, top_class, preferred_class = ''):
        '''Resolve the game surface for a top-level window.

Google Play Games window topology varies across machines/builds:
- Some have an outer ``HwndWrapper`` shell with a ``CROSVM*`` **descendant** (capture that).
- Others expose ``CROSVM*`` as the **top-level window itself** (no wrapper); capture it directly.

Returns ``(surface_hwnd, surface_class)`` or ``(0, "")`` when no surface is present.
'''
        (hwnd, cls) = self._find_crosvm_descendant(top_hwnd, preferred_class)
        if hwnd:
            return (hwnd, cls)
        if top_class.upper().startswith(_CHILD_CLASS_PREFIX):
            return (top_hwnd, top_class)
        return (0, '')

    
    def enumerate_windows(self):
        '''List visible, titled top-level windows with their resolved game surface (if any).

Used by the Settings picker so users can choose the right window when auto-detection
fails. Candidates with a CROSVM surface are sorted first.
'''
        EnumWindows = self.user32.EnumWindows
        EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        IsWindowVisible = self.user32.IsWindowVisible
        candidates = []
        
        def enum_top_cb(hwnd, lParam):
            if IsWindowVisible(hwnd):
                title = self._get_title(hwnd)
                if title:
                    top_class = self._get_class(hwnd)
                    (child_hwnd, child_class) = self._resolve_surface(hwnd, top_class)
                    candidates.append(WindowCandidate(top_hwnd = hwnd, title = title, top_class = top_class, child_hwnd = child_hwnd, child_class = child_class))
            return True

        EnumWindows(EnumWindowsProc(enum_top_cb), 0)
        candidates.sort(key = (lambda c: (not (c.is_game), c.title.lower())))
        return candidates

    
    def enumerate_descendants(self, root_hwnd):
        '''All descendant windows of ``root_hwnd`` (class, title, size, depth) for diagnostics.'''
        EnumChildWindows = self.user32.EnumChildWindows
        EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        results = []
        seen = set()
        
        def walk(parent_hwnd, depth):
            
            def cb(child_hwnd, lParam):
                if child_hwnd not in seen:
                    seen.add(child_hwnd)
                    cls = self._get_class(child_hwnd)
                    size = self.window_pixel_size(child_hwnd)
                    results.append(DescendantInfo(hwnd = child_hwnd, cls = cls, title = self._get_title(child_hwnd), width = size[0] if size else 0, height = size[1] if size else 0, depth = depth, is_surface = cls.upper().startswith(_CHILD_CLASS_PREFIX)))
                    walk(child_hwnd, depth + 1)
                return True

            EnumChildWindows(parent_hwnd, EnumWindowsProc(cb), 0)

        walk(root_hwnd, 0)
        return results

    
    def window_pixel_size(self, hwnd):
        '''Outer pixel size of any HWND via ``GetWindowRect`` (same basis as :meth:`screenshot`).'''
        if not hwnd:
            return None

        try:
            rect = wintypes.RECT()
            self.user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w <= 0 or h <= 0:
                return None
            return (int(w), int(h))
        except Exception:
            return None


    def _resolve_hwnd(self, selection):
        '''Resolve the game-surface HWND from a pinned selection, or auto-detect when unset.'''
        if not selection.is_set():
            return self._auto_detect_child()
        wanted_title = selection.title.strip().lower()
        for cand in self.enumerate_windows():
            if wanted_title and cand.title.strip().lower() != wanted_title:
                continue
            if selection.top_class and cand.top_class != selection.top_class:
                continue
            (surface_hwnd, _) = self._resolve_surface(cand.top_hwnd, cand.top_class, selection.child_class)
            if not surface_hwnd:
                continue
            self.enumerate_windows()
            return surface_hwnd
        return 0

    
    def _auto_detect_child(self):
        """Default Google Play Games detection: a 'Clash of Clans' window with a CROSVM surface.

The surface may be a descendant (under an ``HwndWrapper`` shell) or the top-level window
itself. The CROSVM requirement alone excludes Chromium hosts (Discord, Chrome) that merely
share the title substring, so no outer-class gate is needed.
"""
        name = self.window_name.lower()
        for cand in self.enumerate_windows():
            if not cand.is_game:
                continue
            if name and name not in cand.title.lower():
                continue
            self.enumerate_windows()
            return cand.child_hwnd
        return 0

    def find_game_top_hwnd(self):
        '''Top-level window of the open game (the one picked in Settings first), 0 when it is
        not open. Quiet: logs nothing and leaves ``self.hwnd`` alone, so it can be polled
        while the game starts.'''
        name = self.window_name.lower()
        games = [c for c in self.enumerate_windows() if c.is_game]
        picked = load_window_selection()
        title = picked.title.strip().lower() if picked else ''
        if title:
            for c in games:
                if c.title.strip().lower() == title and picked.top_class in ('', c.top_class):
                    return c.top_hwnd
        return next((c.top_hwnd for c in games if name in c.title.lower()), 0)

    
    def get_outer_pixel_size(self):
        '''
Outer window size in pixels (``GetWindowRect``), same basis as :meth:`screenshot`.
'''
        if not self._ensure_hwnd():
            return None
        
        try:
            rect = wintypes.RECT()
            self.user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w <= 0 or h <= 0:
                return None
            return (int(w), int(h))
        except Exception:
            return None


    
    # A lost window is searched again at most this often (a failed search logs two warnings).
    _REFIND_INTERVAL_SECONDS = 2.0

    def _ensure_hwnd(self):
        '''True when ``self.hwnd`` is a live window. A handle that died (game or Google Play
        Games restarted) is dropped and searched again, instead of failing every capture
        for the rest of the run.'''
        if self.hwnd and not self.user32.IsWindow(self.hwnd):
            logger.warning('Game window handle %s is no longer valid — searching the window again', self.hwnd)
            self.hwnd = 0
        if self.hwnd:
            return True
        now = time.monotonic()
        if now - self._last_find_attempt < self._REFIND_INTERVAL_SECONDS:
            return False
        self._last_find_attempt = now
        return bool(self.find_window())

    def screenshot(self):
        '''Captures a screenshot of the window.'''
        if not self._ensure_hwnd():
            return None
        hwnd = self.hwnd
        (hwndDC, mfcDC, hbitmap, old_obj) = (0, 0, 0, 0)
        try:
            rect = wintypes.RECT()
            self.user32.GetWindowRect(hwnd, ctypes.byref(rect))
            width = rect.right - rect.left
            height = rect.bottom - rect.top
            if width <= 0 or height <= 0:
                return None
            hwndDC = self.user32.GetWindowDC(hwnd)
            mfcDC = self.gdi32.CreateCompatibleDC(hwndDC)
            hbitmap = self.gdi32.CreateCompatibleBitmap(hwndDC, width, height)
            old_obj = self.gdi32.SelectObject(mfcDC, hbitmap)
            PW_RENDERFULLCONTENT = 2
            self.user32.PrintWindow(hwnd, mfcDC, PW_RENDERFULLCONTENT)
            bmi = _BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.biWidth = width
            bmi.biHeight = -height
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = 0
            buffer = (ctypes.c_ubyte * (width * height * 4))()
            self.gdi32.GetDIBits(hwndDC, hbitmap, 0, height, ctypes.byref(buffer), ctypes.byref(bmi), 0)
            # The DIB is already BGRA: view it in place and drop alpha (one copy, ~1 ms;
            # the old bytes() -> PIL -> np.array -> cvtColor chain took ~13 ms at 2560x1440).
            bgra = np.frombuffer(buffer, dtype = np.uint8).reshape(height, width, 4)
            return cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)
        except Exception as e:
            logger.error(f'''Screenshot failed: {e}''')
            return None
        finally:
            # GDI objects are released even when a call above raised.
            if mfcDC and old_obj:
                self.gdi32.SelectObject(mfcDC, old_obj)
            if hbitmap:
                self.gdi32.DeleteObject(hbitmap)
            if mfcDC:
                self.gdi32.DeleteDC(mfcDC)
            if hwndDC:
                self.user32.ReleaseDC(hwnd, hwndDC)



