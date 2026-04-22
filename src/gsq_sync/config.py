"""Platformdirs-based user config and stats persistence.

Config lives in the OS user-data directory (via platformdirs).
Stats are mirrored to ``{sync_root}/.gsqsync/stats.json`` when sync_root is set.
Corrupt files are moved aside rather than deleted.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

from platformdirs import user_data_dir

APP_NAME = "gsq-sync"
CONFIG_VERSION = 1
STATS_VERSION = 1


# ── dataclasses ───────────────────────────────────────────────────────────────


def default_sync_root() -> Path:
    """Sensible default per platform — Documents on win/mac, home on linux."""
    home = Path.home()
    docs = home / "Documents"
    return (docs if docs.is_dir() else home) / "gsq-data"


@dataclass
class Config:
    version: int = CONFIG_VERSION
    sync_root: Path = field(default_factory=default_sync_root)
    followed_types: list[str] = field(default_factory=list)
    default_filters: dict[str, Any] = field(default_factory=dict)
    scan_interval_min: int = 15
    concurrency: int = 8
    last_seen_motd_idx: int | None = None
    configured: bool = False  # True once user has completed first-run setup


@dataclass
class Stats:
    version: int = STATS_VERSION
    first_run_at: str = ""
    last_sync_at: str = ""
    last_scan_at: str = ""
    totals: dict[str, Any] = field(default_factory=dict)
    by_type: dict[str, dict[str, Any]] = field(default_factory=dict)
    session: dict[str, Any] = field(default_factory=dict)


# ── paths ─────────────────────────────────────────────────────────────────────


def app_data_dir() -> Path:
    """Return the OS user-data directory for gsq-sync."""
    return Path(user_data_dir(APP_NAME))


def _config_path() -> Path:
    return app_data_dir() / "config.json"


def _stats_path() -> Path:
    return app_data_dir() / "stats.json"


# ── serialisation helpers ────────────────────────────────────────────────────


def _config_to_dict(cfg: Config) -> dict[str, Any]:
    d = asdict(cfg)
    d["sync_root"] = str(cfg.sync_root)
    return d


def _config_from_dict(d: dict[str, Any]) -> Config:
    d = dict(d)
    if "sync_root" in d:
        d["sync_root"] = Path(d["sync_root"])
    return Config(**{k: v for k, v in d.items() if k in Config.__dataclass_fields__})


def _stats_to_dict(s: Stats) -> dict[str, Any]:
    return asdict(s)


def _stats_from_dict(d: dict[str, Any]) -> Stats:
    return Stats(**{k: v for k, v in d.items() if k in Stats.__dataclass_fields__})


# ── atomic write ─────────────────────────────────────────────────────────────


def _atomic_write(path: Path, data: dict[str, Any]) -> None:
    """Write JSON atomically via a temp file and os.replace.

    Uses long-path prefix on Windows if needed for robustness.
    """
    import sys
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")

    # On Windows, ensure we use compatible path strings for os.replace
    if sys.platform.startswith("win"):
        tmp_str = str(tmp.resolve())
        path_str = str(path.resolve())
        # Add \\?\ prefix if path is long (>= 260 chars)
        if len(tmp_str) >= 260:
            tmp_str = f"\\\\?\\{tmp_str}"
        if len(path_str) >= 260:
            path_str = f"\\\\?\\{path_str}"
        os.replace(tmp_str, path_str)
    else:
        os.replace(tmp, path)


def _safe_read(path: Path) -> dict[str, Any] | None:
    """Read JSON, returning None if the file doesn't exist or is corrupt."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _move_corrupt(path: Path) -> None:
    ts = str(int(time.time()))
    corrupt = path.with_name(f".corrupt-{ts}-{path.name}")
    try:
        path.rename(corrupt)
    except OSError:
        pass


# ── config ────────────────────────────────────────────────────────────────────


def load_config() -> Config:
    """Load config from disk, returning defaults on missing or corrupt file."""
    path = _config_path()
    raw = _safe_read(path)
    if raw is None:
        if path.exists():
            _move_corrupt(path)
        return Config()
    try:
        return _config_from_dict(raw)
    except (TypeError, KeyError):
        _move_corrupt(path)
        return Config()


def save_config(cfg: Config) -> None:
    """Persist config atomically."""
    _atomic_write(_config_path(), _config_to_dict(cfg))


# ── stats ─────────────────────────────────────────────────────────────────────


def load_stats() -> Stats:
    """Load stats from disk, returning defaults on missing or corrupt file."""
    path = _stats_path()
    raw = _safe_read(path)
    if raw is None:
        if path.exists():
            _move_corrupt(path)
        return Stats()
    try:
        return _stats_from_dict(raw)
    except (TypeError, KeyError):
        _move_corrupt(path)
        return Stats()


def save_stats(s: Stats, sync_root: Path | None = None) -> None:
    """Persist stats atomically.

    Also mirrors to ``{sync_root}/.gsqsync/stats.json`` when *sync_root* is set.
    """
    data = _stats_to_dict(s)
    _atomic_write(_stats_path(), data)

    if sync_root is not None:
        mirror = sync_root / ".gsqsync" / "stats.json"
        mirror.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(mirror, data)
