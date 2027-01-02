'''Opens Clash of Clans through Google Play Games, or brings its window to the front.'''
import ctypes
import os
import winreg
from ctypes import wintypes
from app.utils.logger import setup_logger
logger = setup_logger('GameLauncher')
_PROTOCOL = 'googleplaygames'
# The address inside the Start menu shortcut Google Play Games makes for the game: the same
# on every PC, wherever Google Play Games is installed.
GAME_URL = f'{_PROTOCOL}://launch/?id=com.supercell.clashofclans&lid=1&pid=1'
_SW_RESTORE = 9


def is_play_games_installed():
    '''True when Windows knows which program opens ``googleplaygames://`` addresses.'''
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf'{_PROTOCOL}\shell\open\command'):
            return True
    except OSError:
        return False


def launch_game():
    '''Ask Google Play Games to open Clash of Clans; False when Windows refuses. Returns at
    once: the game window shows up some time later.'''
    dll_dir = _reset_dll_directory()
    try:
        os.startfile(GAME_URL)
    except OSError as exc:
        logger.error('Could not open Clash of Clans: %s', exc)
        return False
    finally:
        if dll_dir:
            ctypes.windll.kernel32.SetDllDirectoryW(dll_dir)
    logger.info('Opening Clash of Clans through Google Play Games')
    return True


def _reset_dll_directory():
    '''The one-file exe points the DLL search at its own temporary folder, and programs it
    starts inherit that: clear it, and return the old value ('' when there was none).'''
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_unicode_buffer(1024)
    if not kernel32.GetDllDirectoryW(len(buf), buf):
        return ''
    kernel32.SetDllDirectoryW(None)
    return buf.value


def bring_to_front(hwnd):
    '''Show the game window, restoring it when minimised (the bot cannot read it then).'''
    user32 = ctypes.windll.user32
    hwnd = wintypes.HWND(hwnd)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, _SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
