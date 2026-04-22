"""Textual TUI — homepage, preflight gate, live sync progress."""

from __future__ import annotations

import asyncio
import shutil
import time
from functools import partial
from dataclasses import replace
from pathlib import Path
from typing import Any

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.reactive import reactive
from textual.screen import ModalScreen, Screen
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Input,
    Label,
    ListItem,
    ListView,
    LoadingIndicator,
    Markdown,
    ProgressBar,
    Rule,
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


class PreviewBrowserScreen(Screen):
    """Collection view for a report type, with live indexing and ad-hoc downloads."""
    BINDINGS = [
        Binding("left", "app.pop_screen", "back", priority=True),
        Binding("escape", "clear_filter", "clear", show=False, priority=True),
        Binding("q", "app.pop_screen", "back", show=False, priority=True),
        Binding("enter", "download_selected", "download", priority=True),
        Binding("r", "refresh_index", "refresh", priority=True),
        Binding("s", "cycle_sort", "sort", priority=True),
        Binding("space", "toggle_follow", "follow", priority=True),
        Binding("slash", "search", "filter", priority=True),
    ]
    DEFAULT_CSS = """
    PreviewBrowserScreen { background: $background; }
    #pb-title {
        background: $surface;
        color: $foreground;
        padding: 0 2;
        text-style: bold;
        height: 1;
    }
    #pb-summary {
        background: $surface;
        color: $foreground;
        padding: 1 2;
        height: auto;
    }
    #pb-status-row {
        height: auto;
        padding: 0 2 1 2;
        background: $surface;
    }
    #pb-loading {
        width: 2;
        color: $secondary;
        margin-right: 1;
    }
    #pb-sync-state {
        width: 1fr;
        color: $foreground;
    }
    #pb-progress {
        width: 1fr;
        margin-left: 1;
    }
    #pb-body {
        height: 1fr;
        padding: 0 2 1 2;
    }
    #pb-table-pane {
        width: 1fr;
        background: $surface;
        padding: 1 1 0 1;
        border: round $panel;
    }
    #pb-table-kicker {
        color: $secondary;
        text-style: bold;
    }
    #pb-table-subtitle {
        color: $text-muted;
        padding-bottom: 1;
    }
    #pb-filter {
        display: none;
        margin: 0 0 1 0;
        background: $panel;
        color: $foreground;
        border: round $accent;
    }
    #pb-table {
        height: 1fr;
        background: $background;
    }
    #pb-side {
        width: 38;
        min-width: 34;
        margin-left: 1;
    }
    .pb-card {
        background: $surface;
        padding: 1 2;
        border: round $panel;
        height: auto;
        margin-bottom: 1;
    }
    #pb-empty {
        color: $text-muted;
        padding-top: 1;
    }
    DataTable { background: $background; }
    DataTable > .datatable--cursor        { background: $primary;   color: $surface; text-style: bold; }
    DataTable > .datatable--cursor-fixed  { background: $primary;   color: $surface; }
    DataTable > .datatable--hover         { background: $panel; }
    DataTable > .datatable--header        { background: $surface;   color: $secondary; text-style: bold; }
    DataTable > .datatable--odd-row       { background: $background; }
    DataTable > .datatable--even-row      { background: $panel; }
    Footer {
        background: $surface;
        color: $foreground;
    }
    """

    def __init__(
        self,
        sync_root: Path,
        cfg: Config,
        store: Store,
        client: CkanClient,
        group: str,
        group_title: str,
        group_uri: str | None = None,
    ) -> None:
        super().__init__()
        self.sync_root = sync_root
        self.cfg = cfg
        self.store = store
        self.client = client
        self.engine = SyncEngine(cfg, store, client)
        self.group = group
        self.group_title = group_title
        self.group_uri = group_uri
        self._packages: list[dict[str, Any]] = []
        self._package_rollups: dict[str, dict[str, Any]] = {}
        self._selected_package: str | None = None
        self._row_state: dict[str, str] = {}
        self._package_resources: dict[str, list[dict[str, Any]]] = {}
        self._load_task: Any = None
        self._download_task: Any = None
        self._state_timer = None
        self._sort_mode = "updated"
        self._filter_query = ""

    def compose(self) -> ComposeResult:
        yield Static(
            f"  {self.group_title}    [dim](left back · enter download · / search · r refresh)[/]",
            id="pb-title",
        )
        yield Static(id="pb-summary")
        with Horizontal(id="pb-status-row"):
            yield LoadingIndicator(id="pb-loading")
            yield Static(id="pb-sync-state")
            yield ProgressBar(show_eta=False, id="pb-progress")
        with Horizontal(id="pb-body"):
            with Vertical(id="pb-table-pane"):
                yield Static("Reports", id="pb-table-kicker")
                yield Static(id="pb-table-subtitle")
                yield Input(
                    placeholder="Filter reports by title, id, or filename…",
                    id="pb-filter",
                )
                yield DataTable(id="pb-table", cursor_type="row", zebra_stripes=True)
                yield Static(id="pb-empty")
            with Vertical(id="pb-side"):
                yield Static(id="pb-detail", classes="pb-card")
                yield Static(id="pb-files", classes="pb-card")
        yield Footer()

    async def on_mount(self) -> None:
        sounds.play("notify")
        table = self.query_one("#pb-table", DataTable)
        table.add_column("State", key="state", width=12)
        table.add_column("Report", key="title")
        table.add_column("Files", key="files", width=7)
        table.add_column("Ready", key="ready", width=7)
        table.add_column("Queue", key="queued", width=7)
        table.add_column("Remote", key="remote", width=10)
        table.add_column("Local", key="local", width=10)
        table.add_column("Updated", key="updated", width=10)
        table.focus()
        self._render_table_subtitle()
        self._load_task = self.run_worker(
            self._load_packages(index_if_empty=True),
            exclusive=True,
            group=f"collection-load-{self.group}",
        )
        self._state_timer = self.set_interval(
            1.0, lambda: asyncio.create_task(self._refresh_from_store())
        )

    async def on_unmount(self) -> None:
        for task in (self._load_task, self._download_task):
            try:
                if task is not None:
                    task.cancel()
            except Exception:
                pass
        try:
            if self._state_timer is not None:
                self._state_timer.stop()
        except Exception:
            pass

    def action_command_palette(self) -> None:
        self.action_search()

    def _render_table_subtitle(self) -> None:
        subtitle = self.query_one("#pb-table-subtitle", Static)
        if self._filter_query:
            subtitle.update(
                f"Filtering reports for [#7dcfff]{self._filter_query}[/]. "
                f"Esc clears the filter. Sort: [#7aa2f7]{self._sort_mode}[/]."
            )
            return
        subtitle.update(
            f"Indexed reports stay responsive while CKAN metadata refreshes in the background. "
            f"Sort: [#7aa2f7]{self._sort_mode}[/]."
        )

    def action_search(self) -> None:
        field = self.query_one("#pb-filter", Input)
        field.display = True
        field.focus()
        field.cursor_position = len(field.value)

    def _after_search(self, hit: SearchHit | None) -> None:
        if hit is None:
            return
        if hit.package_id:
            self._move_to_package(hit.package_id)

    def action_clear_filter(self) -> None:
        field = self.query_one("#pb-filter", Input)
        if self._filter_query or field.has_focus:
            self._filter_query = ""
            field.value = ""
            field.display = False
            self._render_table_subtitle()
            self._render_rows()
            self.query_one("#pb-table", DataTable).focus()
            return
        self.app.pop_screen()

    def _count_markup(self, value: int, *, width: int = 6, color: str = "#ffffff") -> str:
        return f"[{color}]{fmt.count(value).rjust(width)}[/]"

    def _make_kv_grid(self, title: str, rows: list[tuple[str, str]]) -> Table:
        grid = Table.grid(expand=True, padding=(0, 1))
        grid.add_column(style="#8c8c94", width=13, no_wrap=True)
        grid.add_column(style="#ffffff", ratio=1)
        for label, value in rows:
            grid.add_row(Text.from_markup(label), Text.from_markup(value))
        return Group(Text.from_markup(f"[bold #7aa2f7]{title}[/]"), grid)

    def _set_status(self, message: str, *, active: bool, progress_total: int = 0, progress_done: int = 0) -> None:
        self.query_one("#pb-sync-state", Static).update(message)
        self.query_one("#pb-loading", LoadingIndicator).display = active
        self.query_one("#pb-progress", ProgressBar).update(
            total=max(progress_total, 1),
            progress=max(progress_done, 0),
        )

    def _group_rollup(self) -> dict[str, Any]:
        return (self._local_rollups if hasattr(self, "_local_rollups") else {}).get(self.group, {})

    def _follow_markup(self) -> str:
        if self.group in self.cfg.followed_types:
            return "[#7aa2f7]followed[/]"
        return "[#8c8c94]manual[/]"

    def _package_status(self, package_id: str) -> str:
        if package_id in self._row_state:
            return self._row_state[package_id]
        rollup = self._package_rollups.get(package_id, {})
        pending = int(rollup.get("pending_files", 0) or 0)
        ready = int(rollup.get("complete_files", 0) or 0)
        total = int(rollup.get("total_files", 0) or 0)
        if pending:
            return f"[#e0af68]{fmt.count(pending)} queued[/]"
        if ready and ready == total and total:
            return "[#9ece6a]ready[/]"
        if ready:
            return f"[#7aa2f7]{fmt.count(ready)} local[/]"
        return "[#8c8c94]indexed[/]"

    def _render_summary(self) -> None:
        rollup = self._group_rollup()
        summary = self.query_one("#pb-summary", Static)
        packages = len(self._packages)
        ready_files = int(rollup.get("complete_files", 0) or 0)
        queued_files = int(rollup.get("pending_files", 0) or 0)
        total_files = int(rollup.get("total_files", 0) or 0)
        summary.update(
            self._make_kv_grid(
                "Collection",
                [
                    ("Mode", self._follow_markup()),
                    ("Reports", fmt.count(packages)),
                    ("Ready files", fmt.count(ready_files)),
                    ("Queued files", fmt.count(queued_files)),
                    ("Remote size", fmt.bytes_(int(rollup.get("remote_bytes", 0) or 0))),
                    ("Local size", fmt.bytes_(int(rollup.get("local_bytes", 0) or 0))),
                ],
            )
        )
        active = queued_files > 0
        status = (
            f"[#e0af68]{fmt.count(queued_files)} files queued in this collection[/]"
            if active
            else "[#9ece6a]Collection index is ready for ad-hoc downloads[/]"
        )
        self._set_status(status, active=active, progress_total=total_files, progress_done=ready_files)

    def _render_detail(self) -> None:
        detail = self.query_one("#pb-detail", Static)
        files_card = self.query_one("#pb-files", Static)
        if not self._selected_package:
            detail.update(
                self._make_kv_grid(
                    "Selection",
                    [
                        ("State", "No report selected"),
                        ("Hint", "Move through the table to inspect a report."),
                    ],
                )
            )
            files_card.update(
                self._make_kv_grid(
                    "Files",
                    [
                        ("State", "No local files yet"),
                        ("Hint", "Indexed reports appear on the left."),
                    ],
                )
            )
            return

        package = next(
            (pkg for pkg in self._packages if pkg["id"] == self._selected_package),
            None,
        )
        rollup = self._package_rollups.get(self._selected_package, {})
        title = (package or {}).get("title") or self._selected_package
        detail.update(
            self._make_kv_grid(
                title,
                [
                    ("Status", self._package_status(self._selected_package)),
                    ("Updated", fmt.ago((package or {}).get("metadata_modified"))),
                    ("Files", fmt.count(int(rollup.get("total_files", 0) or 0))),
                    ("Ready", fmt.count(int(rollup.get("complete_files", 0) or 0))),
                    ("Queued", fmt.count(int(rollup.get("pending_files", 0) or 0))),
                    ("Remote size", fmt.bytes_(int(rollup.get("remote_bytes", 0) or 0))),
                    ("Local size", fmt.bytes_(int(rollup.get("local_bytes", 0) or 0))),
                ],
            )
        )
        local_files = preview.list_report_files(self.sync_root, self.group, self._selected_package)
        if local_files:
            sample = "\n".join(
                f"[#ffffff]{path.name}[/]  [#8c8c94]{fmt.bytes_(path.stat().st_size)}[/]"
                for path in local_files[:5]
            )
            if len(local_files) > 5:
                sample += f"\n[#8c8c94]+{len(local_files) - 5} more[/]"
            files_card.update(
                self._make_kv_grid(
                    "Local files",
                    [
                        ("Count", fmt.count(len(local_files))),
                        ("Preview", sample),
                    ],
                )
            )
        else:
            remote_files = self._package_resources.get(self._selected_package, [])
            sample = "\n".join(
                f"[#ffffff]{row.get('filename') or '—'}[/]  [#8c8c94]{fmt.bytes_(int(row.get('size', 0) or 0))}[/]"
                for row in remote_files[:6]
            ) if remote_files else "No resource metadata indexed yet."
            files_card.update(
                self._make_kv_grid(
                    "Remote files",
                    [
                        ("Count", fmt.count(len(remote_files))),
                        ("Preview", sample),
                        ("Hint", "Press Enter to download this report."),
                    ],
                )
            )

    def _render_rows(self) -> None:
        table = self.query_one("#pb-table", DataTable)
        empty = self.query_one("#pb-empty", Static)
        table.clear(columns=False)

        def _package_matches(package: dict[str, Any]) -> bool:
            query = self._filter_query.strip().lower()
            if not query:
                return True
            title = (package.get("title") or package["id"]).lower()
            if query in title or query in package["id"].lower():
                return True
            for resource in self._package_resources.get(package["id"], []):
                filename = str(resource.get("filename") or "").lower()
                if query in filename:
                    return True
            return False

        def _highlight_title(package: dict[str, Any]) -> Text:
            title = package.get("title") or package["id"]
            rich_title = Text(title)
            query = self._filter_query.strip()
            if not query:
                return rich_title
            idx = title.lower().find(query.lower())
            if idx >= 0:
                rich_title.stylize("bold #7dcfff", idx, idx + len(query))
            return rich_title

        def _sort_key(package: dict[str, Any]) -> tuple:
            rollup = self._package_rollups.get(package["id"], {})
            if self._sort_mode == "title":
                return ((package.get("title") or package["id"]).lower(),)
            if self._sort_mode == "remote":
                return (-int(rollup.get("remote_bytes", 0) or 0), (package.get("title") or package["id"]).lower())
            if self._sort_mode == "ready":
                return (-int(rollup.get("complete_files", 0) or 0), (package.get("title") or package["id"]).lower())
            return (package.get("metadata_modified") or "",)

        rows = sorted(
            self._packages,
            key=_sort_key,
            reverse=self._sort_mode == "updated",
        )
        if self._filter_query:
            rows = [package for package in rows if _package_matches(package)]

        for package in rows:
            rollup = self._package_rollups.get(package["id"], {})
            table.add_row(
                self._package_status(package["id"]),
                _highlight_title(package),
                self._count_markup(int(rollup.get("total_files", 0) or 0)),
                self._count_markup(int(rollup.get("complete_files", 0) or 0), color="#7aa2f7"),
                self._count_markup(int(rollup.get("pending_files", 0) or 0), color="#e0af68"),
                fmt.bytes_(int(rollup.get("remote_bytes", 0) or 0)),
                fmt.bytes_(int(rollup.get("local_bytes", 0) or 0)),
                fmt.ago(package.get("metadata_modified")),
                key=package["id"],
            )
        if rows:
            empty.update("")
            row_names = {row["id"] for row in rows}
            if self._selected_package not in row_names:
                self._selected_package = rows[0]["id"]
            try:
                table.move_cursor(row=table.get_row_index(self._selected_package))
            except Exception:
                pass
        else:
            self._selected_package = None
            if self._filter_query:
                empty.update("[#8c8c94]No reports match this filter in the current collection.[/]")
            else:
                empty.update("[#8c8c94]No indexed reports yet. Refresh to pull package metadata from CKAN.[/]")
        self._render_summary()
        self._render_detail()

    def action_cycle_sort(self) -> None:
        order = ["updated", "remote", "ready", "title"]
        current_index = order.index(self._sort_mode)
        self._sort_mode = order[(current_index + 1) % len(order)]
        self._render_table_subtitle()
        self._render_rows()

    def _move_to_package(self, package_id: str) -> None:
        table = self.query_one("#pb-table", DataTable)
        try:
            table.move_cursor(row=table.get_row_index(package_id))
            self._selected_package = package_id
        except Exception:
            return
        self._render_detail()

    async def _load_packages(self, *, index_if_empty: bool = False, force_scan: bool = False) -> None:
        self._set_status("[#e0af68]Loading collection state…[/]", active=True)
        packages = await self.store.list_all_packages(self.group)
        should_scan = force_scan or (index_if_empty and not packages)
        if should_scan:
            self._set_status("[#e0af68]Indexing collection from CKAN…[/]", active=True)
            refresh_store = Store(self.cfg.sync_root)
            try:
                await refresh_store.init()
                client = CkanClient()
                engine = SyncEngine(self.cfg, refresh_store, client)
                async with client as _:
                    await engine.scan(self.group, group_uri=self.group_uri)
            except Exception as exc:
                self._set_status(
                    f"[#f7768e]Index refresh failed: {exc}[/]",
                    active=False,
                )
            finally:
                try:
                    await refresh_store.close()
                except Exception:
                    pass
            packages = await self.store.list_all_packages(self.group)
        self._packages = packages
        resources = await self.store.list_all_resources(self.group)
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in resources:
            grouped.setdefault(row.get("package_id") or "", []).append(row)
        self._package_resources = grouped
        self._package_rollups = await self.store.list_package_rollups(self.group)
        self._local_rollups = await self.store.list_group_rollups()
        self._render_rows()

    async def _refresh_from_store(self) -> None:
        if self._load_task is not None and not self._load_task.is_finished:
            return
        if self.is_parent_active is False:
            return
        self._packages = await self.store.list_all_packages(self.group)
        resources = await self.store.list_all_resources(self.group)
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in resources:
            grouped.setdefault(row.get("package_id") or "", []).append(row)
        self._package_resources = grouped
        self._package_rollups = await self.store.list_package_rollups(self.group)
        self._local_rollups = await self.store.list_group_rollups()
        self._render_rows()

    async def action_refresh_index(self) -> None:
        sounds.play("click")
        self._load_task = self.run_worker(
            self._load_packages(force_scan=True),
            exclusive=True,
            group=f"collection-load-{self.group}",
        )

    async def action_toggle_follow(self) -> None:
        followed = list(self.cfg.followed_types)
        if self.group in followed:
            followed.remove(self.group)
            message = f"unfollowed {self.group}"
        else:
            followed.append(self.group)
            message = f"following {self.group}"
        self.cfg = replace(self.cfg, followed_types=followed)
        save_config(self.cfg)
        self._render_summary()
        self._set_status(f"[#7aa2f7]{message}[/]", active=False)

    async def action_download_selected(self) -> None:
        if not self._selected_package:
            self._set_status("[#e0af68]Pick a report first[/]", active=False)
            return
        self._download_task = self.run_worker(
            self._run_package_download(self._selected_package),
            exclusive=True,
            group=f"package-download-{self.group}",
        )

    async def _run_package_download(self, package_id: str) -> None:
        package = next((pkg for pkg in self._packages if pkg["id"] == package_id), None)
        label = (package or {}).get("title") or package_id
        try:
            async with self.client as _:
                plan = await self.engine.plan(self.group, {"package_id": package_id})
        except Exception as exc:
            self._row_state[package_id] = "[#f7768e]plan failed[/]"
            self._render_rows()
            self._set_status(f"[#f7768e]{exc}[/]", active=False)
            return

        if plan.files == 0:
            self._row_state[package_id] = "[#9ece6a]up to date[/]"
            self._render_rows()
            self._set_status("[#9ece6a]This report is already up to date[/]", active=False)
            return

        state = {"done": 0, "total": max(plan.files, 1), "bytes_done": 0, "cur_done": 0, "cur_total": 0}

        def _notify(status: str, *, active: bool, progress_done: int | None = None) -> None:
            if isinstance(self.app, GsqSyncApp):
                self.app.set_live_download(
                    self.group,
                    scope=label,
                    status=status,
                    progress=progress_done if progress_done is not None else state["done"],
                    total=state["total"],
                    remote_bytes=int(self._group_rollup().get("remote_bytes", 0) or 0),
                    local_bytes=int(self._group_rollup().get("local_bytes", 0) or 0),
                    pause_action=self.engine.pause,
                    resume_action=self.engine.resume,
                    cancel_action=(lambda: self._download_task.cancel()) if self._download_task is not None else None,
                    paused=False,
                )
            self._set_status(
                status,
                active=active,
                progress_total=state["total"],
                progress_done=state["done"] if progress_done is None else progress_done,
            )

        def on_event(ev: Event) -> None:
            if ev.kind == "file_started":
                self._row_state[package_id] = "[#e0af68]starting[/]"
                _notify(f"[#e0af68]Downloading {label}…[/]", active=True)
            elif ev.kind == "file_progress":
                state["cur_done"] = int(ev.payload.get("done", 0) or 0)
                state["cur_total"] = int(ev.payload.get("total", 0) or 0)
                pct = int(state["cur_done"] * 100 / max(state["cur_total"], 1))
                self._row_state[package_id] = f"[#7aa2f7]{pct:>3}%[/]"
                _notify(
                    f"[#7aa2f7]Downloading {label} · {pct}%[/]",
                    active=True,
                )
            elif ev.kind == "file_complete":
                state["done"] += 1
                state["bytes_done"] += int(ev.payload.get("bytes", 0) or 0)
                self._row_state[package_id] = f"[#7aa2f7]{state['done']}/{state['total']} files[/]"
                _notify(
                    f"[#7aa2f7]Downloaded {state['done']} of {state['total']} files[/]",
                    active=True,
                    progress_done=state["done"],
                )
            elif ev.kind == "file_error":
                self._row_state[package_id] = "[#f7768e]error[/]"
                _notify(
                    f"[#f7768e]{ev.payload.get('name', 'file')} failed[/]",
                    active=False,
                )
            elif ev.kind == "batch_complete":
                self._row_state.pop(package_id, None)
                _notify(
                    f"[#9ece6a]{label} downloaded[/]",
                    active=False,
                    progress_done=state["total"],
                )

            self._render_rows()

        try:
            async with self.client as _:
                await self.engine.run(self.group, {"package_id": package_id}, on_event)
        except Exception as exc:
            self._row_state[package_id] = "[#f7768e]failed[/]"
            self._render_rows()
            self._set_status(f"[#f7768e]{exc}[/]", active=False)
        finally:
            self._package_rollups = await self.store.list_package_rollups(self.group)
            self._local_rollups = await self.store.list_group_rollups()
            self._render_rows()
            if isinstance(self.app, GsqSyncApp):
                self.app.clear_live_download(self.group)

    def on_data_table_row_highlighted(self, ev: DataTable.RowHighlighted) -> None:
        self._selected_package = ev.row_key.value if ev.row_key else None
        self._render_detail()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "pb-filter":
            return
        self._filter_query = event.value
        self._render_table_subtitle()
        self._render_rows()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "pb-filter":
            return
        self.query_one("#pb-table", DataTable).focus()


