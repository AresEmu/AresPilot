'''Game capture service of the active backend (see :mod:`app.services.backend`).'''
from app.services.backend import IS_ANDROID

if IS_ANDROID:
    from app.services.android.window import DescendantInfo, WindowCandidate, WindowService, _redact_title
else:
    from app.services.win32.window import DescendantInfo, WindowCandidate, WindowService, _redact_title

__all__ = ['DescendantInfo', 'WindowCandidate', 'WindowService', '_redact_title']
