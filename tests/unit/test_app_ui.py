from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from textual.app import App
from textual.widgets import DataTable, Input, Static

from gsq_sync.app import (
    ActivityLine,
    DownloadsScreen,
    GsqSyncApp,
    HomeScreen,
    PreviewBrowserScreen,
    TitleBar,
)
from gsq_sync.config import Config, Stats
from gsq_sync.palette import THEME
from gsq_sync.store import Store
from gsq_sync.sync import ScanResult, SyncEngine


class StubClient:
    def __init__(self, report_types: list[dict[str, object]] | None = None) -> None:
        self._report_types = report_types or []

    async def __aenter__(self) -> StubClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def list_report_types(self) -> list[dict[str, object]]:
        return list(self._report_types)

    async def search_packages(self, **_: object) -> dict[str, object]:
        return {"results": []}


class SlowStubClient(StubClient):
    def __init__(
        self,
        report_types: list[dict[str, object]] | None = None,
        *,
        started: asyncio.Event | None = None,
        release: asyncio.Event | None = None,
    ) -> None:
        super().__init__(report_types)
        self._started = started or asyncio.Event()
        self._release = release or asyncio.Event()

    async def list_report_types(self) -> list[dict[str, object]]:
        self._started.set()
        await self._release.wait()
        return await super().list_report_types()


class HomeHarness(App[None]):
    def __init__(self, screen: HomeScreen) -> None:
        super().__init__()
        self._screen = screen

    def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = "tokyo-night-black"
        self.push_screen(self._screen)


async def _seed_store(store: Store) -> None:
    await store.init()
    await store.replace_report_types(
        [
            {"name": "coal", "title": "Coal reports", "count": 12},
            {"name": "petroleum", "title": "Petroleum reports", "count": 7},
        ],
        facet_field="georesource_report_type",
        now_iso="2026-04-22T12:00:00+00:00",
    )

    await store.upsert_package(
        {
            "id": "pkg-coal-a",
            "group_name": "coal",
            "title": "Coal package A",
            "metadata_modified": "2026-04-22T10:00:00+00:00",
        }
    )
    await store.upsert_package(
        {
            "id": "pkg-coal-b",
            "group_name": "coal",
            "title": "Coal package B",
            "metadata_modified": "2026-04-22T11:00:00+00:00",
        }
    )
    await store.upsert_resource(
        {
            "id": "res-coal-1",
            "package_id": "pkg-coal-a",
            "group_name": "coal",
            "filename": "coal-1.pdf",
            "size": 100,
            "etag": None,
            "url": "https://example.test/coal-1.pdf",
            "last_modified": "2026-04-22T10:00:00+00:00",
        }
    )
    await store.upsert_resource(
        {
            "id": "res-coal-2",
            "package_id": "pkg-coal-b",
            "group_name": "coal",
            "filename": "coal-2.pdf",
            "size": 200,
            "etag": None,
            "url": "https://example.test/coal-2.pdf",
            "last_modified": "2026-04-22T11:00:00+00:00",
        }
    )
    await store.mark_state("res-coal-1", "complete", bytes_written=100)
    await store.record_scan(
        "coal",
        "2026-04-22T12:30:00+00:00",
        new=1,
        updated=0,
        removed=0,
    )


def _report_types() -> list[dict[str, object]]:
    return [
        {"name": "coal", "title": "Coal reports", "count": 12},
        {"name": "petroleum", "title": "Petroleum reports", "count": 7},
    ]


def _mute_ui_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gsq_sync.app.sounds.play", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("gsq_sync.app.save_config", lambda *_args, **_kwargs: None)


def _make_preview_file(sync_root: Path) -> None:
    report_dir = sync_root / "coal" / "pkg-coal-a"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "summary.md").write_text("# Coal package A\n\nSynced preview file.\n", encoding="utf-8")


@pytest.mark.asyncio
async def test_plan_counts_packages_not_files(tmp_path):
    store = Store(tmp_path)
    await store.init()
    await store.upsert_package(
        {
            "id": "pkg-a",
            "group_name": "coal",
            "title": "Package A",
            "metadata_modified": "2026-04-22T10:00:00+00:00",
        }
    )
    await store.upsert_package(
        {
            "id": "pkg-b",
            "group_name": "coal",
            "title": "Package B",
            "metadata_modified": "2026-04-22T11:00:00+00:00",
        }
    )
    for index, package_id in enumerate(("pkg-a", "pkg-a", "pkg-b"), start=1):
        await store.upsert_resource(
            {
                "id": f"res-{index}",
                "package_id": package_id,
                "group_name": "coal",
                "filename": f"file-{index}.pdf",
                "size": index * 100,
                "etag": None,
                "url": f"https://example.test/file-{index}.pdf",
                "last_modified": "2026-04-22T11:00:00+00:00",
            }
        )

    engine = SyncEngine(Config(sync_root=tmp_path, configured=True), store, StubClient())
    plan = await engine.plan("coal", {})

    assert plan.files == 3
    assert plan.reports == 2
    await store.close()


@pytest.mark.asyncio
async def test_configured_app_lands_on_home_without_blocking_splash(tmp_path, monkeypatch):
    cfg = Config(sync_root=tmp_path, configured=True)
    _mute_ui_side_effects(monkeypatch)
    monkeypatch.setattr("gsq_sync.app.load_config", lambda: cfg)
    monkeypatch.setattr("gsq_sync.app.load_stats", lambda: Stats())
    monkeypatch.setattr("gsq_sync.app.CkanClient", lambda: StubClient(_report_types()))

    app = GsqSyncApp()

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()

        assert isinstance(app.screen, HomeScreen)
        assert app.screen.query_one("#types-table", DataTable).has_focus


