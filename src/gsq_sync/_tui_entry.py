"""Separate TUI entrypoint for textual-serve.

textual-serve spawns this as a subprocess per websocket connection. Kept
separate from __main__.py so the argparse layer doesn't interfere.
"""

from __future__ import annotations

from gsq_sync.app import run


if __name__ == "__main__":
    run()
