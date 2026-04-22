"""Async tests for gsq_sync.store.Store."""

from __future__ import annotations

import pytest
import pytest_asyncio

from gsq_sync.store import Store


@pytest.fixture()
async def store(tmp_path):
    """Initialised Store backed by a tmp_path db; closed after test."""
    s = Store(tmp_path)
    await s.init()
    yield s
    await s.close()


# ── upsert_package ────────────────────────────────────────────────────────────

class TestUpsertPackage:
    async def test_insert_and_retrieve(self, store):
        pkg = {
            "id": "pkg-001",
            "group_name": "coal",
            "title": "Coal Report Alpha",
            "metadata_modified": "2024-01-01T00:00:00",
        }
        await store.upsert_package(pkg)
        row = await store.get_package("pkg-001")
        assert row is not None
        assert row["title"] == "Coal Report Alpha"

    async def test_update_preserves_id(self, store):
        pkg = {"id": "pkg-002", "group_name": "coal", "title": "Old Title", "metadata_modified": "2024-01-01"}
        await store.upsert_package(pkg)
        pkg["title"] = "New Title"
        await store.upsert_package(pkg)
        row = await store.get_package("pkg-002")
        assert row["title"] == "New Title"

    async def test_missing_optional_fields(self, store):
        await store.upsert_package({"id": "pkg-bare"})
        row = await store.get_package("pkg-bare")
        assert row is not None
        assert row["id"] == "pkg-bare"


# ── upsert_resource ───────────────────────────────────────────────────────────

class TestUpsertResource:
    async def test_insert_and_appears_pending(self, store):
        res = {
            "id": "res-001",
            "package_id": "pkg-001",
            "group_name": "coal",
            "filename": "report.pdf",
            "size": 1024,
            "etag": "abc123",
            "url": "https://s3.example.com/res-001/report.pdf",
            "last_modified": "2024-01-01",
        }
        await store.upsert_resource(res)
        pending = await store.list_pending()
        assert any(r["id"] == "res-001" for r in pending)

    async def test_upsert_does_not_reset_state(self, store):
        res = {"id": "res-002", "package_id": "pkg-001", "group_name": "coal",
               "filename": "f.pdf", "size": 500, "etag": None, "url": "http://x", "last_modified": None}
        await store.upsert_resource(res)
        await store.mark_state("res-002", "complete")
        # Upsert again (metadata update) — state should remain complete
        await store.upsert_resource(res)
        counts = await store.counts_by_state()
        assert counts.get("complete", 0) == 1
        assert counts.get("pending", 0) == 0


# ── mark_state ────────────────────────────────────────────────────────────────

class TestMarkState:
    async def test_mark_complete(self, store):
        res = {"id": "res-003", "package_id": "p", "group_name": "g",
               "filename": "x.pdf", "size": 100, "etag": None, "url": "u", "last_modified": None}
        await store.upsert_resource(res)
        await store.mark_state("res-003", "complete", bytes_written=100, fetched_at="2024-01-01T00:00:00")
        counts = await store.counts_by_state()
        assert counts.get("complete", 0) == 1

    async def test_mark_error_increments_count(self, store):
        res = {"id": "res-004", "package_id": "p", "group_name": "g",
               "filename": "x.pdf", "size": 100, "etag": None, "url": "u", "last_modified": None}
        await store.upsert_resource(res)
        await store.mark_state("res-004", "error", error="connection refused")
        await store.mark_state("res-004", "error", error="timeout")
        # error_count should be 2
        async with store._conn().execute(
            "SELECT error_count, last_error FROM resources WHERE id = ?", ("res-004",)
        ) as cur:
            row = await cur.fetchone()
        assert row["error_count"] == 2
        assert row["last_error"] == "timeout"

    async def test_invalid_state_raises(self, store):
        res = {"id": "res-005", "package_id": "p", "group_name": "g",
               "filename": "x.pdf", "size": 100, "etag": None, "url": "u", "last_modified": None}
        await store.upsert_resource(res)
        with pytest.raises(ValueError, match="Invalid state"):
            await store.mark_state("res-005", "bogus_state")


# ── list_pending ──────────────────────────────────────────────────────────────

class TestListPending:
    async def test_returns_pending_and_error(self, store):
        for i, state in enumerate(["pending", "partial", "error", "complete", "skipped"]):
            res = {"id": f"res-{state}", "package_id": "p", "group_name": "coal",
                   "filename": f"{state}.pdf", "size": (i + 1) * 100,
                   "etag": None, "url": "u", "last_modified": None}
            await store.upsert_resource(res)
            if state != "pending":
                await store.mark_state(f"res-{state}", state)

        pending = await store.list_pending()
        ids = {r["id"] for r in pending}
        assert "res-pending" in ids
        assert "res-partial" in ids
        assert "res-error" in ids
        assert "res-complete" not in ids
        assert "res-skipped" not in ids

    async def test_group_filter(self, store):
        for grp in ["coal", "petroleum"]:
            res = {"id": f"res-{grp}", "package_id": "p", "group_name": grp,
                   "filename": "f.pdf", "size": 100, "etag": None, "url": "u", "last_modified": None}
            await store.upsert_resource(res)

        pending = await store.list_pending(group="coal")
        assert all(r["group_name"] == "coal" for r in pending)


# ── counts_by_state ───────────────────────────────────────────────────────────

class TestCountsByState:
    async def test_empty_store(self, store):
        counts = await store.counts_by_state()
        assert counts == {}

    async def test_correct_counts(self, store):
        for i in range(3):
            res = {"id": f"r{i}", "package_id": "p", "group_name": "g",
                   "filename": "f.pdf", "size": 100, "etag": None, "url": "u", "last_modified": None}
            await store.upsert_resource(res)
        await store.mark_state("r1", "complete")
        await store.mark_state("r2", "error", error="oops")

        counts = await store.counts_by_state()
        assert counts["pending"] == 1
        assert counts["complete"] == 1
        assert counts["error"] == 1


# ── record_scan / get_last_scan ────────────────────────────────────────────────

class TestScanLog:
    async def test_record_and_retrieve(self, store):
        ts = "2024-06-01T12:00:00+00:00"
        await store.record_scan("coal", ts, new=5, updated=2, removed=0)
        last = await store.get_last_scan("coal")
        assert last == ts

    async def test_latest_scan_returned_when_multiple(self, store):
        await store.record_scan("coal", "2024-01-01T00:00:00+00:00", new=1, updated=0, removed=0)
        await store.record_scan("coal", "2024-06-01T00:00:00+00:00", new=3, updated=0, removed=0)
        last = await store.get_last_scan("coal")
        assert "2024-06-01" in last

    async def test_no_scan_returns_none(self, store):
        last = await store.get_last_scan("petroleum")
        assert last is None

    async def test_context_manager_protocol(self, tmp_path):
        async with Store(tmp_path / "cm-test") as s:
            await s.upsert_package({"id": "p1"})
            row = await s.get_package("p1")
        assert row is not None
