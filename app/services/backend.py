'''Which game backend the services use.

``win32``   — Google Play Games for PC: window capture and window messages (Windows only).
``android`` — any Android device reachable with ADB: Waydroid, an emulator or a phone.
              This is the only backend on Linux, and it also works on Windows.

``ARESPILOT_BACKEND`` forces one of the two.
'''
from __future__ import annotations
import os
import sys

WIN32 = 'win32'
ANDROID = 'android'


def _pick():
    forced = os.environ.get('ARESPILOT_BACKEND', '').strip().lower()
    if forced == ANDROID:
        return ANDROID
    if forced == WIN32 and sys.platform == 'win32':
        return WIN32
    return WIN32 if sys.platform == 'win32' else ANDROID


BACKEND = _pick()
IS_ANDROID = BACKEND == ANDROID