@pytest.mark.asyncio
async def test_home_screen_is_keyboard_responsive_on_mount(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    _mute_ui_side_effects(monkeypatch)
    screen = HomeScreen(Config(sync_root=tmp_path, configured=True), Stats(), store, StubClient(_report_types()))
    app = HomeHarness(screen)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        assert screen._selected_group == "coal"

        await pilot.press("down")
        await pilot.pause()

        assert screen._selected_group == "petroleum"
        assert screen.query_one("#types-table", DataTable).has_focus

    await store.close()


@pytest.mark.asyncio
async def test_space_toggles_follow_for_selected_type(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    _mute_ui_side_effects(monkeypatch)
    screen = HomeScreen(Config(sync_root=tmp_path, configured=True), Stats(), store, StubClient(_report_types()))
    app = HomeHarness(screen)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()

        await pilot.press("space")
        await pilot.pause()
        assert screen.cfg.followed_types == ["coal"]

        await pilot.press("space")
        await pilot.pause()
        assert screen.cfg.followed_types == []

    await store.close()


@pytest.mark.asyncio
async def test_right_opens_report_type_preview_screen(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    _make_preview_file(tmp_path)
    _mute_ui_side_effects(monkeypatch)
    screen = HomeScreen(Config(sync_root=tmp_path, configured=True), Stats(), store, StubClient(_report_types()))
    app = HomeHarness(screen)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()

        await pilot.press("right")
        await pilot.pause()
        await pilot.pause()

        assert isinstance(app.screen, PreviewBrowserScreen)
        assert app.screen.query_one("#pb-summary", Static).render() is not None

    await store.close()


@pytest.mark.asyncio
async def test_enter_starts_download_worker_from_home(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    _mute_ui_side_effects(monkeypatch)
    screen = HomeScreen(Config(sync_root=tmp_path, configured=True), Stats(), store, StubClient(_report_types()))
    app = HomeHarness(screen)

    started = asyncio.Event()

    async def fake_run(group: str) -> None:
        assert group == "coal"
        started.set()

    monkeypatch.setattr(screen, "_run", fake_run)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()

        await pilot.press("enter")
        await pilot.pause()
        await asyncio.wait_for(started.wait(), timeout=1)

        assert screen._active_task is not None

    await store.close()


@pytest.mark.asyncio
async def test_slash_filters_and_escape_clears_home_table(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    _mute_ui_side_effects(monkeypatch)
    screen = HomeScreen(Config(sync_root=tmp_path, configured=True), Stats(), store, StubClient(_report_types()))
    app = HomeHarness(screen)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()

        screen.action_search()
        await pilot.pause()
        field = screen.query_one("#table-filter", Input)
        field.value = "pet"
        screen._filter_query = field.value
        screen._render_types(screen._raw_types())
        await pilot.pause()

        table = screen.query_one("#types-table", DataTable)
        assert table.row_count == 1
        assert screen._selected_group == "petroleum"

        screen.action_clear_filter()
        await pilot.pause()

        assert table.row_count == 2
        assert table.has_focus

    await store.close()


@pytest.mark.asyncio
async def test_downloads_screen_opens_from_global_binding(tmp_path, monkeypatch):
    cfg = Config(sync_root=tmp_path, configured=True)
    _mute_ui_side_effects(monkeypatch)
    monkeypatch.setattr("gsq_sync.app.load_config", lambda: cfg)
    monkeypatch.setattr("gsq_sync.app.load_stats", lambda: Stats())
    monkeypatch.setattr("gsq_sync.app.CkanClient", lambda: StubClient(_report_types()))

    app = GsqSyncApp()

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        await pilot.press("d")
        await pilot.pause()

        assert isinstance(app.screen, DownloadsScreen)


@pytest.mark.asyncio
async def test_startup_status_surfaces_render_during_background_refresh(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    _mute_ui_side_effects(monkeypatch)
    refresh_started = asyncio.Event()
    release_refresh = asyncio.Event()
    client = SlowStubClient(
        _report_types(),
        started=refresh_started,
        release=release_refresh,
    )
    screen = HomeScreen(Config(sync_root=tmp_path, configured=True), Stats(), store, client)
    app = HomeHarness(screen)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        await asyncio.wait_for(refresh_started.wait(), timeout=1)
        await pilot.pause()

        titlebar = screen.query_one("#titlebar", TitleBar)
        activity = screen.query_one("#activity", ActivityLine)
        catalogue_card = screen.query_one("#catalogue-card", Static)
        detail_card = screen.query_one("#detail-card", Static)

        assert "refresh-types" in titlebar.tasks
        assert isinstance(titlebar.render(), str)
        assert activity.message
        assert isinstance(activity.render(), str)
        assert catalogue_card.render() is not None
        assert detail_card.render() is not None

        release_refresh.set()
        await pilot.pause()
        await pilot.pause()

    await store.close()


@pytest.mark.asyncio
async def test_rescan_success_does_not_play_error_sound(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    cfg = replace(Config(sync_root=tmp_path, configured=True), followed_types=["coal"])
    played: list[str] = []
    monkeypatch.setattr("gsq_sync.app.sounds.play", lambda event: played.append(event))

    screen = HomeScreen(cfg, Stats(), store, StubClient(await store.list_report_types()))
    app = HomeHarness(screen)

    class FakeEngine:
        async def scan(self, group: str) -> ScanResult:
            assert group == "coal"
            return ScanResult(new=0, updated=2, removed=0)

    screen.engine = FakeEngine()  # type: ignore[assignment]

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        played.clear()
        await screen.action_rescan()
        await pilot.pause()

        assert "error" not in played
        assert "scan_done" in played

    await store.close()
