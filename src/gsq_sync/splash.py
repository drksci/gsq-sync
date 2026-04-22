"""Eureka flag splash with a subtle animated launch card."""

from __future__ import annotations

import math

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Horizontal, Middle, Vertical
from textual.screen import Screen
from textual.widgets import LoadingIndicator, Static

from . import motds
from .palette import ACCENT, BG, FG, FG_DIM, FG_DISABLED, FG_MUTED, PRIMARY, SECONDARY, SURFACE

# ── the flag template ────────────────────────────────────────────────────────
# Horizontal aspect (flag is wider than tall) — 54 cols × 11 rows.
# Real Eureka flag is ~3:2, terminal cells are ~2:1 tall so we use ~5:1 cells.
#   B = blue field        W = white cross stroke       * = white 8-point star
_TEMPLATE: list[str] = [
    "BBBBBBBBBBBBBBBBBBBBBBBBBWWBBBBBBBBBBBBBBBBBBBBBBBBBBB",
    "BBBBBBBBBBBBBBBBBBBBBBBBBWWBBBBBBBBBBBBBBBBBBBBBBBBBBB",
    "BBBBBBBBBBBBBBBBBBBBBBBBB*WBBBBBBBBBBBBBBBBBBBBBBBBBBB",
    "BBBBB*BBBBBBBBBBBBBBBBBBBWWBBBBBBBBBBBBBBBBBB*BBBBBBBB",
    "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW",
    "WWWWWWWWWWWWWWWWWWWWWWWWW*WWWWWWWWWWWWWWWWWWWWWWWWWWWW",
    "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW",
    "BBBBB*BBBBBBBBBBBBBBBBBBBWWBBBBBBBBBBBBBBBBBB*BBBBBBBB",
    "BBBBBBBBBBBBBBBBBBBBBBBBB*WBBBBBBBBBBBBBBBBBBBBBBBBBBB",
    "BBBBBBBBBBBBBBBBBBBBBBBBBWWBBBBBBBBBBBBBBBBBBBBBBBBBBB",
    "BBBBBBBBBBBBBBBBBBBBBBBBBWWBBBBBBBBBBBBBBBBBBBBBBBBBBB",
]
_H = len(_TEMPLATE)
_W = len(_TEMPLATE[0])

# ── authentic Eureka colours ─────────────────────────────────────────────────
_NAVY = "#003d7a"
_WHITE = "#ffffff"

# ── animation knobs — subtle, no pole, no flutter trail ──────────────────────
_FRAME_COUNT = 12
_AMP = 1                   # subtle — 1-cell peak shift
_FRAME_MS = 180            # ~5.5 fps — gentle wave
_MIN_STAY_S = 0.75
_AUTO_CLOSE_S = 2.4
_STATUS_MS = 850


def _shift(row: int, frame: int) -> int:
    """Per-row horizontal shift for a given frame — clean sine wave."""
    phase = (frame / _FRAME_COUNT) * math.tau
    return int(round(math.sin(phase - row * 0.55) * _AMP))


def _build_frame(frame: int) -> Text:
    """Return one pre-rendered frame as a rich.text.Text at constant width.

    Each line carries an explicit background style so the terminal doesn't
    trim trailing cells — the widget stays at constant canvas width so the
    parent Center container doesn't re-anchor between frames.
    No pole, no flutter trail — just the flag gently drifting.
    """
    text = Text(no_wrap=True, overflow="ignore")
    for r, row in enumerate(_TEMPLATE):
        shift = _shift(r, frame)
        lead = " " * (_AMP + shift)
        trail = " " * (_AMP - shift)

        line = Text(style=f"on {BG}")
        line.append(lead)
        for ch in row:
            if ch == "B":
                line.append("█", style=_NAVY)
            elif ch == "W":
                line.append("█", style=_WHITE)
            elif ch == "*":
                line.append("✦", style=f"bold {_WHITE}")
            else:
                line.append(" ")
        line.append(trail)
        text.append_text(line)
        if r < _H - 1:
            text.append("\n")
    return text


_FRAMES: list[Text] = [_build_frame(i) for i in range(_FRAME_COUNT)]


