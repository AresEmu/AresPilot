'''Input injection service of the active backend (see :mod:`app.services.backend`).'''
from app.services.backend import IS_ANDROID

if IS_ANDROID:
    from app.services.android.input import InputService
else:
    from app.services.win32.input import InputService

__all__ = ['InputService']
