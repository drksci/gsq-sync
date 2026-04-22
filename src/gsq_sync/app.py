"""Textual TUI — homepage, preflight gate, live sync progress."""

from __future__ import annotations

import asyncio
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.reactive import reactive
from textual.screen import ModalScreen, Screen
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    Markdown,
    ProgressBar,
    RichLog,
    Select,
    Static,
)

from . import format as fmt
from . import logger as _logger
from . import motds, preview, sounds, voice
from .ckan import CkanClient
from .config import Config, Stats, load_config, load_stats, save_config, save_stats
from .search_screen import SearchHit, SearchScreen
from .setup_screen import SetupScreen
from .splash import SplashScreen
from .store import Store
from .sync import Event, SyncEngine


class PreviewScreen(Screen):
    """Full-screen preview of a downloaded file. Pushed from HomeScreen on Enter."""
    BINDINGS = [
        Binding("escape", "app.pop_screen", "back"),
        Binding("q", "app.pop_screen", "back"),
    ]
    DEFAULT_CSS = """
    PreviewScreen { background: #eff1f5; }
    #title-bar { background: #1e66f5; color: #eff1f5; padding: 0 1; text-style: bold; height: 1; }
    #preview-body { padding: 1 2; }
    """

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path

    def compose(self) -> ComposeResult:
        yield Static(f"  {self.path.name}    [dim](esc to close)[/]", id="title-bar")
        yield Markdown(preview.render(self.path), id="preview-body")
        yield Footer()


class PreflightModal(ModalScreen[Path | None]):
    """Returns the confirmed target path, or None if cancelled."""
    DEFAULT_CSS = """
    PreflightModal { align: center middle; background: rgba(0,0,0,0.7); }
    #box { width: 78; padding: 1 2; background: #eff1f5; border: tall #1e66f5; }
    #title { text-style: bold; color: #1e66f5; padding-bottom: 1; }
    #body { padding: 1 0; }
    .row { padding: 0 1; }
    .warn { color: #d20f39; text-style: bold; }
    .ok { color: #40a02b; }
    #path-input { margin: 0 1; }
    #actions { padding-top: 1; }
    """

    def __init__(self, plan_data: dict, default_path: Path) -> None:
        super().__init__()
        self.plan = plan_data
        self.default_path = default_path

    def compose(self) -> ComposeResult:
        p = self.plan
        need = p["bytes"]

        with Container(id="box"):
            yield Label(voice.say("title", "preflight"), id="title")
            with Vertical(id="body"):
                yield Label(f"  Reports  {fmt.count(p['reports'])}", classes="row")
                yield Label(f"  Files    {fmt.count(p['files'])}", classes="row")
                yield Label(f"  Size     {fmt.bytes_(need)}", classes="row")
                yield Label(f"  ETA      {fmt.duration(p['bytes'] / (80 * 1024 * 1024))}  @80 MB/s", classes="row")
                yield Label("", classes="row")
                yield Label("Target folder (override OK):", classes="row")
            yield Input(value=str(self.default_path), id="path-input")
            yield Static("", id="disk-line")
            with Horizontal(id="actions"):
                yield Button(voice.say("button", "cancel"), id="cancel", variant="default")
                yield Button(voice.say("button", "confirm"), id="proceed", variant="primary")

    def on_mount(self) -> None:
        sounds.play("confirm_open")
        self._refresh_disk(self.default_path)

    def on_input_changed(self, event: Input.Changed) -> None:
        self._refresh_disk(Path(event.value).expanduser())

    def _refresh_disk(self, path: Path) -> None:
        line = self.query_one("#disk-line", Static)
        try:
            existing = path
            while not existing.exists() and existing != existing.parent:
                existing = existing.parent
            free = shutil.disk_usage(existing).free
        except Exception as e:
            line.update(f"[#d20f39]  ✗ can't check disk: {e}[/]")
            return
        need = self.plan["bytes"]
        ok = free >= int(need * 1.1)
        short = max(0, need - free)
        msg = f"  Free     {fmt.bytes_(free)}"
        if ok:
            line.update(f"[#40a02b]{msg}  ✓[/]")
        else:
            line.update(f"[#d20f39]{msg}  ⚠ short by {fmt.bytes_(short)}[/]")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        sounds.play("click")
        if event.button.id == "proceed":
            path = Path(self.query_one("#path-input", Input).value).expanduser()
            try:
                path.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                self.query_one("#disk-line", Static).update(f"[#d20f39]  can't create: {e}[/]")
                return
            self.dismiss(path)
        else:
            self.dismiss(None)


