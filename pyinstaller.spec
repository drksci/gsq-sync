# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — two targets.

    gsq-sync-cli   console binary, runs the Textual TUI on stdio
    GSQ Sync.app   windowed bundle, embeds the TUI via pywebview

The GUI launcher spawns gsq-sync-cli as a sidecar per websocket session. Both
binaries bundle the same asset tree (icons + sounds).

    uv run pyinstaller pyinstaller.spec --clean --noconfirm
"""

import sys
from pathlib import Path

HERE = Path(SPECPATH).resolve()
ICON_MAC = HERE / "build" / "icon.icns"
ICON_WIN = HERE / "build" / "icon.ico"
ASSETS = [("src/gsq_sync/assets", "gsq_sync/assets")]

# ── shared analysis knobs ────────────────────────────────────────────────────

def _hidden() -> list[str]:
    return [
        "gsq_sync",
        "gsq_sync.app",
        "gsq_sync.splash",
        "gsq_sync._tui_entry",
        "textual_serve",
        "textual_serve.server",
        "textual_serve.app_service",
        "textual_serve.download_manager",
    ]


# ── CLI binary (console mode) ────────────────────────────────────────────────

cli_a = Analysis(
    ["src/gsq_sync/_tui_entry.py"],
    pathex=["src"],
    datas=ASSETS + [
        # textual_serve ships its own static/templates — always bundle them so
        # the GUI launcher can locate them when frozen.
        (str(Path(sys.executable).parent.parent / "lib"), "lib") if False else None,
    ] if False else ASSETS,
    binaries=[],
    hiddenimports=["gsq_sync", "gsq_sync.app", "gsq_sync.splash"],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "pytest", "webview"],
    hookspath=[],
    runtime_hooks=[],
)
cli_pyz = PYZ(cli_a.pure, cli_a.zipped_data)
cli_exe = EXE(
    cli_pyz, cli_a.scripts, cli_a.binaries, cli_a.zipfiles, cli_a.datas, [],
    name="gsq-sync-cli",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=True,
    disable_windowed_traceback=False, argv_emulation=False,
    icon=str(ICON_WIN) if sys.platform.startswith("win") and ICON_WIN.exists()
         else (str(ICON_MAC) if sys.platform == "darwin" and ICON_MAC.exists() else None),
)


# ── GUI launcher (windowed) ──────────────────────────────────────────────────

# Locate textual-serve's static + templates so we can ship them inside the .app
# (the GUI code passes absolute paths to Server() — those paths must exist in
# the frozen layout).
import textual_serve as _ts_pkg
_ts_root = Path(_ts_pkg.__file__).parent
_ts_assets = [
    (str(_ts_root / "static"), "textual_serve/static"),
    (str(_ts_root / "templates"), "textual_serve/templates"),
]

gui_a = Analysis(
    ["src/gsq_sync/gui.py"],
    pathex=["src"],
    datas=ASSETS + _ts_assets,
    binaries=[],
    hiddenimports=_hidden() + [
        "webview", "webview.platforms.cocoa",
        "aiohttp", "aiohttp.web",
    ],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "pytest"],
    hookspath=[],
    runtime_hooks=[],
)
gui_pyz = PYZ(gui_a.pure, gui_a.zipped_data)
gui_exe = EXE(
    gui_pyz, gui_a.scripts, gui_a.binaries, gui_a.zipfiles, gui_a.datas, [],
    name="gsq-sync",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False,
    disable_windowed_traceback=False, argv_emulation=False,
    icon=str(ICON_WIN) if sys.platform.startswith("win") and ICON_WIN.exists()
         else (str(ICON_MAC) if sys.platform == "darwin" and ICON_MAC.exists() else None),
)

if sys.platform == "darwin":
    app = BUNDLE(
        gui_exe,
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
