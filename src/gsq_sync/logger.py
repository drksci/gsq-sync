"""Daily-rotating debug log.

Lands at {sync_root}/.gsqsync/debug.log. Rotates at midnight, keeps 1 backup
(yesterday's) — effectively "truncate daily" as requested.

Console is WARNING+ by default; file captures DEBUG. All typed exceptions
from ckan/download/store bubble through here.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

_CONFIGURED = False
_LOG_PATH: Path | None = None


def setup(sync_root: Path, level: int = logging.DEBUG) -> Path:
    """Configure root logger. Idempotent — safe to call on every launch."""
    global _CONFIGURED, _LOG_PATH
    log_dir = sync_root / ".gsqsync"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "debug.log"

    root = logging.getLogger()
    root.setLevel(level)

    if _CONFIGURED and _LOG_PATH == log_path:
        return log_path

    # wipe existing handlers so a sync-root change rewires cleanly
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter(
        fmt="%(asctime)s %(levelname)-5s %(name)-18s %(message)s",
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

    # quiet noisy deps
    for noisy in ("httpx", "httpcore", "urllib3", "hpack"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _CONFIGURED = True
    _LOG_PATH = log_path
    logging.getLogger("gsq_sync").info("logger ready @ %s", log_path)
    return log_path


def log_path() -> Path | None:
    return _LOG_PATH


def get(name: str) -> logging.Logger:
    return logging.getLogger(f"gsq_sync.{name}")
