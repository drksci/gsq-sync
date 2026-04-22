"""Tests for gsq_sync.format humanization helpers."""

from __future__ import annotations

import datetime as dt
import pytest

from gsq_sync import format as fmt


# ── count ─────────────────────────────────────────────────────────────────────

class TestCount:
    def test_none_returns_zero(self):
        assert fmt.count(None) == "0"

    def test_zero_returns_zero(self):
        assert fmt.count(0) == "0"

    def test_small_integer(self):
        assert fmt.count(1) == "1"

    def test_hundreds(self):
        assert fmt.count(999) == "999"

    def test_thousands(self):
        result = fmt.count(53_607)
        assert "k" in result.lower() or "53" in result

    def test_millions(self):
        result = fmt.count(1_400_000)
        assert "M" in result or "1.4" in result

    def test_billions(self):
        result = fmt.count(2_000_000_000)
        assert "B" in result or "billion" in result.lower()

    def test_float_input(self):
        # Should not raise
        assert fmt.count(1.5) == "2" or fmt.count(1.5) == "1"

    def test_negative(self):
        # Edge: negative small value
        result = fmt.count(-5)
        assert "-5" in result or "5" in result


# ── bytes_ ────────────────────────────────────────────────────────────────────

class TestBytes:
    def test_none_returns_dash(self):
        assert fmt.bytes_(None) == "—"

    def test_zero(self):
        result = fmt.bytes_(0)
        assert "0" in result and "B" in result

    def test_kilobytes(self):
        result = fmt.bytes_(1024)
        assert "KiB" in result or "K" in result

    def test_megabytes(self):
        result = fmt.bytes_(1024 * 1024)
        assert "MiB" in result or "M" in result

    def test_gigabytes(self):
        result = fmt.bytes_(1024 ** 3)
        assert "GiB" in result or "G" in result

    def test_terabytes(self):
        result = fmt.bytes_(1_600_000_000_000)
        assert "TiB" in result or "T" in result

    def test_boundary_1023(self):
        # Just under 1 KiB — should show bytes
        result = fmt.bytes_(1023)
        assert "B" in result


# ── duration ──────────────────────────────────────────────────────────────────

class TestDuration:
    def test_none_returns_dash(self):
        assert fmt.duration(None) == "—"

    def test_negative_returns_dash(self):
        assert fmt.duration(-1) == "—"

    def test_zero(self):
        assert fmt.duration(0) == "0s"

    def test_under_60(self):
        assert fmt.duration(45) == "45s"

    def test_exactly_60(self):
        result = fmt.duration(60)
        assert "minute" in result or "60s" in result or "1" in result

    def test_hours(self):
        result = fmt.duration(3600)
        assert "hour" in result or "60" in result

    def test_large(self):
        result = fmt.duration(21_000)
        assert result != "—"
        assert len(result) > 0


# ── ago ───────────────────────────────────────────────────────────────────────

class TestAgo:
    def test_none_returns_never(self):
        assert fmt.ago(None) == "never"

    def test_datetime_recent(self):
        now = dt.datetime.now()
        result = fmt.ago(now - dt.timedelta(minutes=3))
        assert "minute" in result or "now" in result or "3" in result

    def test_iso_string(self):
        ts = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)).isoformat()
        result = fmt.ago(ts)
        assert result != "never"

    def test_iso_string_Z_suffix(self):
        ts = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        result = fmt.ago(ts)
        assert "hour" in result or "1" in result

    def test_invalid_string_passthrough(self):
        result = fmt.ago("not-a-date")
        assert result == "not-a-date"


# ── absolute ─────────────────────────────────────────────────────────────────

class TestAbsolute:
    def test_none_returns_dash(self):
        assert fmt.absolute(None) == "—"

    def test_short_format(self):
        ts = dt.datetime(2020, 1, 15)
        result = fmt.absolute(ts, short=True)
        assert "Jan" in result and "2020" in result

    def test_long_format(self):
        ts = dt.datetime(2020, 1, 15, 14, 23)
        result = fmt.absolute(ts, short=False)
        assert "Jan" in result and "2020" in result and "14:23" in result

    def test_iso_string_input(self):
        result = fmt.absolute("2023-06-01T00:00:00")
        assert "2023" in result

    def test_invalid_string_passthrough(self):
        result = fmt.absolute("not-a-date")
        assert result == "not-a-date"


# ── pct ───────────────────────────────────────────────────────────────────────

class TestPct:
    def test_zero_total_returns_dash(self):
        assert fmt.pct(0, 0) == "—"

    def test_negative_total_returns_dash(self):
        assert fmt.pct(5, -1) == "—"

    def test_half(self):
        assert fmt.pct(50, 100) == "50.0%"

    def test_full(self):
        assert fmt.pct(100, 100) == "100.0%"

    def test_precision(self):
        result = fmt.pct(1, 3)
        assert "%" in result


# ── progress_bar ──────────────────────────────────────────────────────────────

class TestProgressBar:
    def test_zero_total_all_empty(self):
        bar = fmt.progress_bar(0, 0, width=10)
        assert len(bar) == 10
        assert all(c == "░" for c in bar)

    def test_full(self):
        bar = fmt.progress_bar(100, 100, width=10)
        assert len(bar) == 10
        assert all(c == "█" for c in bar)

    def test_half(self):
        bar = fmt.progress_bar(50, 100, width=10)
        assert len(bar) == 10
        assert "█" in bar and "░" in bar

    def test_width_respected(self):
        for w in (5, 20, 40):
            assert len(fmt.progress_bar(10, 100, width=w)) == w

    def test_over_full_clamps(self):
        bar = fmt.progress_bar(200, 100, width=10)
        assert len(bar) == 10


# ── eta ───────────────────────────────────────────────────────────────────────

class TestEta:
    def test_zero_rate_returns_dash(self):
        assert fmt.eta(0, 1000, 0) == "—"

    def test_already_done_returns_dash(self):
        assert fmt.eta(1000, 1000, 500) == "—"

    def test_halfway_at_1mbps(self):
        result = fmt.eta(0, 1_000_000, 1_000_000)
        assert result == "1s"

    def test_large_remaining(self):
        # 1 GiB at 1 MB/s → ~1024 seconds → should give some minutes
        result = fmt.eta(0, 1024 * 1024 * 1024, 1024 * 1024)
        assert result != "—"
        assert len(result) > 0
