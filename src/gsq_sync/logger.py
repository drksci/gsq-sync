"""Daily-rotating log file.

Lands at ``{sync_root}/.gsqsync/debug.log``. Rotates at midnight, keeps 1
backup (yesterday's). Default level is INFO to avoid flooding the event loop
with aiosqlite / markdown-it DEBUG noise that was starving the UI. Set
``GSQ_SYNC_DEBUG=1`` to get the full firehose on disk.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path

_CONFIGURED = False
_LOG_PATH: Path | None = None

# Dependency loggers that spam DEBUG and must be clamped even when GSQ_SYNC_DEBUG=1
# (otherwise every sqlite query and markdown parse step fills the log).
_NOISY_DEBUG_SOURCES = (
    "aiosqlite",            # every query / fetchone / commit
    "markdown_it",          # every parser rule
    "markdown_it.rules_block",
    "markdown_it.rules_inline",
    "httpx",                # per-request
    "httpcore",
    "urllib3",
    "hpack",
    "asyncio",              # selector events
)


def setup(sync_root: Path, level: int | None = None) -> Path:
    """Configure root logger. Idempotent — safe to call on every launch."""
    global _CONFIGURED, _LOG_PATH

    # Choose level: user-opt-in DEBUG via env var, otherwise INFO.
    if level is None:
        level = logging.DEBUG if os.environ.get("GSQ_SYNC_DEBUG") == "1" \
            else logging.INFO

    log_dir = sync_root / ".gsqsync"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "debug.log"

    root = logging.getLogger()
    root.setLevel(level)

    if _CONFIGURED and _LOG_PATH == log_path:
        return log_path

    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter(
        fmt="%(asctime)s %(levelname)-5s %(name)-22s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path, when="midnight", interval=1, backupCount=1,
        encoding="utf-8", utc=False,
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    console = logging.StreamHandler(sys.stderr)
    console.setLevel(logging.WARNING)
    console.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    root.addHandler(console)

    # Always silence the DEBUG-happy libraries, regardless of root level.
    for name in _NOISY_DEBUG_SOURCES:
        logging.getLogger(name).setLevel(logging.WARNING)

    _CONFIGURED = True
    _LOG_PATH = log_path
    logging.getLogger("gsq_sync").info("logger ready @ %s", log_path)
    return log_path


def log_path() -> Path | None:
    return _LOG_PATH


def get(name: str) -> logging.Logger:
    return logging.getLogger(f"gsq_sync.{name}")
