"""Humanization helpers — one place, consistent across TUI and xlsx."""

from __future__ import annotations

import datetime as _dt
from typing import Any

import humanize


def count(n: int | float | None) -> str:
    """53607 -> '53.6k', 1_400_000 -> '1.4M'. None/0 -> '0'."""
    if n is None or n == 0:
        return "0"
    n = float(n)
    if abs(n) < 1_000:
        return f"{int(n):,}"
    return humanize.intword(n, format="%.1f").replace(" million", "M") \
        .replace(" billion", "B").replace(" trillion", "T") \
        .replace(" thousand", "k").replace("1.0M", "1M")


def bytes_(n: int | float | None) -> str:
    """Binary-prefix bytes: 1.6 TiB, 412.7 GiB."""
    if n is None:
        return "—"
    return humanize.naturalsize(n, binary=True, format="%.1f")


def rate(bps: float | None) -> str:
    """Bytes/sec -> '12.3 MB/s'."""
    if bps is None or bps <= 0:
        return "—"
    return humanize.naturalsize(bps, binary=False, format="%.1f") + "/s"


def duration(seconds: float | None) -> str:
    """ETA / elapsed in precise delta form."""
    if seconds is None or seconds < 0:
        return "—"
    if seconds < 60:
        return f"{int(seconds)}s"
    delta = _dt.timedelta(seconds=int(seconds))
    return humanize.precisedelta(delta, minimum_unit="minutes", format="%0.0f")


def ago(ts: str | _dt.datetime | None) -> str:
    """Natural relative time: '3m ago', 'yesterday', 'never'."""
    if ts is None:
        return "never"
    if isinstance(ts, str):
        try:
            ts = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            return ts
    now = _dt.datetime.now(ts.tzinfo) if ts.tzinfo else _dt.datetime.now()
    return humanize.naturaltime(now - ts)


def absolute(ts: str | _dt.datetime | None, short: bool = False) -> str:
    """Absolute date, short = 'Jan 2020', long = '15 Jan 2020 14:23'."""
    if ts is None:
        return "—"
    if isinstance(ts, str):
        try:
            ts = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            return ts
    return ts.strftime("%b %Y" if short else "%-d %b %Y %H:%M")


def pct(done: float, total: float) -> str:
    if total <= 0:
        return "—"
    return f"{done / total * 100:.1f}%"


def progress_bar(done: float, total: float, width: int = 20,
                 filled: str = "█", half: str = "▓", empty: str = "░") -> str:
    """Retro block-char bar. Returns a width-char string."""
    if total <= 0:
        return empty * width
    frac = max(0.0, min(1.0, done / total))
    whole = int(frac * width)
    leftover = (frac * width) - whole
    bar = filled * whole
    if leftover > 0.5 and whole < width:
        bar += half
        whole += 1
    return bar + empty * (width - whole)


def eta(done_bytes: float, total_bytes: float, rate_bps: float) -> str:
    """Estimated seconds remaining -> humanized."""
    if rate_bps <= 0 or total_bytes <= done_bytes:
        return "—"
    return duration((total_bytes - done_bytes) / rate_bps)


def all_samples() -> dict[str, Any]:
    return {
        "count_small":    count(12),
        "count_k":        count(53607),
        "count_m":        count(1_400_000),
        "bytes_big":      bytes_(1_600_000_000_000),
        "rate":           rate(12.3 * 1024 * 1024),
        "duration":       duration(21000),
        "ago":            ago(_dt.datetime.now() - _dt.timedelta(minutes=3)),
        "absolute_short": absolute(_dt.datetime(2020, 1, 15), short=True),
        "pct":            pct(68, 100),
        "bar":            progress_bar(68, 100),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(all_samples(), indent=2, default=str))