class StatsPanel(Static):
    """Lifetime totals strip shown at the top of the home screen."""
    stats: reactive[Stats | None] = reactive(None)
    config: reactive[Config | None] = reactive(None)

    def render(self) -> str:
        s, c = self.stats, self.config
        if s is None or c is None:
            return ""
        t = s.totals or {}
        known = t.get("reports_known", 0)
        synced = t.get("reports_synced", 0)
        bar = fmt.progress_bar(synced, max(known, 1), width=18)
        return (
            f"[bold #4c4f69]Lifetime[/]  "
            f"reports [bold]{fmt.count(synced)}[/]/{fmt.count(known)}  "
            f"[#1e66f5]{bar}[/]  "
            f"files [bold]{fmt.count(t.get('files_synced', 0))}[/]  "
            f"bytes [bold]{fmt.bytes_(t.get('bytes_synced', 0))}[/]  "
            f"errors [#d20f39]{t.get('errors', 0)}[/]  "
            f"last sync {fmt.ago(s.last_sync_at or None)}  "
            f"scan {fmt.ago(s.last_scan_at or None)}"
        )


class HomeScreen(Screen):
    BINDINGS = [
        Binding("s", "start", "sync"),
        Binding("r", "rescan", "rescan"),
        Binding("f", "follow", "follow"),
        Binding("slash", "search", "/ search"),
        Binding("question_mark", "search_all", "? search all"),
        Binding("enter", "open_preview", "preview"),
        Binding("q", "quit", "quit"),
    ]
    DEFAULT_CSS = """
    HomeScreen { background: #eff1f5; }
    #motd { color: #4c4f69; text-style: italic; padding: 0 1; height: 1; }
    #stats { padding: 0 1; height: 1; }
    #types { width: 32; border: solid #ccd0da; padding: 0 1; }
    #centre { width: 1fr; padding: 0 1; }
    #active { border: solid #ccd0da; padding: 0 1; height: 6; }
    #preview-pane { width: 48; border: solid #ccd0da; padding: 0 1; }
    #file-select { margin-bottom: 1; }
    #preview-md { height: 1fr; }
    #log { border: solid #ccd0da; height: 8; }
    .header { color: #1e66f5; text-style: bold; padding: 0 1; }
    DataTable > .datatable--cursor { background: #bcc0cc; color: #4c4f69; }
    Button { margin: 0 1; }
    """

    def __init__(self, cfg: Config, stats: Stats, store: Store, client: CkanClient):
        super().__init__()
        self.cfg = cfg
        self.stats = stats
        self.store = store
        self.client = client
        self.engine = SyncEngine(cfg, store, client)
        self._groups: list[dict[str, Any]] = []
        self._selected_group: str | None = None
        self._active_task: asyncio.Task | None = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static(f"[#4c4f69]{motds.pick()}[/]", id="motd")
        panel = StatsPanel(id="stats")
        panel.stats = self.stats
        panel.config = self.cfg
        yield panel
        with Horizontal():
            with Vertical(id="types"):
                yield Label("Report types", classes="header")
                yield DataTable(id="types-table", cursor_type="row", zebra_stripes=True)
            with Vertical(id="centre"):
                with Vertical(id="active"):
                    yield Label("Active batch", classes="header")
                    yield Label("idle", id="active-summary")
                    yield ProgressBar(id="active-bar", show_eta=True, show_percentage=True)
                yield Label("Live log", classes="header")
                yield RichLog(id="log", wrap=False, highlight=True, markup=True)
            with Vertical(id="preview-pane"):
                yield Label("Preview", classes="header")
                yield Select([("— no files —", None)], id="file-select", prompt="file…")
                yield Markdown("_select a report to preview_", id="preview-md")
        yield Footer()

    async def on_mount(self) -> None:
        sounds.play("startup")
        table = self.query_one("#types-table", DataTable)
        table.add_columns("", "type", "count", "★new")
        self.query_one("#log", RichLog).write(
            f"[#40a02b]{voice.glyph('ok')}[/] ready. {motds.pick()}"
        )
        asyncio.create_task(self._load_groups())

    async def _load_groups(self) -> None:
        table = self.query_one("#types-table", DataTable)
        log = self.query_one("#log", RichLog)
        try:
            async with self.client as c:
                groups = await c.list_groups()
        except Exception as e:
            log.write(f"[#d20f39]{voice.glyph('err')}[/] {voice.say('error', 'network_down')}  ({e})")
            sounds.play("error")
            return
        self._groups = groups
        for g in groups:
            followed = "▣" if g.get("name") in self.cfg.followed_types else "☐"
            table.add_row(followed, g.get("title") or g.get("name"),
                          fmt.count(g.get("package_count", 0)), "",
                          key=g.get("name"))
        log.write(f"[#1e66f5]{voice.glyph('new')}[/] loaded {len(groups)} report types")
        sounds.play("scan_done")

    def on_data_table_row_highlighted(self, ev: DataTable.RowHighlighted) -> None:
        self._selected_group = ev.row_key.value if ev.row_key else None
        asyncio.create_task(self._refresh_preview())

    async def _refresh_preview(self) -> None:
        """Refresh the preview panel for the highlighted group."""
        select = self.query_one("#file-select", Select)
        md = self.query_one("#preview-md", Markdown)
        if not self._selected_group:
            return
        # Pick the most-recent package in the group and list its files.
        packages = self.store.list_all_packages(self._selected_group)
        if not packages:
            select.set_options([("— nothing synced yet —", None)])
            await md.update("_nothing downloaded for this type yet_")
            return
        packages = sorted(packages, key=lambda p: p.get("metadata_modified", ""), reverse=True)
        pkg = packages[0]
        files = preview.list_report_files(
            self.cfg.sync_root, self._selected_group, pkg["id"],
        )
        if not files:
            select.set_options([("— no files on disk —", None)])
            await md.update(f"# {pkg.get('title', pkg['id'])}\n\n_no files yet_")
            return
        options = [(f"{p.name}  ({fmt.bytes_(p.stat().st_size)})", str(p)) for p in files]
        select.set_options(options)
        select.value = str(files[0])
        await md.update(preview.render(files[0]))

    def on_select_changed(self, ev: Select.Changed) -> None:
        if ev.select.id != "file-select" or ev.value is None or ev.value == Select.BLANK:
            return
        path = Path(str(ev.value))
        md = self.query_one("#preview-md", Markdown)
        asyncio.create_task(md.update(preview.render(path)))

    async def action_start(self) -> None:
        if not self._selected_group:
            self.query_one("#log", RichLog).write(
                f"[#df8e1d]{voice.glyph('warn')}[/] pick a type first cunt"
            )
            return
        engine = self.engine
        try:
            async with self.client as _:
                plan = await engine.plan(self._selected_group, self.cfg.default_filters)
        except Exception as e:
            self.query_one("#log", RichLog).write(f"[#d20f39]{voice.glyph('err')}[/] {e}")
            return
        # Auto-generated default: {sync_root}/{group_name}/ — overridable in modal
        default_path = self.cfg.sync_root / self._selected_group
        modal = PreflightModal(
            {"reports": plan.reports, "files": plan.files, "bytes": plan.bytes},
            default_path=default_path,
        )

        def after(target: Path | None) -> None:
            if target is not None:
                self._active_task = asyncio.create_task(
                    self._run(self._selected_group, target),
                )

        self.app.push_screen(modal, after)

    async def _run(self, group: str, target_path: Path | None = None) -> None:
        log = self.query_one("#log", RichLog)
        bar = self.query_one("#active-bar", ProgressBar)
        summary = self.query_one("#active-summary", Label)
        filters = dict(self.cfg.default_filters)
        if target_path is not None:
            filters["target_path"] = str(target_path)

        def on_event(ev: Event) -> None:
            k, p = ev.kind, ev.payload
            if k == "file_started":
                summary.update(f"{p.get('name', '?')}  {fmt.bytes_(p.get('size', 0))}")
                bar.update(total=p.get("size", 0), progress=0)
            elif k == "file_progress":
                bar.update(progress=p.get("done", 0))
            elif k == "file_complete":
                log.write(f"[#40a02b]{voice.glyph('ok')}[/] {p.get('name', '?')} {fmt.bytes_(p.get('bytes', 0))}")
            elif k == "file_error":
                log.write(f"[#d20f39]{voice.glyph('err')}[/] "
                          + voice.say("error", "download_failed",
                                      name=p.get('name', '?'),
                                      detail=str(p.get('err', '?'))))
                sounds.play("error")
            elif k == "batch_complete":
                log.write(f"[#40a02b]{voice.glyph('done')}[/] "
                          + voice.say("success", "sync_complete",
                                      count=fmt.count(p.get('count', 0)),
                                      size=fmt.bytes_(p.get('bytes', 0)),
                                      elapsed=fmt.duration(p.get('elapsed_s', 0))))
                sounds.play("batch_done")

        try:
            async with self.client as _:
                await self.engine.run(group, filters, on_event)
        except Exception as e:
            log.write(f"[#d20f39]{voice.glyph('err')}[/] {e}")
            sounds.play("error")

    async def action_rescan(self) -> None:
        if not self._selected_group:
            return
        log = self.query_one("#log", RichLog)
        log.write(f"[#1e66f5]{voice.glyph('active')}[/] {voice.say('status', 'scanning')}")
        try:
            async with self.client as _:
                r = await self.engine.scan(self._selected_group)
            log.write(f"[#40a02b]{voice.glyph('ok')}[/] "
                      + voice.say("success", "scan_complete",
                                  new=r.new, updated=r.updated))
            sounds.play("new_reports" if r.new > 0 else "scan_done")
        except Exception as e:
            log.write(f"[#d20f39]{voice.glyph('err')}[/] {e}")
            sounds.play("error")

    async def action_follow(self) -> None:
        if not self._selected_group:
            return
        g = self._selected_group
        followed = list(self.cfg.followed_types)
        if g in followed:
            followed.remove(g)
        else:
            followed.append(g)
        self.cfg = replace(self.cfg, followed_types=followed)
        save_config(self.cfg)
        # redraw types table
        table = self.query_one("#types-table", DataTable)
        table.clear(columns=False)
        for gd in self._groups:
            flag = "▣" if gd.get("name") in followed else "☐"
            table.add_row(flag, gd.get("title") or gd.get("name"),
                          fmt.count(gd.get("package_count", 0)), "",
                          key=gd.get("name"))

    def action_search(self) -> None:
        """Search within the highlighted report type (or everywhere if none)."""
        scope_group = self._selected_group
        scope_label = None
        if scope_group:
            for g in self._groups:
                if g.get("name") == scope_group:
                    scope_label = g.get("title") or scope_group
                    break
        else:
            scope_label = "all types"
        self.app.push_screen(
            SearchScreen(self.client, self.store,
                         scope_group=scope_group, scope_label=scope_label),
            self._after_search,
        )

    def action_search_all(self) -> None:
        """Search across all report types, ignoring current highlight."""
        self.app.push_screen(
            SearchScreen(self.client, self.store, scope_group=None,
                         scope_label="all types"),
            self._after_search,
        )

    def _after_search(self, hit: SearchHit | None) -> None:
        if hit is None:
            return
        log = self.query_one("#log", RichLog)
        log.write(f"[#1e66f5]{voice.glyph('new')}[/] opened: {hit.title}")
        # Jump to the group in the table if we have it
        if hit.group:
            table = self.query_one("#types-table", DataTable)
            try:
                row_idx = table.get_row_index(hit.group)
                table.move_cursor(row=row_idx)
                self._selected_group = hit.group
            except Exception:
                pass
        # If files are already on disk, pop preview
        from . import preview as _pv
        files = _pv.list_report_files(self.cfg.sync_root, hit.group, hit.package_id)
        if files:
            self.app.push_screen(PreviewScreen(files[0]))

    def action_open_preview(self) -> None:
        """Open the current preview file in a new full-screen preview tab."""
        try:
            select = self.query_one("#file-select", Select)
        except Exception:
            return
        val = select.value
        if not val or val == Select.BLANK:
            return
        path = Path(str(val))
        if path.exists():
            sounds.play("click")
            self.app.push_screen(PreviewScreen(path))

    def action_quit(self) -> None:
        sounds.play("shutdown")
        self.app.exit()


