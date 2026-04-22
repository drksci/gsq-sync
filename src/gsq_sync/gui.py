"""Native-window launcher — embeds the Textual TUI via textual-serve + pywebview.

Double-click the .app → TUI renders inside a Cocoa window via WebKit + xterm.js.
No Terminal.app spawning.

Flow:
    [GUI process]            [CLI sidecar — per-websocket connection]
    gsq-sync                 gsq-sync-cli
      │                        │
      ├─ launches aiohttp      └─ Textual TUI on stdio (pty from textual-serve)
      │   (textual-serve.Server) on the main thread
      │
      └─ pywebview window at http://127.0.0.1:<port>

The CLI sidecar is a plain console binary (no .app wrapper) so macOS
LaunchServices doesn't spawn a Terminal for it.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path


def _free_port() -> int:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _frozen() -> bool:
    return getattr(sys, "frozen", False)


def _cli_binary() -> str:
    """Shell-quoted command that launches the Textual TUI as a console process."""
    if _frozen():
        # In the .app, Contents/MacOS/ holds both gsq-sync and gsq-sync-cli.
        # On Windows, both exes sit next to each other in the install dir.
        here = Path(sys.executable).parent
        candidate = here / ("gsq-sync-cli.exe" if sys.platform.startswith("win") else "gsq-sync-cli")
        if not candidate.exists():
            # Fallback: try alongside _MEIPASS
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                alt = Path(meipass).parent / candidate.name
                if alt.exists():
                    candidate = alt
        return f'"{candidate}"'
    # Dev: use uv / current python
    return f'"{sys.executable}" -m gsq_sync._tui_entry'


def _textual_serve_asset_paths() -> tuple[str, str]:
    """Return absolute (statics_path, templates_path) for textual-serve.

    - Dev / pip install: live under the installed package.
    - PyInstaller frozen: bundled under `textual_serve/` inside _MEIPASS.
    """
    if _frozen():
        base = Path(getattr(sys, "_MEIPASS", sys.executable)).resolve()
        return (
            str(base / "textual_serve" / "static"),
            str(base / "textual_serve" / "templates"),
        )
    import textual_serve
    ts_root = Path(textual_serve.__file__).parent
    return (str(ts_root / "static"), str(ts_root / "templates"))


def _wait_for_port(port: int, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
            s.settimeout(0.3)
            try:
                s.connect(("127.0.0.1", port))
                return True
            except OSError:
                time.sleep(0.2)
    return False


def _run_serve_in_thread(port: int) -> threading.Thread:
    """textual-serve only works from the main thread of a *process*. A fresh
    Python thread that creates its own asyncio event loop qualifies.
    """
    statics_path, templates_path = _textual_serve_asset_paths()
    command = _cli_binary()

    def _run() -> None:
        import asyncio
        import signal

        from aiohttp import web
        from textual_serve.server import Server

        # Fresh event loop for this thread — textual-serve uses
        # add_signal_handler in its serve(), which we bypass by calling
        # aiohttp's run_app directly with handle_signals=False.
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        server = Server(
            command=command,
            host="127.0.0.1",
            port=port,
            statics_path=statics_path,
            templates_path=templates_path,
        )
        server.debug = False
        server.initialize_logging()

        web.run_app(
            server._make_app(),
            host=server.host,
            port=server.port,
            handle_signals=False,  # bypass the main-thread-only SIGINT handler
            loop=loop,
            print=lambda *args: None,
        )

    t = threading.Thread(target=_run, daemon=True, name="textual-serve")
    t.start()
    return t


def _run_gui() -> int:
    import webview  # late import — heavy pyobjc graph

    port = int(os.environ.get("GSQ_SYNC_PORT") or _free_port())
    _run_serve_in_thread(port)

    if not _wait_for_port(port, timeout=15.0):
        # Write crash hint to a place the user can find from the .app.
        from pathlib import Path as _P
        log = _P.home() / "Library" / "Logs" / "gsq-sync.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"textual-serve did not come up on :{port}\n")
        return 1

    webview.create_window(
        title="GSQ Sync",
        url=f"http://127.0.0.1:{port}",
        width=1200,
        height=760,
        min_size=(820, 520),
        background_color="#080808",
    )
    webview.start()
    return 0


def main(argv: list[str] | None = None) -> int:
    # The GUI launcher has no sub-modes — the TUI lives in a separate binary.
    return _run_gui()


if __name__ == "__main__":
    sys.exit(main())
