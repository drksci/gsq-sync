"""Async orchestration engine — scan, plan, and run downloads."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from .ckan import CkanClient, resource_to_s3_url
from .config import Config
from .download import download, DownloadResult, NetworkError, HttpError, ChecksumMismatch
from .fsutil import sanitize_filename, handle_case_collision
from .store import Store

# ── event types ───────────────────────────────────────────────────────────────

EVENT_STARTED = "started"
EVENT_FILE_STARTED = "file_started"
EVENT_FILE_PROGRESS = "file_progress"
EVENT_FILE_COMPLETE = "file_complete"
EVENT_FILE_ERROR = "file_error"
EVENT_BATCH_COMPLETE = "batch_complete"
EVENT_PAUSED = "paused"
EVENT_RESUMED = "resumed"


@dataclass
class Event:
    kind: str
    payload: dict[str, Any] = field(default_factory=dict)


# ── result types ──────────────────────────────────────────────────────────────


@dataclass
class ScanResult:
    new: int = 0
    updated: int = 0
    removed: int = 0


@dataclass
class Plan:
    files: int = 0
    bytes: int = 0
    reports: int = 0


# ── engine ────────────────────────────────────────────────────────────────────


class SyncEngine:
    """Orchestrates scanning, planning, and running downloads.

    Args:
        config: Loaded :class:`~gsq_sync.config.Config` instance.
        store: Initialised :class:`~gsq_sync.store.Store` instance.
        client: Connected :class:`~gsq_sync.ckan.CkanClient` instance.
    """

    def __init__(self, config: Config, store: Store, client: CkanClient) -> None:
        self._config = config
        self._store = store
        self._client = client
        self._pause_event: asyncio.Event = asyncio.Event()
        self._pause_event.set()  # not paused initially

    # ── scan ──────────────────────────────────────────────────────────────────

    async def scan(
        self,
        group: str,
        *,
        group_uri: str | None = None,
        progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> ScanResult:
        """Paginate package_search filtered by metadata_modified since last scan.

        Upserts packages and resources to the store, records a scan_log entry.
        """
        last_scan = await self._store.get_last_scan(group)
        result = ScanResult()
        start = 0
        rows = 1000

        while True:
            page = await self._client.search_packages(
                group=group,
                group_uri=group_uri,
                date_from=last_scan[:10] if last_scan else None,
                start=start,
                rows=rows,
            )
            packages: list[dict[str, Any]] = page.get("results", [])
            if not packages:
                break

            if progress is not None:
                progress(
                    {
                        "kind": "page",
                        "group": group,
                        "start": start,
                        "count": page.get("count", 0),
                        "seen": start,
                        "page_size": len(packages),
                    }
                )

            for offset, pkg in enumerate(packages, start=1):
                existing = await self._store.get_package(pkg["id"])
                await self._store.upsert_package(
                    {
                        "id": pkg["id"],
                        "group_name": group,
                        "title": pkg.get("title"),
                        "metadata_modified": pkg.get("metadata_modified"),
                    }
                )

                if existing is None:
                    result.new += 1
                elif existing.get("metadata_modified") != pkg.get("metadata_modified"):
                    result.updated += 1

                for res in pkg.get("resources", []):
                    # Extract filename from URL and sanitize for cross-platform safety
                    raw_filename = res.get("url", "").rstrip("/").rsplit("/", 1)[-1]
                    safe_filename = sanitize_filename(raw_filename) if raw_filename else res["id"]

                    await self._store.upsert_resource(
                        {
                            "id": res["id"],
                            "package_id": pkg["id"],
                            "group_name": group,
                            "filename": safe_filename,
                            "size": res.get("size"),
                            "etag": None,
                            "url": resource_to_s3_url(res),
                            "last_modified": res.get("last_modified"),
                        }
                    )
                await asyncio.sleep(0)

            start += len(packages)
            if start >= page.get("count", 0):
                break

        ts = datetime.now(timezone.utc).isoformat()
        await self._store.record_scan(
            group_name=group,
            ts=ts,
            new=result.new,
            updated=result.updated,
            removed=result.removed,
        )
        return result

    # ── plan ──────────────────────────────────────────────────────────────────

    async def plan(self, group: str, filters: dict[str, Any]) -> Plan:
        """Return what would be downloaded given *filters* — no side effects."""
        pending = await self._store.list_pending(group=group, limit=100_000)
        # Apply any caller-supplied filter predicates (placeholder for extension).
        filtered = _apply_filters(pending, filters)
        total_bytes = sum(r.get("size") or 0 for r in filtered)
        report_count = await self._store.package_count_for_group(group)
        return Plan(files=len(filtered), bytes=total_bytes, reports=report_count)

    # ── run ───────────────────────────────────────────────────────────────────

    async def run(
        self,
        group: str,
        filters: dict[str, Any],
        on_event: Callable[[Event], None],
    ) -> None:
        """Download all pending resources for *group* with a concurrency pool.

        Layout on disk: ``{sync_root}/{group_name}/{package_id}/{filename}``.
        """
        on_event(Event(EVENT_STARTED))
        pending = await self._store.list_pending(group=group, limit=100_000)
        pending = _apply_filters(pending, filters)

        sem = asyncio.Semaphore(self._config.concurrency)
        completed = 0

        async def worker(res: dict[str, Any]) -> None:
            nonlocal completed
            await self._pause_event.wait()
            async with sem:
                await self._pause_event.wait()
                resource_id: str = res["id"]
                filename: str = res.get("filename") or resource_id
                size: int | None = res.get("size")
                url: str = res["url"]
                dest = (
                    self._config.sync_root
                    / group
                    / (res.get("package_id") or "unknown")
                    / filename
                )
                # Handle case-insensitive filesystem collisions
                dest = handle_case_collision(dest)

                on_event(Event(EVENT_FILE_STARTED, {"name": filename, "size": size}))
                await self._store.mark_state(resource_id, "partial")

                def on_progress(done: int, total: int) -> None:
                    on_event(
                        Event(
                            EVENT_FILE_PROGRESS,
                            {"name": filename, "done": done, "total": total},
                        )
                    )

                try:
                    dr: DownloadResult = await download(
                        url=url,
                        dest=dest,
                        expected_size=size,
                        expected_etag=res.get("etag"),
                        on_progress=on_progress,
                    )
                    fetched_at = datetime.now(timezone.utc).isoformat()
                    await self._store.mark_state(
                        resource_id,
                        "complete",
                        bytes_written=dr.bytes_written,
                        fetched_at=fetched_at,
                    )
                    completed += 1
                    on_event(
                        Event(EVENT_FILE_COMPLETE, {"name": filename, "bytes": dr.bytes_written})
                    )
                except (NetworkError, HttpError, ChecksumMismatch, OSError) as exc:
                    await self._store.mark_state(
                        resource_id, "error", error=str(exc)
                    )
                    on_event(Event(EVENT_FILE_ERROR, {"name": filename, "err": str(exc)}))

        tasks = [asyncio.create_task(worker(r)) for r in pending]
        await asyncio.gather(*tasks)
        on_event(Event(EVENT_BATCH_COMPLETE, {"count": completed}))

    # ── pause / resume ────────────────────────────────────────────────────────

    async def pause(self) -> None:
        self._pause_event.clear()

    async def resume(self) -> None:
        self._pause_event.set()


# ── helpers ───────────────────────────────────────────────────────────────────


def _apply_filters(
    resources: list[dict[str, Any]], filters: dict[str, Any]
) -> list[dict[str, Any]]:
    """Apply simple equality/range filters to a resource list.

    Supported keys:
    - ``min_size`` / ``max_size``: integer byte bounds on ``size``.
    - ``filename_contains``: case-insensitive substring match on ``filename``.
    - ``package_id`` / ``package_ids``: restrict to one or more package ids.
    - ``state``: exact match (or list) on ``state``.
    """
    result = resources
    if not filters:
        return result

    min_size: int | None = filters.get("min_size")
    max_size: int | None = filters.get("max_size")
    name_contains: str | None = filters.get("filename_contains")
    package_id: str | None = filters.get("package_id")
    package_ids: list[str] | None = filters.get("package_ids")
    state_filter: str | list[str] | None = filters.get("state")

    if isinstance(state_filter, str):
        state_filter = [state_filter]
    if package_id:
        package_ids = [package_id]
    package_ids_set = set(package_ids or [])

    filtered: list[dict[str, Any]] = []
    for r in result:
        size = r.get("size") or 0
        if min_size is not None and size < min_size:
            continue
        if max_size is not None and size > max_size:
            continue
        if name_contains and name_contains.lower() not in (r.get("filename") or "").lower():
            continue
        if package_ids_set and (r.get("package_id") or "") not in package_ids_set:
            continue
        if state_filter and r.get("state") not in state_filter:
            continue
        filtered.append(r)

    return filtered
