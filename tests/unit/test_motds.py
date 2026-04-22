"""Tests for gsq_sync.motds — MOTDS list and pick()."""

from __future__ import annotations

import pytest

from gsq_sync.motds import MOTDS, pick


class TestMotdsList:
    def test_at_least_365_entries(self):
        assert len(MOTDS) >= 365, f"Expected >=365 entries, got {len(MOTDS)}"

    def test_no_empty_entries(self):
        empties = [i for i, m in enumerate(MOTDS) if not m or not m.strip()]
        assert empties == [], f"Empty entries at indices: {empties}"

    def test_all_entries_are_strings(self):
        for i, m in enumerate(MOTDS):
            assert isinstance(m, str), f"Entry {i} is not a string: {m!r}"

    def test_no_duplicates(self):
        seen = {}
        for i, m in enumerate(MOTDS):
            if m in seen:
                pytest.fail(f"Duplicate at index {i} (first seen at {seen[m]}): {m!r}")
            seen[m] = i


class TestPick:
    def test_returns_string(self):
        result = pick()
        assert isinstance(result, str)
        assert len(result) > 0

    def test_deterministic_with_seed(self):
        a = pick(seed=42)
        b = pick(seed=42)
        assert a == b

    def test_different_seeds_differ(self):
        # With 365+ items it's astronomically unlikely seed 1 and 2 give same result
        results = {pick(seed=s) for s in range(10)}
        assert len(results) > 1

    def test_result_in_motds(self):
        result = pick(seed=7)
        assert result in MOTDS

    def test_no_seed_returns_from_motds(self):
        for _ in range(5):
            assert pick() in MOTDS
