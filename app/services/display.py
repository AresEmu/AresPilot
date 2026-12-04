'''16:9 display switch of the active backend (see :mod:`app.services.backend`).'''
from app.services.backend import IS_ANDROID

if IS_ANDROID:
    from app.services.android.display import DisplayService
else:
    from app.services.win32.display import DisplayService

__all__ = ['DisplayService']