class PreflightModal(ModalScreen[Path | None]):
    """Returns the confirmed target path, or None if cancelled."""
    DEFAULT_CSS = """
    PreflightModal { align: center middle; background: rgba(0,0,0,0.8); }
    #box {
        width: 80; padding: 1 2;
        background: $surface; border: round $primary;
    }
    #title {
        text-style: bold; color: $primary; padding-bottom: 1;
    }
    #body { padding: 1 0; color: $foreground; }
    .row { padding: 0 1; }
    .warn { color: $error; text-style: bold; }
    .ok { color: $success; }
    #path-input {
        margin: 0 1; background: $panel; color: $foreground;
    }
    #actions { padding-top: 1; }
    Button { background: $panel; color: $foreground; }
    Button.-primary { background: $primary; color: $surface; text-style: bold; }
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
            line.update(f"[#f7768e]  ✗ can't check disk: {e}[/]")
            return
        need = self.plan["bytes"]
        ok = free >= int(need * 1.1)
        short = max(0, need - free)
        msg = f"  Free     {fmt.bytes_(free)}"
        if ok:
            line.update(f"[#9ece6a]{msg}  ✓[/]")
        else:
            line.update(f"[#f7768e]{msg}  ⚠ short by {fmt.bytes_(short)}[/]")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        sounds.play("click")
        if event.button.id == "proceed":
            path = Path(self.query_one("#path-input", Input).value).expanduser()
            try:
                path.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                self.query_one("#disk-line", Static).update(f"[#f7768e]  can't create: {e}[/]")
                return
            self.dismiss(path)
        else:
            self.dismiss(None)


def _plain_len(markup: str) -> int:
    """Length of a markup string with tags stripped."""
    import re
    return len(re.sub(r"\[/?[^\]]*\]", "", markup))


class TitleBar(Static):
    """One-line dark bar docked at top — everything the user needs at a glance.

    Layout:  gsq-sync 0.1.0  ~/sync-root    [stats] · [task] · user@host
    """
    stats: reactive[Stats | None] = reactive(None)
    tasks: reactive[dict[str, str]] = reactive({}, init=False)

    def __init__(self, sync_root: str) -> None:
        super().__init__(id="titlebar")
        self._sync_root = sync_root
        self._user_host = self._ident()

    @staticmethod
    def _ident() -> str:
        import getpass, socket
        try:
            host = socket.gethostname().split(".")[0]
        except Exception:
            host = "localhost"
        return f"{getpass.getuser()}@{host}"

    def _shorten_path(self, p: str) -> str:
        from os.path import expanduser
        home = expanduser("~")
        return p.replace(home, "~") if p.startswith(home) else p

    def render(self) -> str:
        left = (
            f" [bold #bb9af7]◆ gsq-sync[/] "
            f"[#bb9af7]0.1.0[/]  "
            f"[#4a4a52]│[/]  "
            f"[#8c8c94]{self._shorten_path(self._sync_root)}[/]"
        )

        bits: list[str] = []
        s = self.stats
        if s:
            t = s.totals or {}
            synced = t.get("reports_synced", 0)
            known = t.get("reports_known", 0)
            bits.append(
                f"[bold #7aa2f7]{fmt.count(synced)}[/]"
                f"[#8c8c94]/[/][#ffffff]{fmt.count(known)}[/] "
                f"[#8c8c94]reports[/]"
            )
            bits.append(
                f"[#ffffff]{fmt.bytes_(t.get('bytes_synced', 0))}[/]"
            )

        if self.tasks:
            labels = list(self.tasks.values())
            head = labels[0]
            extra = f" [#bb9af7]+{len(labels) - 1}[/]" if len(labels) > 1 else ""
            bits.append(f"[bold #bb9af7]⟳[/] [#ffffff]{head}[/]{extra}")
        else:
            bits.append("[#8c8c94]◌ idle[/]")

        bits.append(f"[#bb9af7]{self._user_host}[/]")
        right = "  [#4a4a52]│[/]  ".join(bits) + " "

        pad = max(1, self.size.width - _plain_len(left) - _plain_len(right))
        return f"{left}{' ' * pad}{right}"


class ActivityLine(Static):
    """Single-line most-recent activity display, above the footer."""
    message: reactive[str] = reactive("", init=False)
    tasks: reactive[dict[str, str]] = reactive({}, init=False)
    context: reactive[str] = reactive("", init=False)

    _SPINNER = ("-", "\\", "|", "/")

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._frame = 0
        self._timer = None

    def on_mount(self) -> None:
        self._timer = self.set_interval(0.2, self._tick)

    def on_unmount(self) -> None:
        try:
            if self._timer is not None:
                self._timer.stop()
        except Exception:
            pass

    def _tick(self) -> None:
        if self.tasks:
            self._frame = (self._frame + 1) % len(self._SPINNER)
            self.refresh()

    def render(self) -> str:
        parts: list[str] = []
        if self.message:
            parts.append(f"[bold #bb9af7]▸[/] {self.message}")
        if self.tasks:
            spin = self._SPINNER[self._frame % len(self._SPINNER)]
            labels = list(self.tasks.values())[:2]
            if len(self.tasks) > 2:
                labels.append(f"+{len(self.tasks) - 2} more")
            task_markup = "  ".join(f"[bold #bb9af7]{spin}[/] [#ffffff]{label}[/]" for label in labels)
            parts.append(task_markup)
        if self.context:
            parts.append(self.context)
        if not parts:
            return ""
        return "  [#4a4a52]│[/]  ".join(f" {part}" if index == 0 else part for index, part in enumerate(parts))




class DownloadsScreen(Screen):
    """Global queue and live download view."""

    BINDINGS = [
        Binding("left", "app.pop_screen", "back", priority=True),
        Binding("escape", "app.pop_screen", "back", show=False, priority=True),
        Binding("q", "app.pop_screen", "back", show=False, priority=True),
        Binding("right", "open_selected", "details", priority=True),
        Binding("space", "toggle_pause", "pause", priority=True),
        Binding("x", "cancel_selected", "cancel", priority=True),
        Binding("r", "refresh_now", "refresh", priority=True),
    ]

    DEFAULT_CSS = """
    DownloadsScreen { background: $background; }
    #dl-title {
        background: $surface;
        color: $foreground;
        padding: 0 2;
        text-style: bold;
        height: 1;
    }
    #dl-summary {
        background: $surface;
        color: $foreground;
        padding: 1 2;
        height: auto;
    }
    #dl-body {
        height: 1fr;
        padding: 0 2 1 2;
    }
    #dl-table-wrap {
        background: $surface;
        border: round $panel;
        padding: 1 1 0 1;
    }
    #dl-table {
        height: 1fr;
        background: $background;
    }
    Footer {
        background: $surface;
        color: $foreground;
    }
    DataTable { background: $background; }
    DataTable > .datatable--cursor        { background: $primary;   color: $surface; text-style: bold; }
    DataTable > .datatable--cursor-fixed  { background: $primary;   color: $surface; }
    DataTable > .datatable--hover         { background: $panel; }
    DataTable > .datatable--header        { background: $surface;   color: $secondary; text-style: bold; }
    DataTable > .datatable--odd-row       { background: $background; }
    DataTable > .datatable--even-row      { background: $panel; }
    """

    def __init__(self, cfg: Config, store: Store, client: CkanClient) -> None:
        super().__init__()
        self.cfg = cfg
        self.store = store
        self.client = client
        self._timer = None
        self._title_map: dict[str, str] = {}
        self._uri_map: dict[str, str] = {}

    def compose(self) -> ComposeResult:
        yield Static(
            "  Downloads and Queue    [dim](left back · right details · space pause · x cancel)[/]",
            id="dl-title",
        )
        yield Static(id="dl-summary")
        with Vertical(id="dl-body"):
            with Vertical(id="dl-table-wrap"):
                yield DataTable(id="dl-table", cursor_type="row", zebra_stripes=True)
        yield Footer()

    async def on_mount(self) -> None:
        table = self.query_one("#dl-table", DataTable)
        table.add_column("Type", key="type")
        table.add_column("Active", key="active", width=22)
        table.add_column("Progress", key="progress", width=18)
        table.add_column("Queue", key="queued", width=8)
        table.add_column("Ready", key="ready", width=8)
        table.add_column("Remote", key="remote", width=10)
        table.add_column("Local", key="local", width=10)
        table.focus()
        self._timer = self.set_interval(0.6, lambda: asyncio.create_task(self._refresh()))
        await self._refresh()

    def on_unmount(self) -> None:
        try:
            if self._timer is not None:
                self._timer.stop()
        except Exception:
            pass

    def _make_kv_grid(self, rows: list[tuple[str, str]]) -> Table:
        grid = Table.grid(expand=True, padding=(0, 2))
        grid.add_column(style="#8c8c94", width=14, no_wrap=True)
        grid.add_column(style="#ffffff", ratio=1)
        for label, value in rows:
            grid.add_row(Text.from_markup(label), Text.from_markup(value))
        return grid

    def _cursor_group(self) -> str | None:
        try:
            table = self.query_one("#dl-table", DataTable)
            row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
            return row_key.value
        except Exception:
            return None

    async def _refresh(self) -> None:
        rollups = await self.store.list_group_rollups()
        types = await self.store.list_report_types()
        self._title_map = {item["name"]: item.get("title") or item["name"] for item in types}
        self._uri_map = {item["name"]: item.get("uri") or "" for item in types}
        live = self.app.live_downloads if isinstance(self.app, GsqSyncApp) else {}

        total_queued = sum(int(row.get("pending_files", 0) or 0) for row in rollups.values())
        total_ready = sum(int(row.get("complete_files", 0) or 0) for row in rollups.values())
        total_remote = sum(int(row.get("remote_bytes", 0) or 0) for row in rollups.values())
        total_local = sum(int(row.get("local_bytes", 0) or 0) for row in rollups.values())
        self.query_one("#dl-summary", Static).update(
            self._make_kv_grid(
                [
                    ("Active tasks", fmt.count(len(live))),
                    ("Queued files", fmt.count(total_queued)),
                    ("Ready files", fmt.count(total_ready)),
                    ("Remote size", fmt.bytes_(total_remote)),
                    ("Local size", fmt.bytes_(total_local)),
                ]
            )
        )

        table = self.query_one("#dl-table", DataTable)
        previous = self._cursor_group()
        table.clear(columns=False)
        groups = sorted(
            set(rollups) | set(live),
            key=lambda group: (
                0 if group in live else 1,
                -int(rollups.get(group, {}).get("pending_files", 0) or 0),
                self._title_map.get(group, group).lower(),
            ),
        )
        for group in groups:
            rollup = rollups.get(group, {})
            active = live.get(group, {})
            progress = ""
            if active:
                progress = (
                    f"{fmt.progress_bar(int(active.get('progress', 0) or 0), max(int(active.get('total', 0) or 1), 1), width=10)} "
                    f"{int(active.get('progress', 0) or 0)}/{max(int(active.get('total', 0) or 1), 1)}"
                )
            table.add_row(
                self._title_map.get(group, group),
                active.get("status", "[#8c8c94]idle[/]"),
                progress,
                fmt.count(int(rollup.get("pending_files", 0) or 0)).rjust(6),
                fmt.count(int(rollup.get("complete_files", 0) or 0)).rjust(6),
                fmt.bytes_(int(rollup.get("remote_bytes", 0) or 0)),
                fmt.bytes_(int(rollup.get("local_bytes", 0) or 0)),
                key=group,
            )
        if groups:
            try:
                table.move_cursor(row=table.get_row_index(previous if previous in set(groups) else groups[0]))
            except Exception:
                pass

    async def action_refresh_now(self) -> None:
        await self._refresh()

    async def action_toggle_pause(self) -> None:
        group = self._cursor_group()
        if not group or not isinstance(self.app, GsqSyncApp):
            return
        await self.app.toggle_download_pause(group)
        await self._refresh()

    async def action_cancel_selected(self) -> None:
        group = self._cursor_group()
        if not group or not isinstance(self.app, GsqSyncApp):
            return
        await self.app.cancel_download(group)
        await self._refresh()

    def action_open_selected(self) -> None:
        group = self._cursor_group()
        if not group:
            return
        self.app.push_screen(
            PreviewBrowserScreen(
                sync_root=self.cfg.sync_root,
                cfg=self.cfg,
                store=self.store,
                client=self.client,
                group=group,
                group_title=self._title_map.get(group, group),
                group_uri=self._uri_map.get(group) or None,
            )
        )


class HomeScreen(Screen):
    # Bindings use priority=True so they still fire when DataTable has focus.
    BINDINGS = [
        Binding("d",      "app.open_downloads", "queue",       priority=True),
        Binding("enter",  "start",        "download",    priority=True),
        Binding("r",      "rescan",       "refresh",     priority=True),
        Binding("i",      "index_collection", "index",   priority=True),
        Binding("space",  "follow",       "follow",      priority=True),
        Binding("slash",  "search",       "filter",      priority=True),
        Binding("right",  "open_preview", "details",     priority=True),
        Binding("escape", "clear_filter", "clear",       priority=True, show=False),
    ]
    DEFAULT_CSS = """
    HomeScreen { background: $background; }

    #titlebar {
        dock: top; height: 1;
        background: $surface; color: $foreground;
    }

    #home-body {
        height: 1fr;
        padding: 1 2 0 2;
    }

    #table-pane {
        width: 1fr;
        min-width: 60;
        padding: 1 1 0 1;
        border: round $panel;
        background: $surface;
    }

    #detail-pane {
        width: 34;
        min-width: 30;
        margin-left: 1;
    }

    #table-kicker {
        color: $secondary;
        text-style: bold;
    }

    #table-subtitle {
        color: $text-muted;
        padding-bottom: 1;
    }
    #table-filter {
        display: none;
        margin: 0 0 1 0;
        background: $panel;
        color: $foreground;
        border: round $accent;
    }
    #table-filter.visible {
        display: block;
    }
    #catalogue-live {
        height: auto;
        padding-bottom: 1;
    }
    #catalogue-loading {
        width: 2;
        color: $secondary;
        margin-right: 1;
    }
    #catalogue-live-label {
        width: 1fr;
        color: $text-muted;
    }

    .card {
        padding: 1 2;
        border: round $panel;
        background: $surface;
    }

    #catalogue-card {
        height: auto;
        margin-bottom: 1;
    }

    #task-card {
        height: auto;
        margin-bottom: 1;
    }

    #detail-card {
        height: auto;
        margin-bottom: 1;
    }

    #activity {
        dock: bottom; height: 1;
        background: $background; color: $foreground; padding: 0 2;
    }

    Footer {
        background: $surface; color: $foreground;
    }
    Footer > .footer--key {
        color: $primary; text-style: bold;
        background: $surface;
    }
    Footer > .footer--description {
        color: $foreground;
        background: $surface;
    }
    Footer > .footer--highlight {
        background: $primary; color: $surface;
    }
    Footer > .footer--highlight-key {
        background: $primary; color: $surface; text-style: bold;
    }

    #types-table {
        height: 1fr;
        background: $background;
        padding: 0;
        scrollbar-size-vertical: 1;
        scrollbar-background: $background;
        scrollbar-background-hover: $background;
        scrollbar-background-active: $background;
        scrollbar-color: $primary-darken-3;
        scrollbar-color-hover: $primary-darken-2;
        scrollbar-color-active: $primary;
    }

    DataTable { background: $background; }
    DataTable > .datatable--cursor        { background: $primary;   color: $surface; text-style: bold; }
    DataTable > .datatable--cursor-fixed  { background: $primary;   color: $surface; }
    DataTable > .datatable--hover         { background: $panel; }
    DataTable > .datatable--header        { background: $surface;   color: $secondary; text-style: bold; }
    DataTable > .datatable--odd-row       { background: $background; }
    DataTable > .datatable--even-row      { background: $panel; }
    """

    def __init__(self, cfg: Config, stats: Stats, store: Store, client: CkanClient):
        super().__init__()
        self.cfg = cfg
        self.stats = stats
        self.store = store
        self.client = client
        self.engine = SyncEngine(cfg, store, client)
        self._groups: list[dict[str, Any]] = []
        self._local_rollups: dict[str, dict[str, Any]] = {}
        self._selected_group: str | None = None
        self._active_task: Any = None
        self._refresh_task: Any = None
        self._collection_refresh_task: Any = None
        self._bootstrap_task: Any = None
        self._rescan_task: Any = None
        self._catalogue_status = "[#8c8c94]Starting up…[/]"
        self._collection_refresh_status = "[#8c8c94]Waiting for catalogue[/]"
        self._collection_refresh_progress = {"total": 1, "done": 0}
        self._filter_query = ""
        self._recent_groups: list[str] = []
        self._recent_group_counts: dict[str, int] = {}
        self._recent_more_count = 0
        # Per-group last status-update timestamp — used to throttle phase-B UI.
        self._last_status_time: dict[str, float] = {}
        self._index_task: Any = None
        # Per-group phase state: {"pct": float, "label": str}
        self._group_phase: dict[str, dict[str, Any]] = {}

    def _say(self, msg: str) -> None:
        try:
            self.query_one("#activity", ActivityLine).message = msg
        except Exception:
            pass

    def _begin_task(self, key: str, label: str) -> None:
        new_tasks: dict[str, str] | None = None
        try:
            tb = self.query_one("#titlebar", TitleBar)
        except Exception:
            tb = None
        if tb is not None:
            new_tasks = {**tb.tasks, key: label}
            tb.tasks = new_tasks
        try:
            activity = self.query_one("#activity", ActivityLine)
            activity.tasks = new_tasks or {**activity.tasks, key: label}
        except Exception:
            pass

    def _end_task(self, key: str) -> None:
        new: dict[str, str] | None = None
        try:
            tb = self.query_one("#titlebar", TitleBar)
        except Exception:
            tb = None
        if tb is not None and key in tb.tasks:
            new = dict(tb.tasks)
            new.pop(key, None)
            tb.tasks = new
        try:
            activity = self.query_one("#activity", ActivityLine)
            current = dict(activity.tasks)
            current.pop(key, None)
            activity.tasks = current if new is None else new
        except Exception:
            pass

    def _count_markup(self, value: int, *, width: int = 7, color: str = "#ffffff") -> str:
        return f"[{color}]{fmt.count(value).rjust(width)}[/]"

    @staticmethod
    def _progress_cell(pct: float, label: str, width: int = 18) -> Text:
        """Return a Rich Text that renders as a filled progress bar behind the label."""
        from .palette import FG, PANEL, PRIMARY
        padded = f" {label} ".ljust(width)[:width]
        fill = int(round(pct * width))
        text = Text(no_wrap=True, overflow="ellipsis")
        text.append(padded[:fill], style=f"{FG} on {PRIMARY}")
        text.append(padded[fill:], style=f"{FG} on {PANEL}")
        return text

    def _group_meta(self, group_name: str | None) -> dict[str, Any] | None:
        if not group_name:
            return None
        return next((g for g in self._groups if g["name"] == group_name), None)

    def _group_uri(self, group_name: str | None) -> str | None:
        meta = self._group_meta(group_name)
        if meta is None:
            return None
        uri = meta.get("uri")
        return str(uri) if uri else None

    def _status_for_group(self, group_name: str) -> Text:
        # If a tracked phase state exists for this group, render a progress bar.
        phase = self._group_phase.get(group_name)
        if phase is not None:
            return self._progress_cell(float(phase.get("pct", 0.0)), phase.get("label", ""))

        local = self._local_rollups.get(group_name, {})
        pending = int(local.get("pending_files", 0) or 0)
        complete = int(local.get("complete_files", 0) or 0)
        if isinstance(self.app, GsqSyncApp):
            live = self.app.live_downloads.get(group_name)
            if live:
                return self._progress_cell(1.0, "active")
        if pending:
            return self._progress_cell(0.0, f"{fmt.count(pending)} queued")
        if complete:
            return self._progress_cell(1.0, f"{fmt.count(complete)} ready")
        return self._progress_cell(0.0, "catalogue only")

    def _mode_for_group(self, group_name: str) -> str:
        if group_name in self.cfg.followed_types:
            return "[#7aa2f7]auto[/]"
        return "[#8c8c94]manual[/]"

    def _make_kv_grid(self, title: str, rows: list[tuple[str, str]]) -> Table:
        grid = Table.grid(expand=True, padding=(0, 1))
        grid.add_column(style="#8c8c94", width=14, no_wrap=True)
        grid.add_column(style="#ffffff", ratio=1)
        for label, value in rows:
            grid.add_row(Text.from_markup(label), Text.from_markup(value))
        return Group(Text.from_markup(f"[bold #7aa2f7]{title}[/]"), grid)

    def _render_table_subtitle(self) -> None:
        try:
            subtitle = self.query_one("#table-subtitle", Static)
        except Exception:
            return
        if self._filter_query:
            subtitle.update(
                f"Filtering catalogue for [#7aa2f7]{self._filter_query}[/]. "
                "Press Esc to clear and return to the full list."
            )
            return
        if self._recent_groups:
            recent_label = (
                f"{len(self._recent_groups)} updated this week pinned first"
                f"{f' (+{self._recent_more_count} more)' if self._recent_more_count else ''}."
            )
        else:
            recent_label = "Recent CKAN updates will pin here after refresh."
        subtitle.update(
            f"{recent_label} Space follows, Enter downloads, Right opens details, D opens queue."
        )

    def _render_catalogue_card(self) -> None:
        try:
            card = self.query_one("#catalogue-card", Static)
        except Exception:
            return

        total_packages = sum(int(row.get("packages", 0) or 0) for row in self._local_rollups.values())
        total_ready = sum(int(row.get("complete_files", 0) or 0) for row in self._local_rollups.values())
        total_queued = sum(int(row.get("pending_files", 0) or 0) for row in self._local_rollups.values())

        card.update(
            self._make_kv_grid(
                "Catalogue",
                [
                    ("Catalogue cache", f"{fmt.count(len(self._groups))} report types"),
                    ("CKAN", self._catalogue_status),
                    (
                        "Recent week",
                        (
                            f"{fmt.count(len(self._recent_groups))} pinned"
                            f"{f' (+{self._recent_more_count} more)' if self._recent_more_count else ''}"
                        ),
                    ),
                    ("Downloads", "[#7aa2f7]Press D to open queue[/]"),
                    ("Local index", f"{fmt.count(total_packages)} packages"),
                    ("Ready files", fmt.count(total_ready)),
                    ("Queued files", fmt.count(total_queued)),
                ],
            )
        )

    def _render_task_card(self) -> None:
        try:
            card = self.query_one("#task-card", Static)
        except Exception:
            return
        live = self.app.live_downloads if isinstance(self.app, GsqSyncApp) else {}
        try:
            tasks = list(self.query_one("#titlebar", TitleBar).tasks.values())
        except Exception:
            tasks = []
        active = self._collection_refresh_progress
        total = max(int(active.get("total", 1) or 1), 1)
        done = max(int(active.get("done", 0) or 0), 0)
        bar = fmt.progress_bar(done, total, width=18)
        rows = [
            ("Refresh", self._collection_refresh_status),
            ("Progress", f"[#7aa2f7]{bar}[/] [#ffffff]{done}/{total}[/]"),
            ("Tasks", ", ".join(tasks[:2]) if tasks else "idle"),
            ("Live", f"{fmt.count(len(live))} downloads active" if live else "no downloads"),
        ]
        card.update(self._make_kv_grid("Tasks", rows))

    def _render_catalogue_live(self, status: str, active: bool) -> None:
        try:
            label = self.query_one("#catalogue-live-label", Static)
            spinner = self.query_one("#catalogue-loading", LoadingIndicator)
        except Exception:
            return
        label.update(status)
        spinner.display = active

    def _render_detail_card(self) -> None:
        try:
            card = self.query_one("#detail-card", Static)
        except Exception:
            return
        meta = self._group_meta(self._selected_group)
        if meta is None:
            card.update(
                self._make_kv_grid(
                    "Selection",
                    [
                        ("State", "No type selected"),
                        ("Hint", "Move through the table to inspect a report type."),
                    ],
                )
            )
            return

        local = self._local_rollups.get(meta["name"], {})
        remote_bytes = int(local.get("remote_bytes", 0) or 0)
        local_bytes = int(local.get("local_bytes", 0) or 0)
        follow_state = (
            "[#7aa2f7]followed[/]"
            if meta["name"] in self.cfg.followed_types
            else "[#8c8c94]manual only[/]"
        )
        last_scan = local.get("last_scan")
        card.update(
            self._make_kv_grid(
                meta.get("title") or meta["name"],
                [
                    ("Mode", follow_state),
                    ("Slug", meta["name"]),
                    ("Catalogue reports", fmt.count(int(meta.get("package_count", 0) or 0))),
                    ("Local packages", fmt.count(int(local.get("packages", 0) or 0))),
                    ("Remote size", fmt.bytes_(remote_bytes)),
                    ("Local size", fmt.bytes_(local_bytes)),
                    ("Ready files", fmt.count(int(local.get("complete_files", 0) or 0))),
                    ("Queued files", fmt.count(int(local.get("pending_files", 0) or 0))),
                    (
                        "Recent week",
                        (
                            f"[#7aa2f7]{fmt.count(self._recent_group_counts.get(meta['name'], 0))} changed[/]"
                            if meta["name"] in self._recent_groups
                            else "[#8c8c94]not pinned[/]"
                        ),
                    ),
                    ("Last refresh", fmt.ago(last_scan) if last_scan else "never"),
                ],
            )
        )

    def _render_selection_context(self) -> None:
        try:
            activity = self.query_one("#activity", ActivityLine)
        except Exception:
            return
        meta = self._group_meta(self._selected_group)
        if meta is None:
            activity.context = ""
            return
        local = self._local_rollups.get(meta["name"], {})
        activity.context = (
            f"[#8c8c94]{meta.get('title') or meta['name']}[/]  "
            f"[#4a4a52]•[/]  mode {self._mode_for_group(meta['name'])}  "
            f"[#4a4a52]•[/]  remote [#ffffff]{fmt.bytes_(int(local.get('remote_bytes', 0) or 0))}[/]  "
            f"[#4a4a52]•[/]  local [#ffffff]{fmt.bytes_(int(local.get('local_bytes', 0) or 0))}[/]"
        )

    def compose(self) -> ComposeResult:
        tb = TitleBar(str(self.cfg.sync_root))
        tb.stats = self.stats
        yield tb
        with Horizontal(id="home-body"):
            with Vertical(id="table-pane"):
                yield Static("Report Catalogue", id="table-kicker")
                yield Static(id="table-subtitle")
                yield Input(
                    placeholder="Filter report types by title or slug…",
                    id="table-filter",
                )
                with Horizontal(id="catalogue-live"):
                    yield LoadingIndicator(id="catalogue-loading")
                    yield Static(id="catalogue-live-label")
                yield DataTable(id="types-table", cursor_type="row", zebra_stripes=True)
            with Vertical(id="detail-pane"):
                yield Static(id="catalogue-card", classes="card")
                yield Static(id="task-card", classes="card")
                yield Static(id="detail-card", classes="card")
        yield ActivityLine(id="activity")
        yield Footer()

    async def on_mount(self) -> None:
        sounds.play("startup")
        table = self.query_one("#types-table", DataTable)
        table.add_column("", key="follow", width=3)
        table.add_column("Mode", key="mode", width=7)
        table.add_column("Type", key="type")
        table.add_column("Reports", key="count", width=8)
        table.add_column("Ready", key="ready", width=8)
        table.add_column("Queued", key="queued", width=8)
        table.add_column("Remote", key="remote", width=10)
        table.add_column("Local", key="local", width=10)
        table.add_column("Status", key="status", width=20)
        self._say(
            f"[#9ece6a]{voice.glyph('ok')}[/] ready. {motds.pick()}"
        )
        table.focus()
        self._render_table_subtitle()
        self.query_one("#detail-card", Static).update(
            "[bold #7aa2f7]Loading local index…[/]\n\n[#8c8c94]Gathering cached report types and local sync state.[/]"
        )
        self._render_catalogue_live("[#e0af68]Loading cached catalogue and local index…[/]", True)
        self._render_catalogue_card()
        self._render_task_card()
        self.call_after_refresh(self._resize_columns)
        self._bootstrap_task = self.run_worker(
            self._bootstrap_home(),
            exclusive=True,
            group="home-bootstrap",
        )

    async def on_unmount(self) -> None:
        for task in (
            self._bootstrap_task,
            self._refresh_task,
            self._active_task,
            self._collection_refresh_task,
            self._rescan_task,
        ):
            try:
                if task is not None:
                    task.cancel()
            except Exception:
                pass

    def on_resize(self, _) -> None:
        self.call_after_refresh(self._resize_columns)

    async def _bootstrap_home(self) -> None:
        await self._load_local_rollups()
        await self._load_cached_types()
        self._refresh_task = self.run_worker(
            self._refresh_types_from_ckan(),
            exclusive=True,
            group="catalogue-refresh",
        )

    def _resize_columns(self) -> None:
        try:
            table = self.query_one("#types-table", DataTable)
        except Exception:
            return
        width_map = {
            "follow": 3,
            "mode": 7,
            "count": 8,
            "ready": 8,
            "queued": 8,
            "remote": 10,
            "local": 10,
            "status": 20,
        }
        table_width = table.size.width or max(self.size.width - 42, 60)
        padding_budget = len(table.ordered_columns) * 2 + 4
        type_width = max(26, table_width - sum(width_map.values()) - padding_budget)
        for column in table.ordered_columns:
            key = column.key.value
            column.auto_width = False
            column.width = type_width if key == "type" else width_map.get(key, column.width)
        table.refresh(layout=True)

    async def _load_local_rollups(self, *, preserve_status: bool = False) -> None:
        self._local_rollups = await self.store.list_group_rollups()
        if not preserve_status:
            self._catalogue_status = "[#e0af68]Loading cached catalogue…[/]"
            self._render_catalogue_live("[#e0af68]Local index ready · loading cached catalogue…[/]", True)
        self._render_catalogue_card()
        self._render_task_card()
        if self._groups:
            self._render_types(self._raw_types())

    async def _load_cached_types(self) -> None:
        cached = await self.store.list_report_types()
        if not cached:
            self._catalogue_status = "[#e0af68]No cached catalogue yet · waiting for CKAN[/]"
            self._render_catalogue_live("[#e0af68]No cached catalogue found · checking CKAN…[/]", True)
            self._render_catalogue_card()
            self._say(f"[#8c8c94]{voice.glyph('skip')}[/] no cached types yet — fetching from CKAN...")
            self._render_detail_card()
            return
        self._catalogue_status = f"[#7aa2f7]Loaded {len(cached)} cached report types · checking CKAN[/]"
        self._render_catalogue_live(f"[#7aa2f7]Loaded {len(cached)} cached report types · checking CKAN…[/]", True)
        self._render_types(cached)
        self._queue_collection_refresh(cached)
        self._render_task_card()
        self._say(
            f"[#7aa2f7]{voice.glyph('ok')}[/] loaded {len(cached)} cached types "
            f"(refreshing from CKAN...)"
        )

    async def _refresh_types_from_ckan(self) -> None:
        self._begin_task("refresh-types", "refreshing report types from CKAN")
        self._catalogue_status = "[#e0af68]Refreshing live report types from CKAN…[/]"
        self._render_catalogue_live("[#e0af68]Refreshing live report types from CKAN…[/]", True)
        self._render_catalogue_card()
        try:
            try:
                async with self.client as c:
                    types = await c.list_report_types()
                    recent = await c.list_recent_report_types(days=7)
            except Exception as e:
                self._catalogue_status = "[#e0af68]Live CKAN refresh failed · using cached catalogue[/]"
                self._render_catalogue_live("[#e0af68]Live CKAN refresh failed · using cached catalogue[/]", False)
                self._render_catalogue_card()
                self._say(f"[#e0af68]{voice.glyph('warn')}[/] "
                          f"couldn't refresh types from CKAN: {e}")
                return
            self._recent_groups = [item["name"] for item in recent[:5]]
            self._recent_group_counts = {
                item["name"]: int(item.get("count", 0) or 0) for item in recent
            }
            self._recent_more_count = max(0, len(recent) - len(self._recent_groups))
            from datetime import datetime, timezone
            await self.store.replace_report_types(
                types,
                facet_field="georesource_report_type",
                now_iso=datetime.now(timezone.utc).isoformat(),
            )
            self._catalogue_status = f"[#9ece6a]Live catalogue ready · {len(types)} report types from CKAN[/]"
            self._render_catalogue_live(f"[#9ece6a]Live catalogue ready · {len(types)} report types from CKAN[/]", False)
            self._render_types(types)
            self._queue_collection_refresh(types)
            self._render_task_card()
            self._say(f"[#9ece6a]{voice.glyph('ok')}[/] "
                      f"refreshed {len(types)} types from CKAN")
            sounds.play("scan_done")
        finally:
            self._end_task("refresh-types")

    def _queue_collection_refresh(self, types: list[dict[str, Any]]) -> None:
        if self._collection_refresh_task is not None and not self._collection_refresh_task.is_finished:
            return
        if not types:
            return
        self._collection_refresh_task = self.run_worker(
            partial(self._refresh_collection_metadata, types),
            exclusive=True,
            group="collection-refresh",
            thread=True,
        )

    def _thread_call(self, fn: Any, *args: Any, **kwargs: Any) -> None:
        app = getattr(self, "app", None)
        if app is None:
            return
        try:
            app.call_from_thread(fn, *args, **kwargs)
        except Exception:
            pass

    def _refresh_collection_metadata(self, types: list[dict[str, Any]]) -> None:
        """Phase A — fast summary pass: one cheap CKAN count query per collection.

        Populates ``_group_phase`` with a progress-bar state and updates each
        row's status column as it goes. Does **not** download per-package data.
        """
        total = len(types)
        log = _logger.get("home")
        self._thread_call(
            self._begin_task, "refresh-collections",
            f"summarising collections 0/{total}",
        )
        self._thread_call(
            setattr, self, "_collection_refresh_status",
            f"[#e0af68]0/{total} summarised[/]",
        )
        self._thread_call(
            setattr, self, "_collection_refresh_progress",
            {"total": total, "done": 0},
        )
        self._thread_call(self._render_catalogue_card)
        self._thread_call(self._render_task_card)
        try:
            for index, item in enumerate(types, start=1):
                name = item["name"]
                title = item.get("title") or name

                # Mark as "summarising" before the network call.
                self._thread_call(
                    self._set_group_phase, name, 0.05, "summarising",
                )
                self._thread_call(
                    self._begin_task, "refresh-collections",
                    f"summarising {title} ({index}/{total})",
                )
                self._thread_call(
                    setattr, self, "_collection_refresh_status",
                    f"[#e0af68]{index - 1}/{total} summarised[/]  "
                    f"[#8c8c94]•[/]  querying [#ffffff]{title}[/]",
                )
                log.info("phase-A summary start %s (%s/%s)", name, index, total)
                try:
                    summary = self._fetch_collection_summary(name, item.get("uri"))
                    count = int(summary.get("count", 0) or 0)
                except Exception as exc:
                    log.warning("phase-A summary failed %s: %s", name, exc)
                    self._thread_call(
                        self._set_group_phase, name, 0.0, "summary error",
                    )
                    continue

                # Update the cached group meta with the CKAN-reported count.
                self._thread_call(self._update_group_count, name, count)
                self._thread_call(
                    self._set_group_phase, name, 1.0, "summary ready",
                )
                self._thread_call(
                    setattr, self, "_collection_refresh_status",
                    f"[#9ece6a]{index}/{total} summarised[/]  "
                    f"[#8c8c94]•[/]  last [#ffffff]{title}[/]",
                )
                self._thread_call(
                    setattr, self, "_collection_refresh_progress",
                    {"total": total, "done": index},
                )
                self._thread_call(self._refresh_group_row, name)
                self._thread_call(self._render_task_card)
                log.info("phase-A summary done %s (%s/%s)", name, index, total)
        finally:
            self._thread_call(
                setattr, self, "_collection_refresh_status",
                f"[#9ece6a]{total}/{total} collections summarised[/]",
            )
            self._thread_call(self._render_task_card)
            self._thread_call(self._end_task, "refresh-collections")

    def _fetch_collection_summary(
        self,
        group: str,
        group_uri: str | None,
    ) -> dict[str, Any]:
        """Issue one ``rows=0`` CKAN query and return ``{count, remote_bytes}``."""
        async def _run() -> dict[str, Any]:
            client = CkanClient()
            async with client:
                return await client.collection_summary(group=group, group_uri=group_uri)
        return asyncio.run(_run())

    def _set_group_phase(self, group: str, pct: float, label: str) -> None:
        """Update per-group phase state and refresh the status cell."""
        self._group_phase[group] = {"pct": pct, "label": label}
        cell = self._progress_cell(pct, label)
        try:
            table = self.query_one("#types-table", DataTable)
            table.update_cell(group, "status", cell)
        except Exception:
            pass

    def _update_group_count(self, group: str, count: int) -> None:
        """Patch the in-memory group meta with a fresh CKAN count."""
        for g in self._groups:
            if g["name"] == group:
                g["package_count"] = count
                break

    def _scan_collection_snapshot(
        self,
        group: str,
        group_uri: str | None,
        *,
        collection_index: int | None = None,
        collection_total: int | None = None,
    ) -> dict[str, Any]:
        """Phase B — full per-package index scan for a single collection.

        Progress is throttled to at most one UI update per second per group.
        """
        _last_ui: list[float] = [0.0]
        _THROTTLE = 1.0  # seconds

        def _maybe_update_row(pct: float, label: str, force: bool = False) -> None:
            now = time.monotonic()
            if force or (now - _last_ui[0]) >= _THROTTLE:
                _last_ui[0] = now
                self._thread_call(self._set_group_phase, group, pct, label)
                self._thread_call(self._render_task_card)

        def _progress(payload: dict[str, Any]) -> None:
            kind = payload.get("kind")
            if kind == "page":
                seen = int(payload.get("seen", 0) or 0)
                count = int(payload.get("count", 0) or 0)
                pct = (seen / count) if count > 0 else 0.0
                page_num = (seen // 1000) + 1
                total_pages = max((count + 999) // 1000, 1)
                label = f"indexing · p{page_num}/{total_pages}"
                # Force final update when done.
                is_final = count > 0 and seen + payload.get("page_size", 0) >= count
                _maybe_update_row(pct, label, force=is_final)

        async def _run_scan() -> dict[str, Any]:
            refresh_store = Store(self.cfg.sync_root)
            client = CkanClient()
            engine = SyncEngine(self.cfg, refresh_store, client)
            try:
                await refresh_store.init()
                async with client as _:
                    result = await engine.scan(group, group_uri=group_uri, progress=_progress)
                return {
                    "rollup": await refresh_store.get_group_rollup(group),
                    "scan": result,
                }
            finally:
                try:
                    await refresh_store.close()
                except Exception:
                    pass

        return asyncio.run(_run_scan())

    async def _index_collection(self, group: str) -> None:
        """Phase B — on-demand full index for a single collection."""
        log = _logger.get("home")
        group_uri = self._group_uri(group)
        meta = self._group_meta(group)
        title = (meta.get("title") or group) if meta else group

        self._set_group_phase(group, 0.05, "indexing…")
        self._begin_task("index", f"indexing {title}")
        self._say(f"[#7aa2f7]{voice.glyph('active')}[/] indexing {title}…")
        log.info("phase-B index start %s", group)
        try:
            snapshot = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self._scan_collection_snapshot(group, group_uri),
            )
            self._local_rollups[group] = snapshot["rollup"]
            self._set_group_phase(group, 1.0, "indexed")
            self._refresh_group_row(group)
            self._say(
                f"[#9ece6a]{voice.glyph('ok')}[/] "
                + voice.say(
                    "success", "scan_complete",
                    new=snapshot["scan"].new,
                    updated=snapshot["scan"].updated,
                )
            )
            sounds.play("new_reports" if snapshot["scan"].new > 0 else "scan_done")
            log.info("phase-B index done %s new=%s updated=%s", group, snapshot["scan"].new, snapshot["scan"].updated)
        except Exception as exc:
            log.warning("phase-B index failed %s: %s", group, exc)
            self._set_group_phase(group, 0.0, "index error")
            self._say(f"[#f7768e]{voice.glyph('err')}[/] {exc}")
            sounds.play("error")
        finally:
            self._end_task("index")

    async def action_index_collection(self) -> None:
        """Trigger a phase-B full index for the currently selected collection."""
        if not self._ensure_selection():
            self._say(
                f"[#e0af68]{voice.glyph('warn')}[/] pick a report type first"
            )
            return
        if self._index_task is not None and not self._index_task.is_finished:
            self._say(f"[#e0af68]{voice.glyph('warn')}[/] index already running")
            return
        group = self._selected_group
        self._index_task = self.run_worker(
            self._index_collection(group),
            exclusive=False,
            group="collection-index",
        )

    def _cursor_group(self) -> str | None:
        try:
            table = self.query_one("#types-table", DataTable)
            row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
            return row_key.value
        except Exception:
            return None

    def _render_types(self, types: list[dict], filter_q: str | None = None) -> None:
        from .palette import FG, FG_MUTED, PRIMARY, SECONDARY, SUCCESS, WARNING
        GREEN, PINK = SUCCESS, PRIMARY
        self._groups = [
            {
                "name": t["name"],
                "title": t.get("title"),
                "package_count": t.get("count", 0),
                "uri": t.get("uri"),
            }
            for t in types
        ]
        previous_selection = self._selected_group or self._cursor_group()

        q = (self._filter_query if filter_q is None else filter_q).strip().lower()
        followed_set = set(self.cfg.followed_types)
        recent_set = set(self._recent_groups)

        def _sort_key(t: dict) -> tuple:
            return (
                0 if t["name"] in recent_set else 1,
                0 if t["name"] in followed_set else 1,
                -int(t.get("count", 0) or 0),
                (t.get("title") or t["name"]).lower(),
            )

        rows = sorted(types, key=_sort_key)
        if q:
            rows = [t for t in rows
                    if q in (t.get("title") or "").lower()
                    or q in t["name"].lower()]

        table = self.query_one("#types-table", DataTable)
        table.clear(columns=False)

        for t in rows:
            local = self._local_rollups.get(t["name"], {})
            is_followed = t["name"] in followed_set
            is_recent = t["name"] in recent_set
            tick = f"[{GREEN}]▣[/]" if is_followed else f"[{FG_MUTED}]☐[/]"
            prefix = f"[{PINK}]●[/] " if is_recent else ""
            title = t.get("title") or t["name"]
            count = t.get("count", 0)
            table.add_row(
                f"{tick}",
                self._mode_for_group(t["name"]),
                f"{prefix}{title}",
                self._count_markup(int(count or 0), color=FG),
                self._count_markup(int(local.get("complete_files", 0) or 0), color=SECONDARY),
                self._count_markup(int(local.get("pending_files", 0) or 0), color=WARNING),
                fmt.bytes_(int(local.get("remote_bytes", 0) or 0)),
                fmt.bytes_(int(local.get("local_bytes", 0) or 0)),
                self._status_for_group(t["name"]),
                key=t["name"],
            )
        if rows:
            row_names = {row["name"] for row in rows}
            self._selected_group = previous_selection if previous_selection in row_names else rows[0]["name"]
            try:
                table.move_cursor(row=table.get_row_index(self._selected_group))
            except Exception:
                pass
        else:
            self._selected_group = None
        self._render_table_subtitle()
        self._render_catalogue_card()
        self._render_detail_card()
        self._render_selection_context()

    def _refresh_group_row(self, group: str) -> None:
        meta = self._group_meta(group)
        if meta is None:
            return
        local = self._local_rollups.get(group, {})
        from .palette import FG, FG_MUTED, PRIMARY, SECONDARY, SUCCESS, WARNING

        is_followed = group in set(self.cfg.followed_types)
        is_recent = group in set(self._recent_groups)
        tick = f"[{SUCCESS}]▣[/]" if is_followed else f"[{FG_MUTED}]☐[/]"
        prefix = f"[{PRIMARY}]●[/] " if is_recent else ""
        title = meta.get("title") or meta["name"]
        try:
            table = self.query_one("#types-table", DataTable)
            table.update_cell(group, "follow", tick)
            table.update_cell(group, "mode", self._mode_for_group(group))
            table.update_cell(group, "type", f"{prefix}{title}")
            table.update_cell(
                group,
                "count",
                self._count_markup(int(meta.get("package_count", 0) or 0), color=FG),
            )
            table.update_cell(
                group,
                "ready",
                self._count_markup(int(local.get("complete_files", 0) or 0), color=SECONDARY),
            )
            table.update_cell(
                group,
                "queued",
                self._count_markup(int(local.get("pending_files", 0) or 0), color=WARNING),
            )
            table.update_cell(group, "remote", fmt.bytes_(int(local.get("remote_bytes", 0) or 0)))
            table.update_cell(group, "local", fmt.bytes_(int(local.get("local_bytes", 0) or 0)))
            table.update_cell(group, "status", self._status_for_group(group))
        except Exception:
            pass
        if self._selected_group == group:
            self._render_detail_card()
            self._render_selection_context()

    def _set_row_status(self, group: str, status_markup: "str | Text",
                        ready: str | None = None,
                        queued: str | None = None,
                        local_bytes: str | None = None) -> None:
        # Resolve plain markup strings to Text so the bar always renders.
        if isinstance(status_markup, str):
            cell: "str | Text" = Text.from_markup(status_markup)
        else:
            cell = status_markup
        try:
            table = self.query_one("#types-table", DataTable)
            table.update_cell(group, "status", cell)
            if ready is not None:
                table.update_cell(group, "ready", ready)
            if queued is not None:
                table.update_cell(group, "queued", queued)
            if local_bytes is not None:
                table.update_cell(group, "local", local_bytes)
        except Exception:
            pass

    def on_data_table_row_highlighted(self, ev: DataTable.RowHighlighted) -> None:
        self._selected_group = ev.row_key.value if ev.row_key else None
        self._render_detail_card()
        self._render_selection_context()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "table-filter":
            return
        self._filter_query = event.value
        self._render_types(self._raw_types())

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "table-filter":
            return
        self.action_focus_list()

    def _ensure_selection(self) -> str | None:
        if self._selected_group:
            return self._selected_group
        self._selected_group = self._cursor_group()
        self._render_detail_card()
        self._render_selection_context()
        return self._selected_group

    async def action_start(self) -> None:
        if not self._ensure_selection():
            self._say(
                f"[#e0af68]{voice.glyph('warn')}[/] pick a report type first"
            )
            return
        try:
            async with self.client as _:
                plan = await self.engine.plan(self._selected_group, self.cfg.default_filters)
        except Exception as e:
            self._say(f"[#f7768e]{voice.glyph('err')}[/] {e}")
            return
        if plan.files == 0:
            self._say(f"[#9ece6a]{voice.glyph('ok')}[/] everything for {self._selected_group} is already up to date")
            sounds.play("scan_done")
            return
        self._active_task = self.run_worker(
            self._run(self._selected_group),
            exclusive=True,
            group="group-sync",
        )

    async def _run(self, group: str) -> None:
        filters = dict(self.cfg.default_filters)

        state = {"files_done": 0, "files_total": 0, "bytes_done": 0,
                 "cur_name": "", "cur_size": 0, "cur_done": 0}

        def _status_markup() -> str:
            pct = 0
            if state["cur_size"] > 0:
                pct = int(state["cur_done"] * 100 / state["cur_size"])
            bar = fmt.progress_bar(state["cur_done"], max(state["cur_size"], 1),
                                    width=10)
            return f"[#7aa2f7]{bar}[/] [#ffffff]{pct:>3}%[/]"

        def on_event(ev: Event) -> None:
            k, p = ev.kind, ev.payload
            if k == "file_started":
                state["cur_name"] = p.get("name", "?")
                state["cur_size"] = int(p.get("size", 0) or 0)
                state["cur_done"] = 0
                self._set_row_status(group, _status_markup())
                self._begin_task("sync",
                                 f"syncing {group}: {state['cur_name']}")
                if isinstance(self.app, GsqSyncApp):
                    self.app.set_live_download(
                        group,
                        scope=group,
                        status=f"[#e0af68]starting {state['cur_name']}[/]",
                        progress=0,
                        total=max(state["files_total"], 1),
                        remote_bytes=int(self._local_rollups.get(group, {}).get("remote_bytes", 0) or 0),
                        local_bytes=int(self._local_rollups.get(group, {}).get("local_bytes", 0) or 0),
                        pause_action=self.engine.pause,
                        resume_action=self.engine.resume,
                        cancel_action=(lambda: self._active_task.cancel()) if self._active_task is not None else None,
                        paused=False,
                    )
            elif k == "file_progress":
                state["cur_done"] = int(p.get("done", 0) or 0)
                self._set_row_status(group, _status_markup())
                if isinstance(self.app, GsqSyncApp):
                    pct = int(state["cur_done"] * 100 / max(state["cur_size"], 1))
                    self.app.set_live_download(
                        group,
                        scope=group,
                        status=f"[#7aa2f7]{state['cur_name']} · {pct}%[/]",
                        progress=state["files_done"],
                        total=max(state["files_total"], 1),
                        remote_bytes=int(self._local_rollups.get(group, {}).get("remote_bytes", 0) or 0),
                        local_bytes=int(self._local_rollups.get(group, {}).get("local_bytes", 0) or 0),
                    )
            elif k == "file_complete":
                state["files_done"] += 1
                state["bytes_done"] += int(p.get("bytes", 0) or 0)
                self._set_row_status(
                    group,
                    f"[#9ece6a]✓[/] [#ffffff]{state['files_done']} files[/]  "
                    f"[#8c8c94]{fmt.bytes_(state['bytes_done'])}[/]",
                    ready=self._count_markup(state["files_done"], color="#7aa2f7"),
                    local_bytes=fmt.bytes_(state["bytes_done"]),
                )
                self._say(
                    f"[#9ece6a]{voice.glyph('ok')}[/] "
                    f"{p.get('name', '?')} · {fmt.bytes_(p.get('bytes', 0))}"
                )
                if isinstance(self.app, GsqSyncApp):
                    self.app.set_live_download(
                        group,
                        scope=group,
                        status=f"[#7aa2f7]{state['files_done']} files downloaded[/]",
                        progress=state["files_done"],
                        total=max(state["files_total"], 1),
                        remote_bytes=int(self._local_rollups.get(group, {}).get("remote_bytes", 0) or 0),
                        local_bytes=state["bytes_done"],
                    )
            elif k == "file_error":
                self._set_row_status(group, "[#f7768e]✗ error[/]")
                self._say(f"[#f7768e]{voice.glyph('err')}[/] "
                          + voice.say("error", "download_failed",
                                      name=p.get('name', '?'),
                                      detail=str(p.get('err', '?'))))
                sounds.play("error")
                if isinstance(self.app, GsqSyncApp):
                    self.app.set_live_download(
                        group,
                        scope=group,
                        status="[#f7768e]download error[/]",
                        progress=state["files_done"],
                        total=max(state["files_total"], 1),
                        remote_bytes=int(self._local_rollups.get(group, {}).get("remote_bytes", 0) or 0),
                        local_bytes=state["bytes_done"],
                    )
            elif k == "batch_complete":
                self._set_row_status(
                    group,
                    f"[#9ece6a]✓ complete[/]",
                    ready=self._count_markup(int(p.get('count', 0) or 0), color="#7aa2f7"),
                    queued=self._count_markup(0, color="#8c8c94"),
                    local_bytes=fmt.bytes_(state["bytes_done"]),
                )
                self._say(f"[#9ece6a]{voice.glyph('done')}[/] "
                          + voice.say("success", "sync_complete",
                                      count=fmt.count(p.get('count', 0)),
                                      size=fmt.bytes_(p.get('bytes', 0)),
                                      elapsed=fmt.duration(p.get('elapsed_s', 0))))
                sounds.play("batch_done")

        self._begin_task("sync", f"syncing {group}")
        self._set_row_status(group, "[#e0af68]⟳ starting...[/]")
        try:
            state["files_total"] = (await self.engine.plan(group, filters)).files
            async with self.client as _:
                await self.engine.run(group, filters, on_event)
        except Exception as e:
            self._set_row_status(group, "[#f7768e]✗ failed[/]")
            self._say(f"[#f7768e]{voice.glyph('err')}[/] {e}")
            sounds.play("error")
        finally:
            await self._load_local_rollups()
            self._end_task("sync")
            if isinstance(self.app, GsqSyncApp):
                self.app.clear_live_download(group)

    async def action_rescan(self) -> None:
        if not self._ensure_selection():
            return
        if self._rescan_task is not None and not self._rescan_task.is_finished:
            self._say(f"[#e0af68]{voice.glyph('warn')}[/] refresh already running")
            return
        group = self._selected_group
        self._rescan_task = self.run_worker(
            partial(self._run_rescan, group),
            exclusive=True,
            group="group-rescan",
            thread=True,
        )

    def _run_rescan(self, group: str) -> None:
        self._thread_call(self._say, f"[#7aa2f7]{voice.glyph('active')}[/] {voice.say('status', 'scanning')}")
        self._thread_call(self._begin_task, "scan", f"scanning {group}")
        log = _logger.get("home")
        try:
            log.info("manual rescan start %s", group)
            snapshot = self._scan_collection_snapshot(group, self._group_uri(group))
            self._local_rollups[group] = snapshot["rollup"]
            self._thread_call(self._refresh_group_row, group)
            self._thread_call(
                self._say,
                f"[#9ece6a]{voice.glyph('ok')}[/] "
                + voice.say("success", "scan_complete",
                            new=snapshot["scan"].new, updated=snapshot["scan"].updated),
            )
            self._thread_call(sounds.play, "new_reports" if snapshot["scan"].new > 0 else "scan_done")
            log.info("manual rescan done %s", group)
        except Exception as e:
            log.warning("manual rescan failed %s: %s", group, e)
            self._thread_call(self._say, f"[#f7768e]{voice.glyph('err')}[/] {e}")
            self._thread_call(sounds.play, "error")
        finally:
            self._thread_call(self._end_task, "scan")

    def action_focus_list(self) -> None:
        try:
            self.query_one("#types-table", DataTable).focus()
        except Exception:
            pass

    def action_clear_filter(self) -> None:
        if not self._filter_query and not self.query_one("#table-filter", Input).has_focus:
            self.action_focus_list()
            return
        self._filter_query = ""
        field = self.query_one("#table-filter", Input)
        field.value = ""
        field.display = False
        self._render_types(self._raw_types())
        self.action_focus_list()

    def _raw_types(self) -> list[dict]:
        return [
            {"name": g["name"], "title": g.get("title"),
             "count": g.get("package_count", 0), "uri": g.get("uri")}
            for g in self._groups
        ]

    async def action_follow(self) -> None:
        if not self._ensure_selection():
            self._say(
                f"[#e0af68]{voice.glyph('warn')}[/] pick a report type first"
            )
            return
        g = self._selected_group
        followed = list(self.cfg.followed_types)
        if g in followed:
            followed.remove(g)
            msg = f"unfollowed {g}"
        else:
            followed.append(g)
            msg = f"following {g}"
        self.cfg = replace(self.cfg, followed_types=followed)
        save_config(self.cfg)
        self._render_types(self._raw_types())
        self._say(f"[#7aa2f7]{voice.glyph('ok')}[/] {msg}")
        sounds.play("click")

    def action_search(self) -> None:
        field = self.query_one("#table-filter", Input)
        field.display = True
        field.focus()

    def action_command_palette(self) -> None:
        self.action_search()

    def action_search_all(self) -> None:
        """Search across all report types, ignoring current highlight."""
        self.app.push_screen(
            SearchScreen(
                self.client,
                self.store,
                scope_group=None,
                scope_label="all types",
                scope_group_uri=None,
            ),
            self._after_search,
        )

    def _after_search(self, hit: SearchHit | None) -> None:
        if hit is None:
            return
        self._say(f"[#7aa2f7]{voice.glyph('new')}[/] opened: {hit.title}")
        # Jump to the group in the table if we have it
        if hit.group:
            table = self.query_one("#types-table", DataTable)
            try:
                row_idx = table.get_row_index(hit.group)
                table.move_cursor(row=row_idx)
                self._selected_group = hit.group
            except Exception:
                pass
        # Open the preview browser for the hit's type.
        title = next(
            (g.get("title") or g.get("name") for g in self._groups
             if g.get("name") == hit.group),
            hit.group or "report",
        )
        self.app.push_screen(
            PreviewBrowserScreen(
                sync_root=self.cfg.sync_root,
                cfg=self.cfg,
                store=self.store,
                client=self.client,
                group=hit.group or "",
                group_title=title,
                group_uri=self._group_uri(hit.group),
            )
        )

    def action_open_preview(self) -> None:
        if not self._ensure_selection():
            self._say(
                f"[#e0af68]{voice.glyph('warn')}[/] pick a report type first"
            )
            return
        sounds.play("click")
        title = next(
            (g.get("title") or g.get("name") for g in self._groups
             if g.get("name") == self._selected_group),
            self._selected_group,
        )
        self.app.push_screen(
            PreviewBrowserScreen(
                sync_root=self.cfg.sync_root,
                cfg=self.cfg,
                store=self.store,
                client=self.client,
                group=self._selected_group,
                group_title=title,
                group_uri=self._group_uri(self._selected_group),
            )
        )

class GsqSyncApp(App):
    TITLE = "gsq-sync"
    SUB_TITLE = "Queensland geoscience · CKAN mirror"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    App {
        background: $background;
        color: $foreground;
    }
    Screen {
        background: $background;
        color: $foreground;
    }
    Static, Label, Rule, Markdown {
        color: $foreground;
    }
    Footer {
        background: $surface;
        color: $foreground;
    }
    Input {
        background: $panel;
        color: $foreground;
        border: round $panel;
    }
    Input:focus {
        border: round $accent;
    }
    Button {
        background: $panel;
        color: $foreground;
    }
    Button.-primary {
        background: $primary;
        color: $surface;
        text-style: bold;
    }
    """

    # App-level quit — priority so it fires regardless of focused widget
    # or any Screen binding that might have caught the same key.
    BINDINGS = [
        Binding("d",       "open_downloads", "queue", show=True, priority=True),
        Binding("q",       "quit_now", "quit", show=True, priority=True),
        Binding("ctrl+c",  "quit_now", "quit", show=False, priority=True),
        Binding("ctrl+q",  "quit_now", "quit", show=False, priority=True),
    ]

    def action_quit_now(self) -> None:
        try:
            sounds.play("shutdown")
        except Exception:
            pass
        self.exit()

    def __init__(self, *, show_splash: bool = True) -> None:
        super().__init__()
        self.show_splash = show_splash
        self.cfg: Config = load_config()
        self.stats: Stats = load_stats()
        _logger.setup(self.cfg.sync_root)
        self.store = Store(self.cfg.sync_root)
        self.client = CkanClient()
        self.live_downloads: dict[str, dict[str, Any]] = {}

    def set_live_download(
        self,
        group: str,
        *,
        scope: str,
        status: str,
        progress: int,
        total: int,
        remote_bytes: int,
        local_bytes: int,
        pause_action: Any | None = None,
        resume_action: Any | None = None,
        cancel_action: Any | None = None,
        paused: bool | None = None,
    ) -> None:
        current = dict(self.live_downloads.get(group, {}))
        current.update(
            {
                "scope": scope,
                "status": status,
                "progress": progress,
                "total": total,
                "remote_bytes": remote_bytes,
                "local_bytes": local_bytes,
            }
        )
        if pause_action is not None:
            current["pause_action"] = pause_action
        if resume_action is not None:
            current["resume_action"] = resume_action
        if cancel_action is not None:
            current["cancel_action"] = cancel_action
        if paused is not None:
            current["paused"] = paused
        self.live_downloads[group] = current

    def clear_live_download(self, group: str) -> None:
        self.live_downloads.pop(group, None)

    async def toggle_download_pause(self, group: str) -> None:
        live = self.live_downloads.get(group)
        if not live:
            return
        paused = bool(live.get("paused", False))
        action = live.get("resume_action" if paused else "pause_action")
        if action is None:
            return
        result = action()
        if asyncio.iscoroutine(result):
            await result
        live["paused"] = not paused
        live["status"] = "[#e0af68]paused[/]" if not paused else "[#7aa2f7]resumed[/]"

    async def cancel_download(self, group: str) -> None:
        live = self.live_downloads.get(group)
        if not live:
            return
        action = live.get("cancel_action")
        if action is None:
            return
        live["status"] = "[#f7768e]cancelling[/]"
        result = action()
        if asyncio.iscoroutine(result):
            await result

    async def on_mount(self) -> None:
        # Install the shared app theme before mounting any screen so
        # all DEFAULT_CSS blocks can reference $primary / $surface / etc.
        from .palette import THEME as _APP_THEME
        self.register_theme(_APP_THEME)
        self.theme = "tokyo-night-black"

        await self.store.init()
        if self.show_splash:
            self.push_screen(SplashScreen(), lambda _result: self._after_splash())
        else:
            self._after_splash()

    def _after_splash(self) -> None:
        """Called when the splash is dismissed (by keypress after min-stay or timeout)."""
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

    def action_open_downloads(self) -> None:
        if not self.cfg.configured:
            return
        self.push_screen(DownloadsScreen(self.cfg, self.store, self.client))


def run() -> None:
    GsqSyncApp().run()
