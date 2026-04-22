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
from textual.containers import Container, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Input, ListItem, ListView, LoadingIndicator, Static

from . import format as fmt
from .palette import FG_MUTED, PRIMARY, SECONDARY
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
        kind = "Report type" if self.kind == "package" else "Downloaded file"
        return (
            f"[bold]{self.title}[/]\n"
            f"[{SECONDARY}]{kind}[/]  [{FG_MUTED}]{self.subtitle}[/]"
        )


class SearchScreen(ModalScreen[SearchHit | None]):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "close"),
        Binding("ctrl+l", "toggle_source", "ckan ↔ local"),
        Binding("enter", "choose_result", "open"),
        Binding("down", "cursor_down", "next"),
        Binding("up", "cursor_up", "prev"),
    ]
    DEFAULT_CSS = """
    SearchScreen { align: center top; background: rgba(0,0,0,0.75); }
    #box {
        width: 104; max-height: 36; padding: 1 2 2 2; margin-top: 2;
        background: $surface; border: round $primary;
    }
    #title {
        color: $foreground;
        text-style: bold;
        padding-bottom: 1;
    }
    #blurb {
        color: $fg-dim;
        padding-bottom: 1;
    }
    #toolbar {
        height: auto;
        align-vertical: middle;
        padding-bottom: 1;
    }
    #source {
        width: 1fr;
        color: $secondary;
        text-style: bold;
    }
    #scope {
        color: $primary;
        text-style: bold;
        padding-right: 1;
    }
    #loading {
        width: 3;
        color: $accent;
    }
    #search-input {
        margin-bottom: 1;
        background: $panel;
        color: $foreground;
        border: round $accent;
    }
    #search-input:focus { border: round $primary; }
    #results {
        height: 22;
        background: $background;
        border: round $panel;
    }
    ListItem {
        padding: 0 1;
        height: auto;
        color: $foreground;
        background: $background;
    }
    ListItem.--highlight { background: $panel; }
    ListItem.--highlight Static { color: $foreground; }
    #hint {
        color: $text-muted;
        padding-top: 1;
        text-style: italic;
        min-height: 2;
    }
    """

    def __init__(self, client: Any, store: Any,
                 scope_group: str | None = None,
                 scope_label: str | None = None,
                 scope_group_uri: str | None = None) -> None:
        super().__init__()
        self.client = client
        self.store = store
        self.scope_group = scope_group
        self.scope_label = scope_label or "all types"
        self.scope_group_uri = scope_group_uri
        self._debounce_task: asyncio.Task | None = None
        self._hits: list[SearchHit] = []
        self._source = "ckan"  # or "local"
        self._search_token = 0

    def compose(self) -> ComposeResult:
        with Container(id="box"):
            yield Static("Search report types and downloaded files", id="title")
            yield Static(
                "Live search checks the CKAN catalogue. Local search limits results to what is already on disk.",
                id="blurb",
            )
            with Horizontal(id="toolbar"):
                yield Static(self._source_banner(), id="source")
                yield Static(self._scope_banner(), id="scope")
                yield LoadingIndicator(id="loading")
            yield Input(
                placeholder="Search titles, descriptions, tags, or local filenames...",
                id="search-input",
            )
            yield ListView(id="results")
            yield Static(
                "Type at least 2 characters. Ctrl+L switches source. Enter opens the highlighted result.",
                id="hint",
            )

    def _source_banner(self) -> str:
        if self._source == "ckan":
            return "Source: live CKAN catalogue"
        return "Source: local mirror only"

    def _scope_banner(self) -> str:
        return f"Scope: {self.scope_label}"

    def on_mount(self) -> None:
        sounds.play("confirm_open")
        self.query_one("#loading", LoadingIndicator).display = False
        self.query_one("#search-input", Input).focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        self._search_token += 1
        if self._debounce_task and not self._debounce_task.done():
            self._debounce_task.cancel()
        self._debounce_task = asyncio.create_task(
            self._debounced(event.value, self._search_token)
        )

    async def _debounced(self, keyword: str, token: int) -> None:
        try:
            await asyncio.sleep(0.3 if self._source == "ckan" else 0.15)
        except asyncio.CancelledError:
            return
        if token != self._search_token:
            return
        await self._queue_search(keyword, token)

    async def _queue_search(self, keyword: str, token: int) -> None:
        results_widget = self.query_one("#results", ListView)
        hint = self.query_one("#hint", Static)
        query = keyword.strip()

        if not query:
            self._set_loading(False)
            await results_widget.clear()
            hint.update("[dim]Start typing to search the catalogue or your downloaded files.[/]")
            return
        if len(query) < 2:
            self._set_loading(False)
            await results_widget.clear()
            hint.update("[dim]Keep going - use at least 2 characters for a useful search.[/]")
            return

        source_label = "live CKAN" if self._source == "ckan" else "local mirror"
        hint.update(f"[{PRIMARY}]Searching {source_label}...[/]")
        self._set_loading(True)
        self.run_worker(
            self._search_and_render(query, token),
            group="search",
            exclusive=True,
        )

    async def _search_and_render(self, keyword: str, token: int) -> None:
        results_widget = self.query_one("#results", ListView)
        hint = self.query_one("#hint", Static)

        try:
            if self._source == "ckan":
                self._hits = await self._search_ckan(keyword)
            else:
                self._hits = await self._search_local(keyword)
        except asyncio.CancelledError:
            return
        except Exception as e:
            hint.update(f"[#f7768e]search failed: {e}[/]")
            self._set_loading(False)
            return
        finally:
            if token == self._search_token:
                self._set_loading(False)

        if token != self._search_token:
            return

        await results_widget.clear()
        if not self._hits:
            source_label = "live catalogue" if self._source == "ckan" else "local mirror"
            hint.update(f"[dim]No matches in the {source_label}. Try a broader keyword.[/]")
            return
        hint.update(
            f"[dim]{len(self._hits)} matches  ·  Enter opens  ·  Ctrl+L switches source[/]"
        )
        for h in self._hits:
            results_widget.append(ListItem(Static(h.display, expand=True)))
        results_widget.index = 0

    async def _search_ckan(self, keyword: str) -> list[SearchHit]:
        result = await self.client.search_packages(
            group=self.scope_group, group_uri=self.scope_group_uri, q=keyword, rows=40,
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
                    f"{group_name or 'ungrouped'}  ·  "
                    f"{len(pkg.get('resources', []))} files  ·  "
                    f"updated {fmt.ago(pkg.get('metadata_modified'))}"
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
                subtitle=(
                    f"{p.get('group_name', 'ungrouped')}  ·  "
                    f"local package  ·  updated {fmt.ago(p.get('metadata_modified'))}"
                ),
            ))
        for r in resources:
            hits.append(SearchHit(
                kind="resource",
                group=r.get("group_name", ""),
                package_id=r.get("package_id", ""),
                title=r.get("filename") or "—",
                subtitle=(
                    f"{r.get('group_name', 'ungrouped')}  ·  "
                    f"local file  ·  {fmt.bytes_(r.get('size', 0))}"
                ),
            ))
        return hits

    def action_toggle_source(self) -> None:
        self._source = "local" if self._source == "ckan" else "ckan"
        sounds.play("click")
        self.query_one("#source", Static).update(self._source_banner())
        self.query_one("#scope", Static).update(self._scope_banner())
        kw = self.query_one("#search-input", Input).value
        self._search_token += 1
        asyncio.create_task(self._queue_search(kw, self._search_token))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        idx = event.list_view.index or 0
        if 0 <= idx < len(self._hits):
            sounds.play("click")
            self.dismiss(self._hits[idx])

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.action_choose_result()

    def action_choose_result(self) -> None:
        results = self.query_one("#results", ListView)
        idx = results.index or 0
        if 0 <= idx < len(self._hits):
            sounds.play("click")
            self.dismiss(self._hits[idx])

    def action_cursor_down(self) -> None:
        self.query_one("#results", ListView).action_cursor_down()

    def action_cursor_up(self) -> None:
        self.query_one("#results", ListView).action_cursor_up()

    def _set_loading(self, loading: bool) -> None:
        self.query_one("#loading", LoadingIndicator).display = loading
