"""ASCII/Markdown preview of downloaded documents.

Called from the TUI when the user highlights a report. Returns markdown
suitable for textual.widgets.Markdown.

Supported on-disk formats:
- .txt / .md / .json / .xml / .csv          → head lines directly
- .pdf                                        → pdftotext first N pages (if binary present)
- .docx                                       → unzip, extract w:t text
- .tif / .tiff / .jpg / .jpeg / .png          → header info + ascii-thumbnail via Pillow
- anything else                               → file info + hexdump head

Everything is lazy — only runs when the panel is refreshed. Safe to call on
partial downloads (returns "downloading..." if .part present).
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import format as fmt

PREVIEW_CHARS = 4000
PDF_PAGES = 3


def render(path: Path) -> str:
    """Return a markdown-formatted preview for the given file."""
    if path is None:
        return "_nothing selected_"
    if not path.exists():
        part = path.with_suffix(path.suffix + ".part")
        if part.exists():
            return (f"# {path.name}\n\n"
                    f"⏬ Still downloading — {fmt.bytes_(part.stat().st_size)} so far.")
        return f"# {path.name}\n\n_not on disk yet_"

    stat = path.stat()
    header = (
        f"# {path.name}\n\n"
        f"**Size:** {fmt.bytes_(stat.st_size)}  ·  "
        f"**Modified:** {fmt.absolute(__import__('datetime').datetime.fromtimestamp(stat.st_mtime))}  ·  "
        f"**Path:** `{path}`\n\n---\n\n"
    )

    ext = path.suffix.lower()
    try:
        if ext in (".txt", ".md", ".csv", ".log"):
            body = _head_text(path)
        elif ext == ".json":
            body = _head_json(path)
        elif ext == ".xml":
            body = _head_xml(path)
        elif ext == ".pdf":
            body = _pdf_text(path)
        elif ext == ".docx":
            body = _docx_text(path)
        elif ext in (".tif", ".tiff", ".png", ".jpg", ".jpeg", ".gif", ".bmp"):
            body = _image_info(path)
        else:
            body = _hexdump(path)
    except Exception as e:
        body = f"_couldn't render: {e}_"

    return header + body


def _head_text(path: Path, limit: int = PREVIEW_CHARS) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")[:limit]
    return f"```\n{text}\n```"


def _head_json(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")[:PREVIEW_CHARS * 2]
    try:
        obj = json.loads(raw)
        return f"```json\n{json.dumps(obj, indent=2)[:PREVIEW_CHARS]}\n```"
    except Exception:
        return f"```\n{raw[:PREVIEW_CHARS]}\n```"


def _head_xml(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")[:PREVIEW_CHARS * 2]
    try:
        root = ET.fromstring(raw + "</root>" if not raw.endswith(">") else raw)
        pretty = ET.tostring(root, encoding="unicode")[:PREVIEW_CHARS]
        return f"```xml\n{pretty}\n```"
    except Exception:
        return f"```xml\n{raw[:PREVIEW_CHARS]}\n```"


def _pdf_text(path: Path) -> str:
    import tempfile
    import sys

    pdftotext = shutil.which("pdftotext")
    pdfimages = shutil.which("pdfimages")
    sections: list[str] = []

    if pdftotext is None:
        sections.append(
            "_no `pdftotext` on PATH — install poppler "
            "(`brew install poppler` / `apt install poppler-utils`)_"
        )
    else:
        try:
            # Ensure path is a string and safe for subprocess on Windows
            path_str = str(path.resolve())
            # On Windows, use Path object resolved (no \\?\ prefix needed for subprocess)
            out = subprocess.run(
                [pdftotext, "-layout", "-l", str(PDF_PAGES), path_str, "-"],
                capture_output=True, text=True, timeout=10,
            )
            text = out.stdout[:PREVIEW_CHARS]
            sections.append(f"_first {PDF_PAGES} pages:_\n\n```\n{text}\n```")
        except subprocess.TimeoutExpired:
            sections.append("_pdftotext timed out_")
        except Exception as e:
            sections.append(f"_pdftotext failed: {e}_")

    if pdfimages is not None:
        try:
            with tempfile.TemporaryDirectory() as td:
                path_str = str(path.resolve())
                td_str = str(Path(td).resolve())
                # Use / on all platforms; tempfile is safe
                out_prefix = f"{td_str}/im"
                if sys.platform.startswith("win"):
                    # Windows paths; convert to proper format for pdfimages
                    out_prefix = f"{td_str}\\im"
                subprocess.run(
                    [pdfimages, "-l", str(PDF_PAGES), "-png", path_str, out_prefix],
                    capture_output=True, timeout=10,
                )
                imgs = sorted(Path(td).glob("im-*.png"))
                if imgs:
                    sections.append(f"### Images in first {PDF_PAGES} pages ({len(imgs)})")
                    for i, p in enumerate(imgs[:2], 1):
                        thumb = _ascii_thumb_from_bytes(p.read_bytes(), width=40)
                        sections.append(f"**image {i}:**\n\n{thumb}")
                    if len(imgs) > 2:
                        sections.append(f"_…+{len(imgs) - 2} more images_")
        except Exception:
            pass

    return "\n\n".join(sections) if sections else "_empty pdf_"


def _docx_text(path: Path) -> str:
    import re
    try:
        with zipfile.ZipFile(path) as z:
            with z.open("word/document.xml") as f:
                xml = f.read().decode("utf-8", errors="replace")
            media = [n for n in z.namelist() if n.startswith("word/media/")]
    except Exception as e:
        return f"_couldn't open docx: {e}_"

    sections: list[str] = []

    # 1. Body text (strip tables — rendered separately below)
    no_tables = re.sub(r"<w:tbl[\s>].*?</w:tbl>", "", xml, flags=re.DOTALL)
    words = re.findall(r"<w:t[^>]*>([^<]*)</w:t>", no_tables)
    text = " ".join(words)[:PREVIEW_CHARS]
    if text.strip():
        sections.append(f"```\n{text}\n```")

    # 2. Tables → markdown
    tbls = re.findall(r"<w:tbl[\s>].*?</w:tbl>", xml, flags=re.DOTALL)
    if tbls:
        sections.append(f"### Tables ({len(tbls)})")
        for i, tbl in enumerate(tbls[:3], 1):
            rendered = _docx_table_to_md(tbl)
            if rendered:
                sections.append(f"**Table {i}:**\n\n{rendered}")
        if len(tbls) > 3:
            sections.append(f"_…+{len(tbls) - 3} more tables_")

    # 3. Embedded images → ASCII thumbs
    if media:
        sections.append(f"### Images ({len(media)})")
        for i, m in enumerate(media[:2], 1):
            try:
                with zipfile.ZipFile(path) as z, z.open(m) as f:
                    data = f.read()
                thumb = _ascii_thumb_from_bytes(data, width=40)
                sections.append(f"**{Path(m).name}:**\n\n{thumb}")
            except Exception:
                sections.append(f"_{Path(m).name}: couldn't render_")
        if len(media) > 2:
            sections.append(f"_…+{len(media) - 2} more images_")

    return "\n\n".join(sections) if sections else "_empty doc_"


def _docx_table_to_md(tbl_xml: str) -> str:
    """Convert a single <w:tbl> blob to a minimal markdown table."""
    import re
    rows = re.findall(r"<w:tr[\s>].*?</w:tr>", tbl_xml, flags=re.DOTALL)
    if not rows:
        return ""
    rendered_rows: list[list[str]] = []
    for row in rows[:12]:  # cap at 12 rows
        cells = re.findall(r"<w:tc[\s>].*?</w:tc>", row, flags=re.DOTALL)
        row_cells: list[str] = []
        for cell in cells[:8]:  # cap at 8 cols
            words = re.findall(r"<w:t[^>]*>([^<]*)</w:t>", cell)
            txt = " ".join(words).strip()
            if len(txt) > 24:
                txt = txt[:21] + "…"
            row_cells.append(txt or " ")
        rendered_rows.append(row_cells)
    if not rendered_rows:
        return ""
    n_cols = max(len(r) for r in rendered_rows)
    rendered_rows = [r + [""] * (n_cols - len(r)) for r in rendered_rows]
    header = rendered_rows[0]
    sep = ["---"] * n_cols
    body = rendered_rows[1:]
    md = "| " + " | ".join(header) + " |\n"
    md += "| " + " | ".join(sep) + " |\n"
    for r in body:
        md += "| " + " | ".join(r) + " |\n"
    if len(rows) > 12:
        md += f"\n_…+{len(rows) - 12} more rows_\n"
    return md


def _image_info(path: Path) -> str:
    try:
        from PIL import Image
    except ImportError:
        return "_Pillow not installed — can't preview images_"
    try:
        with Image.open(path) as im:
            info = (f"**Format:** {im.format}  ·  "
                    f"**Size:** {im.width}×{im.height}  ·  "
                    f"**Mode:** {im.mode}\n\n")
            return info + _ascii_thumb(im)
    except Exception as e:
        return f"_couldn't open image: {e}_"


_CHARS = " .:-=+*#%@"


def _ascii_thumb(im, width: int = 40) -> str:
    """ASCII art thumbnail — kept small for console view."""
    from PIL import Image
    aspect = im.height / max(im.width, 1)
    height = max(1, int(width * aspect * 0.5))
    small = im.convert("L").resize((width, height), Image.LANCZOS)
    px = small.load()
    out = []
    for y in range(height):
        row = []
        for x in range(width):
            v = px[x, y]
            row.append(_CHARS[min(len(_CHARS) - 1, v * len(_CHARS) // 256)])
        out.append("".join(row))
    return "```\n" + "\n".join(out) + "\n```"


def _ascii_thumb_from_bytes(data: bytes, width: int = 40) -> str:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            return _ascii_thumb(im, width=width)
    except Exception as e:
        return f"_couldn't render image: {e}_"


def list_report_files(sync_root: Path, group: str, package_id: str) -> list[Path]:
    """List files on disk for a given report, ordered by size."""
    d = sync_root / group / package_id
    if not d.exists():
        return []
    out = sorted(
        (p for p in d.iterdir()
         if p.is_file() and p.suffix not in (".part", ".json", ".txt")),
        key=lambda p: p.stat().st_size,
        reverse=True,
    )
    return out


def _hexdump(path: Path, bytes_limit: int = 512) -> str:
    with open(path, "rb") as f:
        chunk = f.read(bytes_limit)
    lines = []
    for off in range(0, len(chunk), 16):
        row = chunk[off:off + 16]
        hex_part = " ".join(f"{b:02x}" for b in row)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        lines.append(f"{off:08x}  {hex_part:<48}  {ascii_part}")
    return f"_binary — first {bytes_limit} bytes:_\n\n```\n" + "\n".join(lines) + "\n```"
