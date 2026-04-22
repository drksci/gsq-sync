"""Windows 95-era sound effects for cheap dopamine.

Cross-platform playback: macOS (afplay), Windows (winsound), Linux (aplay/paplay).
Silently no-ops if a WAV is missing or the platform has no player — sounds are
flavour, never load-bearing.

WAVs live at src/gsq_sync/assets/sounds/*.wav and ship with the package.
Sourced from archive.org/Microsoft public Win95 media.

Expected filenames (drop any subset; missing ones just stay quiet):
  tada.wav          sync / batch success
  chimes.wav        generic notification (new reports found)
  ding.wav          gentle alert (rescan done)
  chord.wav         error / warning
  recycle.wav       delete
  startup.wav       splash screen
  shutdown.wav      quit
  notify.wav        confirm dialog open
  click.wav         button press
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from importlib.resources import as_file, files
from pathlib import Path


_CACHE: Path | None = None


def _asset_path(fname: str) -> Path | None:
    """Resolve a packaged WAV to a filesystem path.

    Works across: dev layout, wheel install, pyinstaller one-file. For zipped
    installs, materialises to a process-lifetime temp dir on first access.
    """
    global _CACHE
    # 1. Regular filesystem — by far the hot path (dev, wheel, pyinstaller --onedir)
    local = Path(__file__).parent / "assets" / "sounds" / fname
    if local.is_file():
        return local
    # 2. importlib.resources — works even in zipped installs
    try:
        ref = files("gsq_sync").joinpath("assets/sounds").joinpath(fname)
        if ref.is_file():
            if _CACHE is None:
                import tempfile
                _CACHE = Path(tempfile.mkdtemp(prefix="gsq-sync-sounds-"))
            target = _CACHE / fname
            if not target.exists():
                with as_file(ref) as src:
                    target.write_bytes(Path(src).read_bytes())
            return target
    except (FileNotFoundError, ModuleNotFoundError):
        pass
    return None

# Logical event → filename. Keeps callers decoupled from asset names.
EVENTS = {
    "startup":       "startup.wav",
    "shutdown":      "shutdown.wav",
    "success":       "tada.wav",
    "batch_done":    "tada.wav",
    "new_reports":   "chimes.wav",
    "scan_done":     "ding.wav",
    "notify":        "notify.wav",
    "error":         "chord.wav",
    "warning":       "chord.wav",
    "delete":        "recycle.wav",
    "click":         "click.wav",
    "confirm_open":  "notify.wav",
}


def _enabled() -> bool:
    return os.environ.get("GSQ_SYNC_MUTE") != "1"


def _resolve(event: str) -> Path | None:
    fname = EVENTS.get(event)
    if not fname:
        return None
    return _asset_path(fname)


def _play_blocking(path: Path) -> None:
    """Play WAV file on the platform's audio system. Never blocks UI (runs in background thread)."""
    try:
        if sys.platform == "darwin":
            # macOS: afplay is always available
            subprocess.run(["afplay", str(path)], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=30)
        elif sys.platform.startswith("win"):
            # Windows: winsound is in stdlib
            try:
                import winsound
                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
            except (ImportError, RuntimeError):
                # winsound not available or failed; silently continue
                pass
        else:
            # Linux: try paplay (PulseAudio), then aplay (ALSA), then play (SoX)
            player = shutil.which("paplay") or shutil.which("aplay") or shutil.which("play")
            if player:
                subprocess.run([player, str(path)], check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=30)
    except (subprocess.TimeoutExpired, Exception):
        pass  # sound is flavour, never load-bearing


def play(event: str) -> None:
    """Fire-and-forget playback in a background thread. Never raises."""
    if not _enabled():
        return
    path = _resolve(event)
    if path is None:
        return
    threading.Thread(target=_play_blocking, args=(path,), daemon=True).start()


def available() -> dict[str, bool]:
    """Report which events have their WAV asset present."""
    return {event: _resolve(event) is not None for event in EVENTS}


if __name__ == "__main__":
    import json
    print(json.dumps(available(), indent=2))
