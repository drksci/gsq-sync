"""Tests for gsq_sync.config — round-trip, corrupt-file quarantine, atomic write."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

import gsq_sync.config as cfg_mod
from gsq_sync.config import (
    Config,
    Stats,
    load_config,
    save_config,
    load_stats,
    save_stats,
    app_data_dir,
)


@pytest.fixture()
def isolated_app_dir(tmp_path, monkeypatch):
    """Redirect app_data_dir() to a temp directory for isolation."""
    data_dir = tmp_path / "app_data"
    data_dir.mkdir()
    monkeypatch.setattr(cfg_mod, "app_data_dir", lambda: data_dir)
    return data_dir


# ── Config round-trip ─────────────────────────────────────────────────────────

class TestConfigRoundTrip:
    def test_defaults_round_trip(self, isolated_app_dir):
        cfg = Config()
        save_config(cfg)
        loaded = load_config()
        assert loaded.version == cfg.version
        assert loaded.sync_root == cfg.sync_root
        assert loaded.concurrency == cfg.concurrency
        assert loaded.followed_types == cfg.followed_types

    def test_custom_values_round_trip(self, isolated_app_dir, tmp_path):
        sync_root = tmp_path / "my-data"
        cfg = Config(
            sync_root=sync_root,
            followed_types=["coal", "petroleum"],
            scan_interval_min=30,
            concurrency=4,
            configured=True,
        )
        save_config(cfg)
        loaded = load_config()
        assert loaded.sync_root == sync_root
        assert loaded.followed_types == ["coal", "petroleum"]
        assert loaded.scan_interval_min == 30
        assert loaded.concurrency == 4
        assert loaded.configured is True

    def test_missing_config_returns_defaults(self, isolated_app_dir):
        loaded = load_config()
        assert isinstance(loaded, Config)
        assert loaded.version == 1


# ── Stats round-trip ──────────────────────────────────────────────────────────

class TestStatsRoundTrip:
    def test_defaults_round_trip(self, isolated_app_dir):
        s = Stats()
        save_stats(s)
        loaded = load_stats()
        assert loaded.version == s.version
        assert loaded.totals == s.totals

    def test_custom_values_round_trip(self, isolated_app_dir):
        s = Stats(
            first_run_at="2024-01-01T00:00:00",
            last_sync_at="2024-06-01T12:00:00",
            totals={"files": 100, "bytes": 1024 * 1024},
        )
        save_stats(s)
        loaded = load_stats()
        assert loaded.first_run_at == "2024-01-01T00:00:00"
        assert loaded.last_sync_at == "2024-06-01T12:00:00"
        assert loaded.totals["files"] == 100

    def test_sync_root_mirror(self, isolated_app_dir, tmp_path):
        sync_root = tmp_path / "sync"
        sync_root.mkdir()
        s = Stats(last_sync_at="2024-01-01T00:00:00")
        save_stats(s, sync_root=sync_root)
        mirror = sync_root / ".gsqsync" / "stats.json"
        assert mirror.exists()
        data = json.loads(mirror.read_text())
        assert data["last_sync_at"] == "2024-01-01T00:00:00"


# ── Corrupt JSON quarantine ───────────────────────────────────────────────────

class TestCorruptFileQuarantine:
    def test_corrupt_config_is_quarantined(self, isolated_app_dir):
        config_path = isolated_app_dir / "config.json"
        config_path.write_text("{ not valid json !!", encoding="utf-8")

        loaded = load_config()

        # Returns a default Config (not an error)
        assert isinstance(loaded, Config)

        # Original file must be gone — moved to .corrupt-*
        assert not config_path.exists()

        # A .corrupt-* file must exist
        corrupt_files = list(isolated_app_dir.glob(".corrupt-*"))
        assert len(corrupt_files) == 1

    def test_corrupt_stats_is_quarantined(self, isolated_app_dir):
        stats_path = isolated_app_dir / "stats.json"
        stats_path.write_text("{bad", encoding="utf-8")

        loaded = load_stats()

        assert isinstance(loaded, Stats)
        assert not stats_path.exists()
        corrupt_files = list(isolated_app_dir.glob(".corrupt-*"))
        assert len(corrupt_files) == 1

    def test_corrupt_naming_includes_timestamp(self, isolated_app_dir):
        config_path = isolated_app_dir / "config.json"
        config_path.write_text("garbage", encoding="utf-8")

        before = int(time.time())
        load_config()
        after = int(time.time())

        corrupt_files = list(isolated_app_dir.glob(".corrupt-*"))
        assert len(corrupt_files) == 1
        name = corrupt_files[0].name
        # Format: .corrupt-{ts}-config.json  →  ['.corrupt', '{ts}', 'config.json']
        parts = name.split("-")
        ts = int(parts[1])
        assert before <= ts <= after + 1


# ── Atomic write — no .tmp left on success ────────────────────────────────────

class TestAtomicWrite:
    def test_no_tmp_file_after_successful_write(self, isolated_app_dir):
        cfg = Config()
        save_config(cfg)

        tmp_files = list(isolated_app_dir.glob("*.tmp"))
        assert tmp_files == [], f"Leftover .tmp files: {tmp_files}"

    def test_config_json_is_valid_json_after_write(self, isolated_app_dir):
        cfg = Config(followed_types=["coal"])
        save_config(cfg)

        config_path = isolated_app_dir / "config.json"
        assert config_path.exists()
        data = json.loads(config_path.read_text())
        assert data["followed_types"] == ["coal"]
