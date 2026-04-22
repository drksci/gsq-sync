"""BibTeX + index.xlsx emitter.

Writes per-package .bibtex.txt files, per-resource .meta.json sidecars,
and a full index.xlsx across the sync root.
"""

from __future__ import annotations

import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ── BibTeX ────────────────────────────────────────────────────────────────────


def write_bibtex(package: dict[str, Any], dest: Path) -> Path:
    """Write a BibTeX @techreport entry for *package*.

    Returns the path of the written file
    (``{dest}/{package_id}.bibtex.txt``).
    """
    dest.mkdir(parents=True, exist_ok=True)

    pkg_id: str = package.get("id", "unknown")
    title: str = package.get("title", "Untitled")
    url: str = package.get("url", f"https://geoscience.data.qld.gov.au/dataset/{pkg_id}")
    modified: str = package.get("metadata_modified", "")
    year = modified[:4] if len(modified) >= 4 else str(datetime.now(timezone.utc).year)

    # Author: prefer maintainer, then organization, then generic.
    author = (
        package.get("maintainer")
        or package.get("author")
        or "Geological Survey of Queensland"
    )

    note_parts = []
    if modified:
        note_parts.append(f"Dataset last modified {modified[:10]}")
    note_parts.append("Accessed via gsq-sync")

    entry = (
        f"@techreport{{{pkg_id},\n"
        f"  author      = {{{author}}},\n"
        f"  title       = {{{{{title}}}}},\n"
        f"  institution = {{Geological Survey of Queensland}},\n"
        f"  year        = {{{year}}},\n"
        f"  url         = {{{url}}},\n"
        f"  note        = {{{'; '.join(note_parts)}}},\n"
        f"}}\n"
    )

    out = dest / f"{pkg_id}.bibtex.txt"
    out.write_text(entry, encoding="utf-8")
    return out


# ── .meta.json ────────────────────────────────────────────────────────────────


def write_meta_json(resource: dict[str, Any], etag: str | None, path: Path) -> Path:
    """Write a ``.meta.json`` sidecar next to *path*.

    Computes SHA-256 of the file if it exists.
    Returns the sidecar path.
    """
    sha: str | None = None
    size: int | None = None

    if path.exists():
        size = path.stat().st_size
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        sha = h.hexdigest()

    # Always use UTC timezone for durable timestamps
    meta = {
        "resource_id": resource.get("id"),
        "filename": path.name,
        "etag": etag,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "size": size,
        "sha256": sha,
    }

    sidecar = path.with_suffix(path.suffix + ".meta.json")
    sidecar.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return sidecar


# ── index.xlsx ────────────────────────────────────────────────────────────────


def write_index_xlsx(store: Any, sync_root: Path) -> Path:
    """Build ``{sync_root}/index.xlsx`` with three tabs.

    Tabs:
    - **Reports** — one row per package.
    - **Files** — one row per resource.
    - **Retrieval Log** — scan_log history.

    Uses the shared Catppuccin Latte theme at the project root when importable;
    falls back to sensible plain xlsxwriter formatting.
    """
    import asyncio

    # Gather data synchronously by running coroutines.
    async def _fetch() -> tuple[list[dict], list[dict], list[dict]]:
        packages = await store.list_all_packages()
        resources = await store.list_all_resources()
        scan_log = await store.list_scan_log()
        return packages, resources, scan_log

    packages, resources, scan_log = asyncio.get_event_loop().run_until_complete(_fetch())

    out = sync_root / "index.xlsx"
    theme = _load_theme()

    import xlsxwriter

    wb = xlsxwriter.Workbook(str(out), {"strings_to_urls": False})

    if theme:
        _write_with_theme(wb, theme, packages, resources, scan_log)
    else:
        _write_plain(wb, packages, resources, scan_log)

    wb.close()
    return out


def _load_theme() -> Any:
    """Try to import the shared theme module; return None on failure."""
    import importlib.util
    import sys

    # Look for theme.py relative to a few likely locations.
    candidates = [
        Path(__file__).parent.parent.parent.parent / "theme.py",  # project root
    ]
    for candidate in candidates:
        if candidate.exists():
            spec = importlib.util.spec_from_file_location("gsq_theme", candidate)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules["gsq_theme"] = mod
                spec.loader.exec_module(mod)  # type: ignore[union-attr]
                return mod
    return None


