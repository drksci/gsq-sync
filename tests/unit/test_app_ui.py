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
from gsq_sync.splash import SplashScreen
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

    async def list_recent_report_types(self, *, days: int = 7) -> list[dict[str, object]]:
        return list(self._report_types[:days])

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
async def test_scan_uses_report_type_uri_for_ckan_scope(tmp_path):
    store = Store(tmp_path)
    await store.init()

    class ScanClient:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        async def search_packages(self, **kwargs: object) -> dict[str, object]:
            self.calls.append(kwargs)
            return {"results": [], "count": 0}

    client = ScanClient()
    engine = SyncEngine(Config(sync_root=tmp_path, configured=True), store, client)  # type: ignore[arg-type]

    await engine.scan("coal", group_uri="https://example.test/report-type/coal")

    assert client.calls
    assert client.calls[0]["group"] == "coal"
    assert client.calls[0]["group_uri"] == "https://example.test/report-type/coal"
    await store.close()


@pytest.mark.asyncio
async def test_configured_app_lands_on_home_without_blocking_splash(tmp_path, monkeypatch):
    cfg = Config(sync_root=tmp_path, configured=True)
    _mute_ui_side_effects(monkeypatch)
    monkeypatch.setattr("gsq_sync.app.load_config", lambda: cfg)
    monkeypatch.setattr("gsq_sync.app.load_stats", lambda: Stats())
    monkeypatch.setattr("gsq_sync.app.CkanClient", lambda: StubClient(_report_types()))

    app = GsqSyncApp(show_splash=False)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()

        assert isinstance(app.screen, HomeScreen)
        assert app.screen.query_one("#types-table", DataTable).has_focus


@pytest.mark.asyncio
async def test_configured_app_defaults_to_locked_splash_before_home(tmp_path, monkeypatch):
    cfg = Config(sync_root=tmp_path, configured=True)
    _mute_ui_side_effects(monkeypatch)
    monkeypatch.setattr("gsq_sync.app.load_config", lambda: cfg)
    monkeypatch.setattr("gsq_sync.app.load_stats", lambda: Stats())
    monkeypatch.setattr("gsq_sync.app.CkanClient", lambda: StubClient(_report_types()))

    app = GsqSyncApp()

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()

        assert isinstance(app.screen, SplashScreen)

        await pilot.press("space")
        await pilot.pause()

        assert isinstance(app.screen, SplashScreen)
        assert app.screen._pending_close is True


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
async def test_preview_slash_filters_rows_in_place(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    _mute_ui_side_effects(monkeypatch)
    screen = PreviewBrowserScreen(
        sync_root=tmp_path,
        cfg=Config(sync_root=tmp_path, configured=True),
        store=store,
        client=StubClient(_report_types()),
        group="coal",
        group_title="Coal reports",
    )
    app = HomeHarness(screen)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        await pilot.pause()

        table = screen.query_one("#pb-table", DataTable)
        assert table.row_count == 2

        await pilot.press("/")
        await pilot.pause()

        field = screen.query_one("#pb-filter", Input)
        assert field.has_focus

        await pilot.press("b")
        await pilot.pause()

        assert table.row_count == 1
        assert screen._selected_package == "pkg-coal-b"

        await pilot.press("escape")
        await pilot.pause()

        assert table.row_count == 2
        assert table.has_focus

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

        await pilot.press("/")
        await pilot.pause()
        field = screen.query_one("#table-filter", Input)
        assert field.has_focus

        await pilot.press("p", "e", "t")
        await pilot.pause()

        table = screen.query_one("#types-table", DataTable)
        assert table.row_count == 1
        assert screen._selected_group == "petroleum"

        await pilot.press("escape")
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

    app = GsqSyncApp(show_splash=False)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        await pilot.press("d")
        await pilot.pause()

        assert isinstance(app.screen, DownloadsScreen)


@pytest.mark.asyncio
async def test_downloads_screen_space_and_x_control_live_download(tmp_path, monkeypatch):
    cfg = Config(sync_root=tmp_path, configured=True)
    _mute_ui_side_effects(monkeypatch)
    monkeypatch.setattr("gsq_sync.app.load_config", lambda: cfg)
    monkeypatch.setattr("gsq_sync.app.load_stats", lambda: Stats())
    monkeypatch.setattr("gsq_sync.app.CkanClient", lambda: StubClient(_report_types()))

    app = GsqSyncApp(show_splash=False)
    calls: list[str] = []

    async def pause_download() -> None:
        calls.append("pause")

    async def resume_download() -> None:
        calls.append("resume")

    def cancel_download() -> None:
        calls.append("cancel")

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        app.set_live_download(
            "coal",
            scope="coal",
            status="[#7aa2f7]coal-1.pdf · 50%[/]",
            progress=1,
            total=3,
            remote_bytes=300,
            local_bytes=100,
            pause_action=pause_download,
            resume_action=resume_download,
            cancel_action=cancel_download,
            paused=False,
        )

        await pilot.press("d")
        await pilot.pause()

        assert isinstance(app.screen, DownloadsScreen)

        await pilot.press("space")
        await pilot.pause()

        assert calls == ["pause"]
        assert app.live_downloads["coal"]["paused"] is True
        assert app.live_downloads["coal"]["status"] == "[#e0af68]paused[/]"

        await pilot.press("space")
        await pilot.pause()

        assert calls == ["pause", "resume"]
        assert app.live_downloads["coal"]["paused"] is False
        assert app.live_downloads["coal"]["status"] == "[#7aa2f7]resumed[/]"

        await pilot.press("x")
        await pilot.pause()

        assert calls == ["pause", "resume", "cancel"]
        assert app.live_downloads["coal"]["status"] == "[#f7768e]cancelling[/]"


@pytest.mark.asyncio
async def test_home_remains_responsive_during_background_metadata_refresh(tmp_path, monkeypatch):
    store = Store(tmp_path)
    await _seed_store(store)
    _mute_ui_side_effects(monkeypatch)
    monkeypatch.setattr("gsq_sync.app.CkanClient", lambda: StubClient(_report_types()))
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
        assert screen._selected_group == "coal"

        await pilot.press("down")
        await pilot.pause()

        assert screen._selected_group == "petroleum"
        assert screen.query_one("#types-table", DataTable).has_focus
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
    monkeypatch.setattr("gsq_sync.app.CkanClient", lambda: StubClient())

    screen = HomeScreen(cfg, Stats(), store, StubClient(await store.list_report_types()))
    app = HomeHarness(screen)

    class FakeEngine:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def scan(self, group: str, **_: object) -> ScanResult:
            assert group == "coal"
            return ScanResult(new=0, updated=2, removed=0)

    monkeypatch.setattr("gsq_sync.app.SyncEngine", FakeEngine)

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        played.clear()
        await screen.action_rescan()
        for _ in range(3):
            await pilot.pause()

        assert "error" not in played
        assert "scan_done" in played

    await store.close()
