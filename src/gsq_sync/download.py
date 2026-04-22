"""Async streaming downloader with resume, ETag verification, and retry."""

from __future__ import annotations

import asyncio
import hashlib
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from . import logger as _logger

log = _logger.get("download")

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122 Safari/537.36"
)

CHUNK_SIZE = 256 * 1024  # 256 KB
MAX_RETRIES = 3
BACKOFF_BASE = 2.0  # seconds


# ── result / exceptions ───────────────────────────────────────────────────────


@dataclass
class DownloadResult:
    bytes_written: int
    etag: str | None
    elapsed_s: float
    resumed: bool


class NetworkError(Exception):
    """Transient connectivity failure — safe to retry."""


class ChecksumMismatch(Exception):
    """ETag / checksum did not match the expected value."""

    def __init__(self, expected: str, actual: str) -> None:
        super().__init__(f"ETag mismatch: expected {expected!r}, got {actual!r}")
        self.expected = expected
        self.actual = actual


class HttpError(Exception):
    """Non-transient HTTP error (4xx, or repeated 5xx)."""

    def __init__(self, status: int, detail: str = "") -> None:
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


# ── internals ────────────────────────────────────────────────────────────────


def _is_transient(exc: Exception) -> bool:
    """True for errors that warrant an automatic retry."""
    if isinstance(exc, NetworkError):
        return True
    if isinstance(exc, HttpError) and exc.status >= 500:
        return True
    if isinstance(exc, (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError)):
        return True
    return False


def _etag_matches(expected: str, actual: str) -> bool:
    # Strip surrounding quotes and W/ weak prefix before comparing.
    def clean(e: str) -> str:
        return e.strip().lstrip("W/").strip('"')

    return clean(expected) == clean(actual)


# ── public API ────────────────────────────────────────────────────────────────


async def download(
    url: str,
    dest: Path,
    expected_size: int | None = None,
    expected_etag: str | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> DownloadResult:
    """Download *url* to *dest* with resume, ETag check, and retry.

    Args:
        url: Direct download URL (S3 or other).
        dest: Final destination path. A ``.part`` sibling is used during transfer.
        expected_size: Content-Length hint used for progress reporting.
        expected_etag: S3 ETag to verify after download. Skipped if ``None``.
        on_progress: ``(bytes_done, total_bytes)`` callback; total may be 0 if
            unknown. Called after each chunk.

    Returns:
        :class:`DownloadResult`.

    Raises:
        :class:`NetworkError`: Transient failure after exhausting retries.
        :class:`ChecksumMismatch`: ETag did not match.
        :class:`HttpError`: Non-retriable HTTP error.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    last_exc: Exception | None = None

    for attempt in range(MAX_RETRIES):
        if attempt > 0:
            delay = BACKOFF_BASE ** attempt
            await asyncio.sleep(delay)

        try:
            result = await _attempt_download(
                url=url,
                dest=dest,
                part=part,
                expected_size=expected_size,
                expected_etag=expected_etag,
                on_progress=on_progress,
            )
            return result
        except Exception as exc:
            last_exc = exc
            if not _is_transient(exc) or attempt == MAX_RETRIES - 1:
                raise
            # loop → retry

    # Should be unreachable, but keeps the type checker happy.
    raise last_exc  # type: ignore[misc]


async def _attempt_download(
    url: str,
    dest: Path,
    part: Path,
    expected_size: int | None,
    expected_etag: str | None,
    on_progress: Callable[[int, int], None] | None,
) -> DownloadResult:
    from . import fsutil

    existing_bytes = part.stat().st_size if part.exists() else 0
    resumed = existing_bytes > 0

    headers: dict[str, str] = {"User-Agent": BROWSER_UA}
    if resumed:
        headers["Range"] = f"bytes={existing_bytes}-"

    start_time = time.monotonic()
    hasher = hashlib.md5()

    # Warn about long paths on Windows
    if sys.platform.startswith("win") and fsutil.detect_long_path(dest):
        log.warning("Long path detected (%d chars): %s", len(str(dest)), dest)

    async with httpx.AsyncClient(
        headers=headers,
        timeout=httpx.Timeout(60.0, connect=10.0),
        follow_redirects=True,
    ) as client:
        try:
            async with client.stream("GET", url) as response:
                status = response.status_code

                if status == 416:
                    # Server says range not satisfiable → file already complete.
                    part.unlink(missing_ok=True)
                    if dest.exists():
                        elapsed = time.monotonic() - start_time
                        size = dest.stat().st_size
                        return DownloadResult(
                            bytes_written=0,
                            etag=expected_etag,
                            elapsed_s=elapsed,
                            resumed=True,
                        )

                if status not in (200, 206):
                    detail = await response.aread()
                    raise HttpError(status, detail[:200].decode(errors="replace"))

                # If server ignored Range and sent 200, start fresh.
                if status == 200 and resumed:
                    existing_bytes = 0
                    resumed = False
                    part.unlink(missing_ok=True)

                total = int(response.headers.get("content-length", 0)) + existing_bytes
                if expected_size and not total:
                    total = expected_size

                server_etag: str | None = response.headers.get("etag")
                bytes_written = existing_bytes

                mode = "ab" if resumed else "wb"
                # Use long-path prefix on Windows if needed
                part_path_str = str(fsutil.add_long_path_prefix(part))
                with open(part_path_str, mode) as fh:
                    async for chunk in response.aiter_bytes(chunk_size=CHUNK_SIZE):
                        fh.write(chunk)
                        hasher.update(chunk)
                        bytes_written += len(chunk)
                        if on_progress:
                            on_progress(bytes_written, total or 0)

        except (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError) as exc:
            raise NetworkError(str(exc)) from exc

    elapsed = time.monotonic() - start_time

    # ETag verification (only meaningful for non-multipart S3 uploads).
    if expected_etag and server_etag:
        if not _etag_matches(expected_etag, server_etag):
            part.unlink(missing_ok=True)
            raise ChecksumMismatch(expected_etag, server_etag)

    # Atomic rename: on Windows, ensure destination is closed first.
    # The part file is already closed by context manager exit.
    try:
        # On Windows, os.replace fails if dest is open; this is safe post-close.
        os.replace(str(fsutil.add_long_path_prefix(part)),
                   str(fsutil.add_long_path_prefix(dest)))
    except FileExistsError:
        # Destination already exists (race condition?); try replace() as fallback.
        part.replace(dest)

    return DownloadResult(
        bytes_written=bytes_written - existing_bytes,
        etag=server_etag,
        elapsed_s=elapsed,
        resumed=resumed,
    )
