from __future__ import annotations

import pytest

from gsq_sync.ckan import CkanClient, REPORT_TYPE_FIELD


class CaptureClient(CkanClient):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, dict[str, str] | None]] = []

    async def _get(self, action: str, params=None):  # type: ignore[override]
        self.calls.append((action, params))
        return {"count": 0, "results": []}


@pytest.mark.asyncio
async def test_search_packages_prefers_exact_report_type_uri() -> None:
    client = CaptureClient()

    await client.search_packages(
        group="coal",
        group_uri="https://example.test/report-type/coal",
        q="basin",
    )

    action, params = client.calls[0]
    assert action == "package_search"
    assert params is not None
    assert params["q"] == "basin"
    assert params["fq"] == f'{REPORT_TYPE_FIELD}:"https\\:\\/\\/example.test\\/report\\-type\\/coal"'


@pytest.mark.asyncio
async def test_search_packages_falls_back_to_slug_match() -> None:
    client = CaptureClient()

    await client.search_packages(group="coal")

    _, params = client.calls[0]
    assert params is not None
    assert params["fq"] == f'({REPORT_TYPE_FIELD}:"coal" OR {REPORT_TYPE_FIELD}:*coal)'
