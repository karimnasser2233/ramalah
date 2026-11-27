# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Ramalah Python parts (v3 #46, rebranded v4).

Builds Ramalah.exe from app/zaky_app.py (the standalone window), bundling
the updater as an importable module plus its data file (updater/config.json).
Ramalah is fully open and free — there is no license manager anymore.

Run on a Windows machine only — PyInstaller CANNOT cross-compile from
Linux. See installer/build_windows.ps1 for the exact build steps.
"""

import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(ROOT, "app", "zaky_app.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[
        (os.path.join(ROOT, "updater", "config.json"), "updater"),
    ],
    hiddenimports=[
        "app.vr_info",
        "updater.updater",
        "webview",
        "pystray",
        "PIL",
        "cryptography",
        "segno",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Ramalah",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(ROOT, "website", "logo.ico") if os.path.exists(os.path.join(ROOT, "website", "logo.ico")) else None,
)