class GsqSyncApp(App):
    TITLE = "gsq-sync"
    SUB_TITLE = "Queensland geoscience · CKAN mirror"
    CSS = """
    Screen { background: #eff1f5; }
    Header { background: #1e66f5; color: #eff1f5; }
    Footer { background: #ccd0da; color: #4c4f69; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.cfg: Config = load_config()
        self.stats: Stats = load_stats()
        _logger.setup(self.cfg.sync_root)
        self.store = Store(self.cfg.sync_root)
        self.client = CkanClient()

    async def on_mount(self) -> None:
        await self.store.init()
        self.push_screen(SplashScreen())
        self.set_timer(1.5, self._after_splash)

    def _after_splash(self) -> None:
        if isinstance(self.screen, SplashScreen):
            self.pop_screen()
        if not self.cfg.configured:
            def done(cfg: Config | None) -> None:
                if cfg is None:
                    self.exit()
                    return
                self.cfg = cfg
                from . import logger as _lg
                _lg.setup(cfg.sync_root)
                self.store = Store(cfg.sync_root)
                asyncio.create_task(self._goto_home())
            self.push_screen(SetupScreen(self.cfg), done)
        else:
            self.push_screen(HomeScreen(self.cfg, self.stats, self.store, self.client))

    async def _goto_home(self) -> None:
        await self.store.init()
        self.push_screen(HomeScreen(self.cfg, self.stats, self.store, self.client))

    async def on_unmount(self) -> None:
        try:
            await self.store.close()
        except Exception:
            pass


def run() -> None:
    GsqSyncApp().run()
