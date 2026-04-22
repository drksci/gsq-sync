"""Keyword search overlay.

Default source: CKAN (Solr full-text across title/description/tags/extras).
Toggle with Ctrl+L for local-only (only files already on disk).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container
from textual.screen import ModalScreen
from textual.widgets import Input, ListItem, ListView, Static

from . import format as fmt
from . import sounds, voice


@dataclass
class SearchHit:
    kind: str  # "package" | "resource"
    group: str
    package_id: str
    title: str
    subtitle: str

    @property
    def display(self) -> str:
        return f"[bold]{self.title}[/]  [dim]{self.subtitle}[/]"


class SearchScreen(ModalScreen[SearchHit | None]):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "close"),
        Binding("ctrl+l", "toggle_source", "ckan ↔ local"),
        Binding("down", "cursor_down", "next"),
        Binding("up", "cursor_up", "prev"),
    ]
    DEFAULT_CSS = """
    SearchScreen { align: center top; background: rgba(0,0,0,0.5); }
    #box {
        width: 90; max-height: 30; padding: 1 2; margin-top: 3;
        background: #eff1f5; border: tall #1e66f5;
    }
    #source { color: #1e66f5; padding-bottom: 1; text-style: bold; }
    #search-input { margin-bottom: 1; }
    #results { height: 22; background: #eff1f5; }
    ListItem { padding: 0 1; }
    ListItem.--highlight { background: #bcc0cc; }
    #hint { color: #8c8fa1; padding-top: 1; }
    """

    def __init__(self, client: Any, store: Any,
                 scope_group: str | None = None,
                 scope_label: str | None = None) -> None:
        super().__init__()
        self.client = client
        self.store = store
        self.scope_group = scope_group
        self.scope_label = scope_label or "all types"
        self._debounce_task: asyncio.Task | None = None
        self._hits: list[SearchHit] = []
        self._source = "ckan"  # or "local"

    def compose(self) -> ComposeResult:
        with Container(id="box"):
            yield Static(self._source_banner(), id="source")
            yield Input(placeholder="type to search (full-text) · esc close · ctrl+L local",
                        id="search-input")
            yield ListView(id="results")
            yield Static("", id="hint")

    def _source_banner(self) -> str:
        src = "CKAN (live catalogue)" if self._source == "ckan" else "Local (downloaded only)"
        return f"🔍  {src}  ·  scope: {self.scope_label}"

    def on_mount(self) -> None:
        sounds.play("confirm_open")
        self.query_one("#search-input", Input).focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        if self._debounce_task and not self._debounce_task.done():
            self._debounce_task.cancel()
        self._debounce_task = asyncio.create_task(self._debounced(event.value))

    async def _debounced(self, keyword: str) -> None:
        try:
            await asyncio.sleep(0.25)  # ckan needs more debounce than local
        except asyncio.CancelledError:
            return
        await self._run_search(keyword)

    async def _run_search(self, keyword: str) -> None:
        results_widget = self.query_one("#results", ListView)
        hint = self.query_one("#hint", Static)

        if not keyword.strip():
            await results_widget.clear()
            hint.update("[dim]type at least 2 characters…[/]")
            return

        try:
            if self._source == "ckan":
                self._hits = await self._search_ckan(keyword)
            else:
                self._hits = await self._search_local(keyword)
        except Exception as e:
            hint.update(f"[#d20f39]search failed: {e}[/]")
            return

        await results_widget.clear()
        if not self._hits:
            hint.update(f"[dim]{voice.say('empty', 'no_reports')}[/]")
            return
        hint.update(f"[dim]{len(self._hits)} hits  ·  enter to open[/]")
        for h in self._hits:
            results_widget.append(ListItem(Static(h.display)))
        results_widget.index = 0

    async def _search_ckan(self, keyword: str) -> list[SearchHit]:
        result = await self.client.search_packages(
            group=self.scope_group, q=keyword, rows=40,
        )
        hits: list[SearchHit] = []
        for pkg in result.get("results", []):
            groups = pkg.get("groups", [])
            group_name = groups[0].get("name") if groups else ""
            hits.append(SearchHit(
                kind="package",
                group=group_name,
                package_id=pkg.get("id", ""),
                title=pkg.get("title") or pkg.get("name", ""),
                subtitle=(
                    f"[{group_name or '—'}]  "
                    f"{len(pkg.get('resources', []))} files  ·  "
                    f"{fmt.ago(pkg.get('metadata_modified'))}"
                ),
            ))
        return hits

    async def _search_local(self, keyword: str) -> list[SearchHit]:
        packages = await self.store.search_packages(
            keyword, group=self.scope_group, limit=30)
        resources = await self.store.search_resources(
            keyword, group=self.scope_group, limit=20)
        hits: list[SearchHit] = []
        for p in packages:
            hits.append(SearchHit(
                kind="package",
                group=p.get("group_name", ""),
                package_id=p["id"],
                title=p.get("title") or p["id"],
                subtitle=f"[local · {p.get('group_name', '—')}]  "
                         f"{fmt.ago(p.get('metadata_modified'))}",
            ))
        for r in resources:
            hits.append(SearchHit(
                kind="resource",
                group=r.get("group_name", ""),
                package_id=r.get("package_id", ""),
                title=r.get("filename") or "—",
                subtitle=f"[local file · {r.get('group_name', '—')}]  "
                         f"{fmt.bytes_(r.get('size', 0))}",
            ))
        return hits

    def action_toggle_source(self) -> None:
        self._source = "local" if self._source == "ckan" else "ckan"
        self.query_one("#source", Static).update(self._source_banner())
        kw = self.query_one("#search-input", Input).value
        asyncio.create_task(self._run_search(kw))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        idx = event.list_view.index or 0
        if 0 <= idx < len(self._hits):
            sounds.play("click")
            self.dismiss(self._hits[idx])

    def on_input_submitted(self, event: Input.Submitted) -> None:
        results = self.query_one("#results", ListView)
        idx = results.index or 0
        if 0 <= idx < len(self._hits):
            sounds.play("click")
            self.dismiss(self._hits[idx])

    def action_cursor_down(self) -> None:
        self.query_one("#results", ListView).action_cursor_down()

    def action_cursor_up(self) -> None:
        self.query_one("#results", ListView).action_cursor_up()
