"""Cross-platform filesystem utilities: sanitization, long paths, collision handling."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Optional

# Characters illegal on Windows NTFS (+ NUL, leading/trailing whitespace)
WINDOWS_ILLEGAL = re.compile(r'[\x00-\x1f:<>"|?*]')
# Unix is mostly permissive; forward slash is the only true blocker
UNIX_ILLEGAL = re.compile(r'[\x00/]')


def sanitize_filename(filename: str, *, preserve_ext: bool = True) -> str:
    """Remove filesystem-unsafe characters from a filename.

    Args:
        filename: Original filename (may contain CKAN's problematic chars).
        preserve_ext: If True, keep the extension and sanitize only the basename.

    Returns:
        Safe filename (extension preserved if requested).

    On Windows (NTFS), removes: : < > " ? * and control chars.
    On Unix, removes: NUL and forward slash (permissive otherwise).
    Always removes leading/trailing whitespace.
    """
    if not filename:
        return "file"

    # Strip leading/trailing whitespace
    filename = filename.strip()

    if preserve_ext:
        # Split basename from extension(s)
        parts = filename.rsplit(".", 1)
        basename = parts[0]
        ext = ("." + parts[1]) if len(parts) > 1 else ""
    else:
        basename = filename
        ext = ""

    # Apply platform-specific sanitization
    if sys.platform.startswith("win"):
        basename = WINDOWS_ILLEGAL.sub("_", basename)
    else:
        basename = UNIX_ILLEGAL.sub("_", basename)

    # Collapse consecutive underscores
    basename = re.sub(r"_+", "_", basename).strip("_")

    # Fallback if sanitization removed everything
    if not basename:
        basename = "file"

    return basename + ext


def detect_long_path(path: Path) -> bool:
    r"""Check if a path exceeds Windows MAX_PATH (260 chars).

    Returns True if the path string is >= 260 characters, indicating
    that it may fail on Windows without long-path support or \\?\ prefix.
    """
    return len(str(path)) >= 260


def add_long_path_prefix(path: Path) -> Path | str:
    r"""Return a Windows long-path prefixed version of the path (\\?\...).

    On non-Windows platforms, returns the path unchanged.
    On Windows, returns the string with \\?\ prefix for absolute paths only.
    """
    if not sys.platform.startswith("win"):
        return path

    abs_path = str(path.resolve())
    if len(abs_path) >= 260:
        # Add \\?\ prefix to enable long-path support
        return f"\\\\?\\{abs_path}"
    return abs_path


def handle_case_collision(dest: Path) -> Path:
    """Handle case-sensitive collisions on case-insensitive filesystems.

    If *dest* would collide with an existing file differing only by case
    (e.g., CKAN serves both "Report.pdf" and "report.pdf"), append
    ".1", ".2", etc. to the stem before the extension.

    Args:
        dest: Target path that might collide.

    Returns:
        A safe path with a numeric suffix if needed, otherwise *dest*.
    """
    if not dest.exists():
        return dest

    # Check if there's a case-sensitive collision
    parent = dest.parent
    # On case-insensitive systems (macOS APFS, Windows NTFS),
    # checking if any sibling matches case-insensitively is complex.
    # For now, use a simple collision counter.

    stem = dest.stem
    suffix = dest.suffix
    counter = 1

    while True:
        new_dest = parent / f"{stem}.{counter}{suffix}"
        if not new_dest.exists():
            return new_dest
        counter += 1
        if counter > 1000:
            # Safeguard against infinite loops
            raise RuntimeError(f"Too many collisions for {dest}")
