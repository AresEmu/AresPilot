# -*- mode: python ; coding: utf-8 -*-
# Linux build (folder, not a single file): python -m PyInstaller --noconfirm AresPilot-linux.spec
# adb and Tesseract are not bundled: they come from the system (apt install adb tesseract-ocr).
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = collect_submodules('app')

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('templates', 'templates'),
        ('assets', 'assets'),
        ('app/services/android/vendor', 'app/services/android/vendor'),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='AresPilot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='AresPilot',
)
