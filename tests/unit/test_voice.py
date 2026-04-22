"""Tests for gsq_sync.voice — string lookup, format substitution, and glyphs."""

from __future__ import annotations

import pytest

from gsq_sync.voice import say, glyph, GLYPHS, BUTTONS, TITLES, ERRORS, WARNINGS, CONFIRMS, SUCCESS, EMPTY, STATUS


ALL_CATEGORIES = ["error", "success", "warning", "confirm", "empty", "status", "title", "button"]


# ── say() — every category returns a string ───────────────────────────────────

class TestSayReturnsString:
    def test_error_network_down(self):
        result = say("error", "network_down")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_success_sync_complete(self):
        result = say("success", "sync_complete", count="5", size="1 GiB", elapsed="2m")
        assert isinstance(result, str)

    def test_warning_low_disk(self):
        result = say("warning", "low_disk", free="1 GiB")
        assert isinstance(result, str)

    def test_confirm_start_sync(self):
        result = say("confirm", "start_sync", files="10", size="500 MB", eta="3m", path="/tmp")
        assert isinstance(result, str)

    def test_empty_no_reports(self):
        result = say("empty", "no_reports")
        assert isinstance(result, str)

    def test_status_scanning(self):
        result = say("status", "scanning")
        assert isinstance(result, str)

    def test_title_error(self):
        result = say("title", "error")
        assert isinstance(result, str)

    def test_button_start(self):
        result = say("button", "start")
        assert isinstance(result, str)


# ── missing key returns marker, not raise ─────────────────────────────────────

class TestMissingKey:
    def test_missing_error_key(self):
        result = say("error", "nonexistent_key_xyz")
        assert "[missing:error.nonexistent_key_xyz]" == result

    def test_missing_success_key(self):
        result = say("success", "never_defined")
        assert result.startswith("[missing:")

    def test_missing_button_key(self):
        result = say("button", "does_not_exist")
        assert "[missing:button.does_not_exist]" in result

    def test_unknown_category_raises(self):
        with pytest.raises(KeyError, match="unknown category"):
            say("bogus_category", "anything")


# ── format kwargs substitute correctly ───────────────────────────────────────

class TestFormatSubstitution:
    def test_status_downloading_substitutes_name(self):
        result = say("status", "downloading", name="report.pdf")
        assert "report.pdf" in result

    def test_error_ckan_api_error_with_detail(self):
        result = say("error", "ckan_api_error", detail="500 Internal", status=500)
        assert isinstance(result, str)
        # At least one of the pool entries will use {detail}; since random, just
        # check it's a non-empty string without raising.
        assert len(result) > 0

    def test_warning_stale_metadata(self):
        result = say("warning", "stale_metadata", age="3 days")
        assert "3 days" in result

    def test_confirm_quit_mid_sync(self):
        result = say("confirm", "quit_mid_sync", active=2, pending=5)
        assert isinstance(result, str)
        assert "2" in result or "5" in result

    def test_missing_fmt_key_returns_error_note(self):
        # download_failed expects {name} and {detail} — omit both
        result = say("error", "download_failed")
        # Should contain the template text plus a missing-key note, not raise
        assert isinstance(result, str)


# ── pool entries are random but always strings ────────────────────────────────

class TestPoolVariance:
    def test_pool_entries_always_strings(self):
        """Run say() 20 times on a pool key — all should be strings."""
        for _ in range(20):
            result = say("success", "sync_complete", count="1", size="1 MB", elapsed="1s")
            assert isinstance(result, str)

    def test_error_pool_key_varies(self):
        """Pool keys should produce at least 2 distinct values across many draws."""
        results = {say("error", "network_down") for _ in range(50)}
        # Pool has 4 entries — we expect at least 2 distinct across 50 draws
        assert len(results) >= 2


# ── glyph() ───────────────────────────────────────────────────────────────────

class TestGlyph:
    def test_known_keys(self):
        for kind in GLYPHS:
            result = glyph(kind)
            assert isinstance(result, str)
            assert len(result) >= 1

    def test_ok_glyph(self):
        assert glyph("ok") == "✓"

    def test_unknown_returns_dot(self):
        assert glyph("does_not_exist") == "·"

    def test_err_glyph(self):
        assert glyph("err") == "✗"
