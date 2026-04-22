# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — onefile cross-platform build.

    uv run pyinstaller pyinstaller.spec
"""

import sys
from pathlib import Path

HERE = Path(SPECPATH).resolve()
ICON_MAC = HERE / "build" / "icon.icns"
ICON_WIN = HERE / "build" / "icon.ico"

block_cipher = None

a = Analysis(
    ["src/gsq_sync/__main__.py"],
    pathex=["src"],
    binaries=[],
    datas=[
        ("src/gsq_sync/assets", "gsq_sync/assets"),
    ],
    hiddenimports=[
        "gsq_sync", "gsq_sync.app", "gsq_sync.splash",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "pytest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="gsq-sync",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_WIN) if sys.platform.startswith("win") and ICON_WIN.exists()
         else (str(ICON_MAC) if sys.platform == "darwin" and ICON_MAC.exists() else None),
)

if sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name="GSQ Sync.app",
        icon=str(ICON_MAC) if ICON_MAC.exists() else None,
        bundle_identifier="com.drksci.gsq-sync",
        info_plist={
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleVersion": "0.1.0",
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "LSUIElement": False,
        },
    )
