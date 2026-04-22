"""SQLite retrieval log backed by aiosqlite.

The database lives at ``{sync_root}/.gsqsync/store.db``.
All methods are idempotent and safe to call repeatedly.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import aiosqlite

VALID_STATES = frozenset({"pending", "partial", "complete", "error", "skipped"})

_DDL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;

CREATE TABLE IF NOT EXISTS resources (
    id              TEXT PRIMARY KEY,
    package_id      TEXT,
    group_name      TEXT,
    filename        TEXT,
    size            INTEGER,
    etag            TEXT,
    url             TEXT,
    last_modified   TEXT,
    state           TEXT NOT NULL DEFAULT 'skipped',
    bytes_written   INTEGER,
    fetched_at      TEXT,
    error_count     INTEGER NOT NULL DEFAULT 0,
    last_error      TEXT
);

CREATE TABLE IF NOT EXISTS packages (
    id                  TEXT PRIMARY KEY,
    group_name          TEXT,
    title               TEXT,
    metadata_modified   TEXT,
    bibtex_written      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS scan_log (
    ts          TEXT NOT NULL,
    group_name  TEXT NOT NULL,
    new         INTEGER NOT NULL DEFAULT 0,
    updated     INTEGER NOT NULL DEFAULT 0,
    removed     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS report_types (
    name         TEXT PRIMARY KEY,
    title        TEXT,
    count        INTEGER NOT NULL DEFAULT 0,
    uri          TEXT,
    facet_field  TEXT,   -- which CKAN facet/extra it came from
    last_seen    TEXT
);

CREATE INDEX IF NOT EXISTS idx_resources_state       ON resources (state);
CREATE INDEX IF NOT EXISTS idx_resources_group       ON resources (group_name);
CREATE INDEX IF NOT EXISTS idx_resources_pkg         ON resources (package_id);
CREATE INDEX IF NOT EXISTS idx_packages_group        ON packages (group_name);
CREATE INDEX IF NOT EXISTS idx_scan_log_group_ts     ON scan_log (group_name, ts);
"""


