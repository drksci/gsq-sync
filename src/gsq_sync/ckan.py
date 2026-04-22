"""Thin async wrapper around the GSQ CKAN API.

All HTTP is done with httpx. The ALB requires a browser User-Agent — the
default Python UA is blocked.
"""

from __future__ import annotations

import urllib.parse
from typing import Any

import httpx

BASE_URL = "https://geoscience.data.qld.gov.au/api/action/"
S3_BASE = "https://gsq-prod-ckan-horizon-public.s3.ap-southeast-2.amazonaws.com/resources"

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122 Safari/537.36"
)

DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class CkanError(Exception):
    """Raised when the CKAN API returns success=false or a bad HTTP status."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class CkanClient:
    """Async CKAN API client.

    Use as an async context manager::

        async with CkanClient() as client:
            groups = await client.list_groups()
    """

    def __init__(
        self,
        base_url: str = BASE_URL,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
    ) -> None:
        self._base_url = base_url.rstrip("/") + "/"
        self._timeout = timeout
        self._http: httpx.AsyncClient | None = None

    # ── context manager ──────────────────────────────────────────────────────

    async def __aenter__(self) -> CkanClient:
        self._http = httpx.AsyncClient(
            headers={"User-Agent": BROWSER_UA},
            timeout=self._timeout,
            http2=True,
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    # ── internal ─────────────────────────────────────────────────────────────

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            raise RuntimeError("CkanClient must be used as an async context manager")
        return self._http

    async def _get(self, action: str, params: dict[str, Any] | None = None) -> Any:
        url = self._base_url + action
        response = await self._client().get(url, params=params)
        if response.status_code != 200:
            raise CkanError(
                f"HTTP {response.status_code} from {action}",
                status_code=response.status_code,
            )
        data = response.json()
        if not data.get("success"):
            err = data.get("error", {})
            raise CkanError(f"CKAN error on {action}: {err}")
        return data["result"]

    # ── public API ────────────────────────────────────────────────────────────

    async def list_groups(self) -> list[dict[str, Any]]:
        """Return all groups with name, title, and package_count."""
        return await self._get("group_list", {"all_fields": "true"})

    async def search_packages(
        self,
        group: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        start: int = 0,
        rows: int = 1000,
        q: str | None = None,
    ) -> dict[str, Any]:
        """Paginate package_search.

        Returns the raw result dict with keys ``count`` and ``results``.

        Args:
            group: CKAN group name to filter by.
            date_from: ISO date string (YYYY-MM-DD) for metadata_modified lower bound.
            date_to: ISO date string (YYYY-MM-DD) for metadata_modified upper bound.
            start: Offset for pagination.
            rows: Page size (max 1000).
            q: Solr full-text query (searches title, description, tags, extras).
        """
        params: dict[str, Any] = {
            "start": start,
            "rows": rows,
            "include_private": "false",
        }
        if q:
            params["q"] = q

        fq_parts: list[str] = []

        if group:
            fq_parts.append(f"groups:{group}")

        if date_from and date_to:
            fq_parts.append(
                f"metadata_modified:[{date_from}T00:00:00Z TO {date_to}T23:59:59Z]"
            )
        elif date_from:
            fq_parts.append(f"metadata_modified:[{date_from}T00:00:00Z TO *]")
        elif date_to:
            fq_parts.append(f"metadata_modified:[* TO {date_to}T23:59:59Z]")

        if fq_parts:
            params["fq"] = " AND ".join(fq_parts)

        return await self._get("package_search", params)

    async def get_package(self, id: str) -> dict[str, Any]:
        """Fetch a single package (dataset) by id or name."""
        return await self._get("package_show", {"id": id})


# ── helpers ───────────────────────────────────────────────────────────────────


def resource_to_s3_url(resource: dict[str, Any]) -> str:
    """Derive the direct S3 download URL for a resource.

    CKAN's ``/download/`` URLs are blocked by the ALB. The S3 pattern is::

        {S3_BASE}/{resource_id}/{filename}

    The filename is the last path component of ``resource['url']``.
    """
    resource_id: str = resource["id"]
    raw_url: str = resource.get("url", "")
    filename = raw_url.rstrip("/").rsplit("/", 1)[-1]
    if not filename:
        filename = resource_id
    # URL-encode only the filename portion (spaces → %20 etc.)
    filename = urllib.parse.quote(filename, safe=".-_~")
    return f"{S3_BASE}/{resource_id}/{filename}"