class SplashScreen(Screen):
    """Short, lively launch screen that never traps the user."""

    BINDINGS = [
        Binding("space",  "close_splash", "continue", show=False, priority=True),
        Binding("enter",  "close_splash", "continue", show=False, priority=True),
        Binding("escape", "close_splash", "continue", show=False, priority=True),
        Binding("return", "close_splash", "continue", show=False, priority=True),
    ]

    DEFAULT_CSS = f"""
    SplashScreen {{ align: center middle; background: {BG}; }}
    #splash-shell {{
        width: 84;
        max-width: 92;
        padding: 1 3 2 3;
        border: round {PRIMARY};
        background: {SURFACE};
    }}
    #splash-stack {{ width: 1fr; height: auto; align: center middle; }}
    #flag {{ content-align: center middle; padding: 0 0 1 0; width: auto; }}
    #title {{
        color: {FG}; text-style: bold;
        content-align: center middle;
    }}
    #tagline {{
        color: {SECONDARY};
        content-align: center middle;
        padding-bottom: 1;
    }}
    #status-row {{
        height: auto;
        align-horizontal: center;
        align-vertical: middle;
        padding-top: 1;
    }}
    #loading {{
        width: 3;
        color: {ACCENT};
        margin-right: 1;
    }}
    #status {{
        color: {FG_DIM};
        content-align: center middle;
    }}
    #motd {{
        color: {PRIMARY};
        text-style: italic;
        content-align: center middle;
        text-align: center;
        padding-top: 1;
    }}
    #hint {{
        color: {FG_MUTED};
        content-align: center middle;
        text-align: center;
        padding-top: 1;
    }}
    #subhint {{
        color: {FG_DISABLED};
        content-align: center middle;
        text-align: center;
        padding-top: 1;
    }}
    """

    def __init__(self) -> None:
        super().__init__()
        self._frame = 0
        self._unlocked = False
        self._closing = False
        self._pending_close = False
        self._anim_timer = None
        self._status_timer = None
        self._status_index = 0
        self._status_lines = [
            "Opening the local mirror...",
            "Loading cached report types...",
            "Checking CKAN for fresh metadata...",
        ]

    def compose(self) -> ComposeResult:
        with Middle():
            with Vertical(id="splash-shell"):
                with Vertical(id="splash-stack"):
                    with Center():
                        yield Static(_FRAMES[0], id="flag")
                    with Center():
                        yield Static("GSQ Sync", id="title")
                    with Center():
                        yield Static(
                            "Queensland geoscience catalogue mirror",
                            id="tagline",
                        )
                    with Horizontal(id="status-row"):
                        yield LoadingIndicator(id="loading")
                        yield Static(self._status_lines[0], id="status")
                    with Center():
                        yield Static(motds.pick(), id="motd")
                    with Center():
                        yield Static(
                            "Loading cached data first, then moving into the live catalogue.",
                            id="hint",
                        )
                    with Center():
                        yield Static(
                            "Press any key or click to skip as soon as the screen unlocks.",
                            id="subhint",
                        )

    def on_mount(self) -> None:
        self._anim_timer = self.set_interval(_FRAME_MS / 1000, self._advance_frame)
        self._status_timer = self.set_interval(_STATUS_MS / 1000, self._advance_status)
        self.set_timer(_MIN_STAY_S, self._unlock)
        self.set_timer(_AUTO_CLOSE_S, self._close)

    def on_unmount(self) -> None:
        try:
            if self._anim_timer is not None:
                self._anim_timer.stop()
        except Exception:
            pass
        try:
            if self._status_timer is not None:
                self._status_timer.stop()
        except Exception:
            pass

    def _advance_frame(self) -> None:
        if self._closing:
            return
        self._frame = (self._frame + 1) % _FRAME_COUNT
        try:
            self.query_one("#flag", Static).update(_FRAMES[self._frame])
        except Exception:
            pass  # screen dismissed / widget gone — nothing to do

    def _advance_status(self) -> None:
        if self._closing:
            return
        self._status_index = (self._status_index + 1) % len(self._status_lines)
        try:
            self.query_one("#status", Static).update(self._status_lines[self._status_index])
        except Exception:
            pass

    def _unlock(self) -> None:
        self._unlocked = True
        try:
            self.query_one("#subhint", Static).update(
                "Press any key or click to continue, or wait for auto-start."
            )
        except Exception:
            pass
        if self._pending_close and not self._closing:
            self._close()

    def _close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.run_worker(self._do_dismiss, exclusive=True)

    async def _do_dismiss(self) -> None:
        await self.dismiss()

    def action_close_splash(self) -> None:
        self._request_close()

    def on_key(self, event) -> None:
        self._request_close()

    def on_mouse_down(self, event) -> None:
        self._request_close()

    def _request_close(self) -> None:
        if self._closing:
            return
        if self._unlocked:
            self._close()
            return
        self._pending_close = True
        try:
            self.query_one("#subhint", Static).update("Starting as soon as the splash unlocks...")
        except Exception:
            pass