class Store:
    """Async SQLite wrapper for tracking sync state."""

    def __init__(self, sync_root: Path) -> None:
        db_dir = sync_root / ".gsqsync"
        db_dir.mkdir(parents=True, exist_ok=True)
        self._path = db_dir / "store.db"
        self._db: aiosqlite.Connection | None = None

    # ── lifecycle ─────────────────────────────────────────────────────────────

    async def init(self) -> None:
        """Open the connection and apply DDL (idempotent)."""
        self._db = await aiosqlite.connect(self._path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(_DDL)
        await self._ensure_report_type_columns()
        await self._db.commit()

    async def _ensure_report_type_columns(self) -> None:
        """Apply lightweight schema additions for existing stores."""
        rows: list[aiosqlite.Row]
        async with self._db.execute("PRAGMA table_info(report_types)") as cur:  # type: ignore[union-attr]
            rows = await cur.fetchall()
        columns = {row["name"] for row in rows}
        if "uri" not in columns:
            await self._db.execute("ALTER TABLE report_types ADD COLUMN uri TEXT")  # type: ignore[union-attr]

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    async def __aenter__(self) -> Store:
        await self.init()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    def _conn(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Store.init() must be called before use")
        return self._db

    # ── packages ──────────────────────────────────────────────────────────────

    async def upsert_package(self, pkg: dict[str, Any]) -> None:
        """Insert or update a package record."""
        await self._conn().execute(
            """
            INSERT INTO packages (id, group_name, title, metadata_modified)
            VALUES (:id, :group_name, :title, :metadata_modified)
            ON CONFLICT(id) DO UPDATE SET
                group_name        = excluded.group_name,
                title             = excluded.title,
                metadata_modified = excluded.metadata_modified
            """,
            {
                "id": pkg["id"],
                "group_name": pkg.get("group_name"),
                "title": pkg.get("title"),
                "metadata_modified": pkg.get("metadata_modified"),
            },
        )
        await self._conn().commit()

    async def mark_bibtex_written(self, package_id: str) -> None:
        await self._conn().execute(
            "UPDATE packages SET bibtex_written = 1 WHERE id = ?",
            (package_id,),
        )
        await self._conn().commit()

    # ── resources ─────────────────────────────────────────────────────────────

    async def upsert_resource(self, res: dict[str, Any]) -> None:
        """Insert or update a resource record without clobbering state."""
        await self._conn().execute(
            """
            INSERT INTO resources
                (id, package_id, group_name, filename, size, etag, url, last_modified, state)
            VALUES
                (:id, :package_id, :group_name, :filename, :size, :etag, :url, :last_modified, 'skipped')
            ON CONFLICT(id) DO UPDATE SET
                package_id    = excluded.package_id,
                group_name    = excluded.group_name,
                filename      = excluded.filename,
                size          = excluded.size,
                etag          = excluded.etag,
                url           = excluded.url,
                last_modified = excluded.last_modified
            """,
            {
                "id": res["id"],
                "package_id": res.get("package_id"),
                "group_name": res.get("group_name"),
                "filename": res.get("filename"),
                "size": res.get("size"),
                "etag": res.get("etag"),
                "url": res.get("url"),
                "last_modified": res.get("last_modified"),
            },
        )
        await self._conn().commit()

    async def mark_state(
        self,
        resource_id: str,
        state: str,
        *,
        bytes_written: int | None = None,
        fetched_at: str | None = None,
        error: str | None = None,
    ) -> None:
        """Update the state of a resource, optionally recording error info."""
        if state not in VALID_STATES:
            raise ValueError(f"Invalid state {state!r}. Must be one of {VALID_STATES}")

        sets = ["state = ?"]
        params: list[Any] = [state]

        if bytes_written is not None:
            sets.append("bytes_written = ?")
            params.append(bytes_written)
        if fetched_at is not None:
            sets.append("fetched_at = ?")
            params.append(fetched_at)
        if error is not None:
            sets.append("error_count = error_count + 1")
            sets.append("last_error = ?")
            params.append(error)

        params.append(resource_id)
        sql = f"UPDATE resources SET {', '.join(sets)} WHERE id = ?"
        await self._conn().execute(sql, params)
        await self._conn().commit()

    # ── queries ───────────────────────────────────────────────────────────────

    async def list_pending(
        self,
        group: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Return resources eligible for download."""
        base = (
            "SELECT * FROM resources WHERE state IN ('pending', 'partial', 'error', 'skipped')"
        )
        params: list[Any] = []

        if group:
            base += " AND group_name = ?"
            params.append(group)

        base += " ORDER BY size ASC LIMIT ?"
        params.append(limit)

        async with self._conn().execute(base, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def counts_by_state(
        self, group: str | None = None
    ) -> dict[str, int]:
        """Return ``{state: count}`` for all states."""
        sql = "SELECT state, COUNT(*) AS n FROM resources"
        params: list[Any] = []
        if group:
            sql += " WHERE group_name = ?"
            params.append(group)
        sql += " GROUP BY state"

        async with self._conn().execute(sql, params) as cur:
            rows = await cur.fetchall()
        return {r["state"]: r["n"] for r in rows}

    async def resource_count_for_group(self, group: str) -> int:
        async with self._conn().execute(
            "SELECT COUNT(*) AS n FROM resources WHERE group_name = ?", (group,)
        ) as cur:
            row = await cur.fetchone()
        return row["n"] if row else 0

    async def package_count_for_group(self, group: str) -> int:
        async with self._conn().execute(
            "SELECT COUNT(*) AS n FROM packages WHERE group_name = ?", (group,)
        ) as cur:
            row = await cur.fetchone()
        return row["n"] if row else 0

    async def total_bytes_pending(self, group: str | None = None) -> int:
        sql = (
            "SELECT COALESCE(SUM(size), 0) AS total FROM resources "
            "WHERE state IN ('pending', 'partial', 'error') AND size IS NOT NULL"
        )
        params: list[Any] = []
        if group:
            sql += " AND group_name = ?"
            params.append(group)
        async with self._conn().execute(sql, params) as cur:
            row = await cur.fetchone()
        return row["total"] if row else 0

    async def get_package(self, package_id: str) -> dict[str, Any] | None:
        async with self._conn().execute(
            "SELECT * FROM packages WHERE id = ?", (package_id,)
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def list_all_resources(self, group: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM resources"
        params: list[Any] = []
        if group:
            sql += " WHERE group_name = ?"
            params.append(group)
        async with self._conn().execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def list_all_packages(self, group: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM packages"
        params: list[Any] = []
        if group:
            sql += " WHERE group_name = ?"
            params.append(group)
        async with self._conn().execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def list_package_resources(self, package_id: str) -> list[dict[str, Any]]:
        async with self._conn().execute(
            "SELECT * FROM resources WHERE package_id = ? ORDER BY filename ASC",
            (package_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ── scan log ──────────────────────────────────────────────────────────────

    async def record_scan(
        self,
        group_name: str,
        ts: str,
        new: int,
        updated: int,
        removed: int,
    ) -> None:
        await self._conn().execute(
            "INSERT INTO scan_log (ts, group_name, new, updated, removed) VALUES (?, ?, ?, ?, ?)",
            (ts, group_name, new, updated, removed),
        )
        await self._conn().commit()

    async def get_last_scan(self, group: str) -> str | None:
        """Return the ISO timestamp of the most recent scan for *group*, or None."""
        async with self._conn().execute(
            "SELECT ts FROM scan_log WHERE group_name = ? ORDER BY ts DESC LIMIT 1",
            (group,),
        ) as cur:
            row = await cur.fetchone()
        return row["ts"] if row else None

    # ── report types (cached facet list) ──────────────────────────────────────

    async def list_report_types(self) -> list[dict[str, Any]]:
        """Return cached report types, ordered by count desc."""
        async with self._conn().execute(
            "SELECT * FROM report_types ORDER BY count DESC, name ASC"
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def list_group_rollups(self) -> dict[str, dict[str, Any]]:
        """Return local package/resource summary keyed by report type."""
        rollups: dict[str, dict[str, Any]] = {}

        async with self._conn().execute(
            """
            SELECT
                group_name,
                COUNT(DISTINCT package_id) AS packages,
                SUM(CASE WHEN state = 'complete' THEN 1 ELSE 0 END) AS complete_files,
                SUM(CASE WHEN state IN ('pending', 'partial', 'error') THEN 1 ELSE 0 END) AS pending_files,
                COUNT(*) AS total_files,
                SUM(COALESCE(size, 0)) AS remote_bytes,
                SUM(
                    CASE
                        WHEN state = 'complete' THEN COALESCE(bytes_written, size, 0)
                        ELSE COALESCE(bytes_written, 0)
                    END
                ) AS local_bytes
            FROM resources
            WHERE group_name IS NOT NULL AND group_name != ''
            GROUP BY group_name
            """
        ) as cur:
            for row in await cur.fetchall():
                rollups[row["group_name"]] = {
                    "packages": int(row["packages"] or 0),
                    "complete_files": int(row["complete_files"] or 0),
                    "pending_files": int(row["pending_files"] or 0),
                    "total_files": int(row["total_files"] or 0),
                    "remote_bytes": int(row["remote_bytes"] or 0),
                    "local_bytes": int(row["local_bytes"] or 0),
                    "last_scan": None,
                }

        async with self._conn().execute(
            """
            SELECT group_name, MAX(ts) AS last_scan
            FROM scan_log
            WHERE group_name IS NOT NULL AND group_name != ''
            GROUP BY group_name
            """
        ) as cur:
            for row in await cur.fetchall():
                bucket = rollups.setdefault(
                    row["group_name"],
                    {
                        "packages": 0,
                        "complete_files": 0,
                        "pending_files": 0,
                        "total_files": 0,
                        "remote_bytes": 0,
                        "local_bytes": 0,
                        "last_scan": None,
                    },
                )
                bucket["last_scan"] = row["last_scan"]

        return rollups

    async def get_group_rollup(self, group: str) -> dict[str, Any]:
        """Return the local package/resource summary for one report type."""
        async with self._conn().execute(
            """
            SELECT
                COUNT(DISTINCT package_id) AS packages,
                SUM(CASE WHEN state = 'complete' THEN 1 ELSE 0 END) AS complete_files,
                SUM(CASE WHEN state IN ('pending', 'partial', 'error') THEN 1 ELSE 0 END) AS pending_files,
                COUNT(*) AS total_files,
                SUM(COALESCE(size, 0)) AS remote_bytes,
                SUM(
                    CASE
                        WHEN state = 'complete' THEN COALESCE(bytes_written, size, 0)
                        ELSE COALESCE(bytes_written, 0)
                    END
                ) AS local_bytes
            FROM resources
            WHERE group_name = ?
            """,
            (group,),
        ) as cur:
            row = await cur.fetchone()
        async with self._conn().execute(
            "SELECT MAX(ts) AS last_scan FROM scan_log WHERE group_name = ?",
            (group,),
        ) as cur:
            last_scan_row = await cur.fetchone()
        return {
            "packages": int((row["packages"] if row else 0) or 0),
            "complete_files": int((row["complete_files"] if row else 0) or 0),
            "pending_files": int((row["pending_files"] if row else 0) or 0),
            "total_files": int((row["total_files"] if row else 0) or 0),
            "remote_bytes": int((row["remote_bytes"] if row else 0) or 0),
            "local_bytes": int((row["local_bytes"] if row else 0) or 0),
            "last_scan": last_scan_row["last_scan"] if last_scan_row else None,
        }

    async def list_package_rollups(
        self, group: str | None = None
    ) -> dict[str, dict[str, Any]]:
        """Return package/resource summary keyed by package id."""
        sql = """
            SELECT
                p.id AS package_id,
                p.group_name,
                p.title,
                p.metadata_modified,
                COUNT(r.id) AS total_files,
                SUM(CASE WHEN r.state = 'complete' THEN 1 ELSE 0 END) AS complete_files,
                SUM(CASE WHEN r.state IN ('pending', 'partial', 'error') THEN 1 ELSE 0 END) AS pending_files,
                SUM(COALESCE(r.size, 0)) AS remote_bytes,
                SUM(
                    CASE
                        WHEN r.state = 'complete' THEN COALESCE(r.bytes_written, r.size, 0)
                        ELSE COALESCE(r.bytes_written, 0)
                    END
                ) AS local_bytes
            FROM packages AS p
            LEFT JOIN resources AS r ON r.package_id = p.id
        """
        params: list[Any] = []
        if group:
            sql += " WHERE p.group_name = ?"
            params.append(group)
        sql += " GROUP BY p.id, p.group_name, p.title, p.metadata_modified"

        rollups: dict[str, dict[str, Any]] = {}
        async with self._conn().execute(sql, params) as cur:
            for row in await cur.fetchall():
                rollups[row["package_id"]] = {
                    "package_id": row["package_id"],
                    "group_name": row["group_name"],
                    "title": row["title"],
                    "metadata_modified": row["metadata_modified"],
                    "total_files": int(row["total_files"] or 0),
                    "complete_files": int(row["complete_files"] or 0),
                    "pending_files": int(row["pending_files"] or 0),
                    "remote_bytes": int(row["remote_bytes"] or 0),
                    "local_bytes": int(row["local_bytes"] or 0),
                }
        return rollups

    async def replace_report_types(
        self,
        types: list[dict[str, Any]],
        *,
        facet_field: str,
        now_iso: str,
    ) -> None:
        """Atomically replace the cached report-type list.

        *types* items must have keys: name, title, count.
        """
        db = self._conn()
        await db.execute("DELETE FROM report_types")
        for t in types:
            await db.execute(
                "INSERT OR REPLACE INTO report_types "
                "(name, title, count, uri, facet_field, last_seen) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    t["name"],
                    t.get("title") or t["name"],
                    int(t.get("count", 0)),
                    t.get("uri"),
                    facet_field,
                    now_iso,
                ),
            )
        await db.commit()

    async def search_packages(
        self,
        keyword: str,
        *,
        group: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Case-insensitive LIKE search over package title + id.

        Empty keyword returns recent packages. Scope with group= if set.
        """
        kw = f"%{keyword.strip()}%" if keyword.strip() else "%"
        sql = (
            "SELECT * FROM packages "
            "WHERE (title LIKE ? COLLATE NOCASE OR id LIKE ? COLLATE NOCASE)"
        )
        params: list[Any] = [kw, kw]
        if group:
            sql += " AND group_name = ?"
            params.append(group)
        sql += " ORDER BY metadata_modified DESC LIMIT ?"
        params.append(limit)
        async with self._conn().execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def search_resources(
        self,
        keyword: str,
        *,
        group: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Search resources by filename."""
        kw = f"%{keyword.strip()}%" if keyword.strip() else "%"
        sql = "SELECT * FROM resources WHERE filename LIKE ? COLLATE NOCASE"
        params: list[Any] = [kw]
        if group:
            sql += " AND group_name = ?"
            params.append(group)
        sql += " ORDER BY size DESC LIMIT ?"
        params.append(limit)
        async with self._conn().execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def list_scan_log(self, group: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM scan_log"
        params: list[Any] = []
        if group:
            sql += " WHERE group_name = ?"
            params.append(group)
        sql += " ORDER BY ts DESC"
        async with self._conn().execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]
