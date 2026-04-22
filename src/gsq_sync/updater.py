"""Self-update via GitHub Releases.

On launch:
  1. If a staged binary exists at {app_data}/update/<binary>.new, swap it
     into place (atomic rename) and re-exec.
  2. Otherwise, async-check latest release tag. If newer, download the
     platform-appropriate asset into the staging dir. Surface a toast in
     the TUI saying "update ready — restart to apply".

No external updater frameworks. Cross-platform (win/mac/linux).
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.request import Request, urlopen

from . import logger as _logger

REPO = os.environ.get("GSQ_SYNC_REPO", "drksci/gsq-sync")
API = f"https://api.github.com/repos/{REPO}/releases/latest"
UA = "gsq-sync-updater/0.1 (+https://drksci.com)"

log = _logger.get("updater")


@dataclass(frozen=True)
class ReleaseInfo:
    tag: str
    version: str  # "0.1.2" — tag with 'v' stripped
    asset_url: str
    asset_name: str
    size: int


def _platform_asset_suffix() -> str | None:
    system = platform.system()
    arch = platform.machine().lower()
    if system == "Darwin":
        return "macos-arm64" if arch in ("arm64", "aarch64") else "macos-x64"
    if system == "Windows":
        return "windows-x64"
    if system == "Linux":
        return "linux-arm64" if "aarch" in arch or arch == "arm64" else "linux-x64"
    return None


def _current_version() -> str:
    try:
        from importlib.metadata import version
        return version("gsq-sync")
    except Exception:
        return "0.0.0"


def _parse_semver(s: str) -> tuple[int, ...]:
    parts = s.lstrip("v").split(".")
    out: list[int] = []
    for p in parts:
        digits = "".join(ch for ch in p if ch.isdigit())
        out.append(int(digits) if digits else 0)
    while len(out) < 3:
        out.append(0)
    return tuple(out[:3])


def fetch_latest() -> ReleaseInfo | None:
    """Hit the GH API, return the latest release info for this platform."""
    import ssl

    suffix = _platform_asset_suffix()
    if suffix is None:
        log.debug("unknown platform, skipping update check")
        return None
    try:
        req = Request(API, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
        # On Windows, SSL cert verification can fail without certifi.
        # Create an SSL context that accepts system certs.
        context = ssl.create_default_context()
        try:
            # Try to load certifi certs if available
            import certifi
            context.load_verify_locations(certifi.where())
        except (ImportError, FileNotFoundError):
            # certifi not available or its certs not found; use system defaults
            pass
        with urlopen(req, timeout=5, context=context) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        log.debug("release check failed: %s", e)
        return None

    tag = data.get("tag_name", "")
    for asset in data.get("assets", []):
        name = asset.get("name", "")
        if suffix in name:
            return ReleaseInfo(
                tag=tag,
                version=tag.lstrip("v"),
                asset_url=asset["browser_download_url"],
                asset_name=name,
                size=asset.get("size", 0),
            )
    log.debug("no matching asset for %s in %s", suffix, tag)
    return None


def is_newer(info: ReleaseInfo) -> bool:
    return _parse_semver(info.version) > _parse_semver(_current_version())


def _staging_dir() -> Path:
    from .config import app_data_dir
    d = app_data_dir() / "update"
    d.mkdir(parents=True, exist_ok=True)
    return d


def download(info: ReleaseInfo, on_progress=None) -> Path:
    import ssl
    import sys

    dst = _staging_dir() / info.asset_name
    tmp = dst.with_suffix(dst.suffix + ".part")
    req = Request(info.asset_url, headers={"User-Agent": UA})

    # Same SSL context setup as fetch_latest
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(certifi.where())
    except (ImportError, FileNotFoundError):
        pass

    with urlopen(req, timeout=30, context=context) as r, open(tmp, "wb") as out:
        total = int(r.headers.get("Content-Length", info.size or 0))
        done = 0
        while True:
            chunk = r.read(1 << 15)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if on_progress:
                on_progress(done, total)

    # Use os.replace with proper Windows path handling if needed
    dst_str = str(dst.resolve())
    tmp_str = str(tmp.resolve())
    if sys.platform.startswith("win") and (len(dst_str) >= 260 or len(tmp_str) >= 260):
        if len(dst_str) >= 260:
            dst_str = f"\\\\?\\{dst_str}"
        if len(tmp_str) >= 260:
            tmp_str = f"\\\\?\\{tmp_str}"
        os.replace(tmp_str, dst_str)
    else:
        tmp.replace(dst)

    log.info("downloaded update: %s (%d bytes)", dst, dst.stat().st_size)
    return dst


def _installed_exe() -> Path | None:
    """Path to the running binary — works under pyinstaller onefile and plain."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return None


def apply_pending() -> bool:
    """Swap any staged binary into place on startup. Returns True if updated."""
    current = _installed_exe()
    if current is None:
        return False  # dev install — pip handles updates
    staging = _staging_dir()
    for candidate in staging.glob("gsq-sync*"):
        if candidate.suffix == ".part":
            continue
        try:
            backup = current.with_suffix(current.suffix + ".old")
            if backup.exists():
                backup.unlink(missing_ok=True)
            # On Windows, cannot replace a running exe. Queue via companion script.
            if sys.platform.startswith("win"):
                _schedule_windows_swap(candidate, current)
                return True

            # On Unix-like systems: atomic swap
            current_str = str(current.resolve())
            backup_str = str(backup.resolve())
            candidate_str = str(candidate.resolve())

            shutil.move(current_str, backup_str)
            shutil.move(candidate_str, current_str)
            current.chmod(0o755)
            backup.unlink(missing_ok=True)
            log.info("applied update: %s -> %s", candidate.name, current.name)
            # Re-exec with same args
            os.execv(current_str, [current_str, *sys.argv[1:]])
        except Exception as e:
            log.warning("failed to apply update: %s", e)
            return False
    return False


def _schedule_windows_swap(new_exe: Path, current: Path) -> None:
    """Windows can't replace the running exe — spawn a batch helper."""
    bat = _staging_dir() / "swap.bat"
    bat.write_text(
        f"""@echo off
:retry
move /y "{current}" "{current}.old" >nul 2>&1
if errorlevel 1 (timeout /t 1 /nobreak >nul & goto retry)
move /y "{new_exe}" "{current}" >nul
del "{current}.old" >nul 2>&1
start "" "{current}"
del "%~f0" >nul 2>&1
""",
        encoding="utf-8",
    )
    import subprocess
    subprocess.Popen(["cmd", "/c", "start", "", str(bat)],
                     creationflags=0x08000000)  # CREATE_NO_WINDOW
    sys.exit(0)


def check_and_stage() -> ReleaseInfo | None:
    """Full flow: check, download if newer, leave staged for next launch."""
    info = fetch_latest()
    if info is None or not is_newer(info):
        return None
    try:
        download(info)
        return info
    except Exception as e:
        log.warning("update download failed: %s", e)
        return None


if __name__ == "__main__":
    info = fetch_latest()
    if info is None:
        print("no release found")
    else:
        print(f"latest: {info.tag}  asset: {info.asset_name}  size: {info.size}")
        print(f"current: {_current_version()}  newer: {is_newer(info)}")