# ── xlsx writers ──────────────────────────────────────────────────────────────

_PKG_COLS = ["id", "group_name", "title", "metadata_modified", "bibtex_written"]
_RES_COLS = [
    "id", "package_id", "group_name", "filename", "size",
    "etag", "url", "state", "bytes_written", "fetched_at",
    "error_count", "last_error",
]
_LOG_COLS = ["ts", "group_name", "new", "updated", "removed"]


def _write_plain(
    wb: Any,
    packages: list[dict],
    resources: list[dict],
    scan_log: list[dict],
) -> None:
    """Plain xlsxwriter output without theme."""
    import xlsxwriter

    bold = wb.add_format({"bold": True, "bg_color": "#EFF1F5", "border": 1})
    cell = wb.add_format({"border": 1})
    date_fmt = wb.add_format({"border": 1, "num_format": "yyyy-mm-dd hh:mm"})

    def add_sheet(
        name: str,
        cols: list[str],
        rows: list[dict],
    ) -> None:
        ws = wb.add_worksheet(name)
        ws.freeze_panes(1, 0)
        for c, col in enumerate(cols):
            ws.write(0, c, col.replace("_", " ").title(), bold)
        for r, row in enumerate(rows, 1):
            for c, col in enumerate(cols):
                ws.write(r, c, row.get(col), cell)
        ws.autofit()

    add_sheet("Reports", _PKG_COLS, packages)
    add_sheet("Files", _RES_COLS, resources)
    add_sheet("Retrieval Log", _LOG_COLS, scan_log)


def _write_with_theme(
    wb: Any,
    theme: Any,
    packages: list[dict],
    resources: list[dict],
    scan_log: list[dict],
) -> None:
    """Theme-aware xlsxwriter output using Catppuccin Latte palette."""
    tn: dict[str, str] = getattr(theme, "TN", {})
    tab_colors: dict[str, str] = getattr(theme, "TAB_COLORS", {})

    def fmt(**kwargs: Any) -> Any:
        return wb.add_format(kwargs)

    header_fmt = fmt(
        bold=True,
        bg_color=tn.get("mantle", "#EFF1F5"),
        font_color=tn.get("fg", "#000000"),
        border=1,
        border_color=tn.get("border", "#DCE0E8"),
    )
    cell_fmt = fmt(
        font_color=tn.get("fg", "#000000"),
        border=1,
        border_color=tn.get("border", "#DCE0E8"),
    )
    zebra_fmt = fmt(
        font_color=tn.get("fg", "#000000"),
        bg_color=tn.get("zebra", "#F7F8FA"),
        border=1,
        border_color=tn.get("border", "#DCE0E8"),
    )
    state_complete = fmt(
        font_color=tn.get("green", "#40A02B"),
        border=1,
        border_color=tn.get("border", "#DCE0E8"),
    )
    state_error = fmt(
        font_color=tn.get("red", "#D20F39"),
        border=1,
        border_color=tn.get("border", "#DCE0E8"),
    )

    def add_sheet(
        name: str,
        cols: list[str],
        rows: list[dict],
        tab_key: str = "",
    ) -> None:
        ws = wb.add_worksheet(name)
        if tab_key and tab_key in tab_colors:
            ws.set_tab_color(tab_colors[tab_key])
        ws.freeze_panes(1, 0)
        for c, col in enumerate(cols):
            ws.write(0, c, col.replace("_", " ").title(), header_fmt)
        for r, row in enumerate(rows, 1):
            row_fmt = zebra_fmt if r % 2 == 0 else cell_fmt
            for c, col in enumerate(cols):
                val = row.get(col)
                # Highlight state column.
                if col == "state":
                    if val == "complete":
                        ws.write(r, c, val, state_complete)
                    elif val == "error":
                        ws.write(r, c, val, state_error)
                    else:
                        ws.write(r, c, val, row_fmt)
                else:
                    ws.write(r, c, val, row_fmt)
        ws.autofit()

    add_sheet("Reports", _PKG_COLS, packages, tab_key="glance")
    add_sheet("Files", _RES_COLS, resources, tab_key="files")
    add_sheet("Retrieval Log", _LOG_COLS, scan_log, tab_key="glossary")
