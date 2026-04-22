"""Eureka-flag ASCII splash screen.

Shown on launch, dismisses on keypress or after ~1.5s (whichever is later if a
background scan is still running).
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Middle
from textual.screen import Screen
from textual.widgets import Static

from . import motds

# Navy field with white cross and five stars.
FLAG = r"""
████████████████████████████████████████
█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█
█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█
█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓★▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█
█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█
█████████★██████████★█████████★█████████
█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█
█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓★▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█
█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█
█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█
████████████████████████████████████████
"""


def _colourise(flag: str) -> str:
    """Rich markup for the flag: navy field, white cross bars, gold stars."""
    out: list[str] = []
    for ch in flag:
        if ch == "█":
            out.append("[#002b5c]█[/]")
        elif ch == "▓":
            out.append("[#002b5c]▓[/]")
        elif ch == "★":
            out.append("[bold #ffe896]★[/]")
        else:
            out.append(ch)
    return "".join(out)


class SplashScreen(Screen):
    BINDINGS = [Binding("any", "dismiss", "continue")]
    DEFAULT_CSS = """
    SplashScreen {
        align: center middle;
        background: #eff1f5;
    }
    #flag { color: #002b5c; }
    #title { color: #002b5c; text-style: bold; padding: 1 0; }
    #motd { color: #4c4f69; padding: 1 0; text-style: italic; }
    #hint { color: #8c8fa1; padding: 1 0; }
    #footer { color: #9ca0b0; padding-top: 2; }
    """

    def compose(self) -> ComposeResult:
        with Middle():
            with Center():
                yield Static(_colourise(FLAG), id="flag")
            with Center():
                yield Static("G S Q   ·   S Y N C   v0.1", id="title")
            with Center():
                yield Static(
                    f'"we swear by the southern cross\n'
                    f' to stand truly by each other"  — 1854',
                    id="motto",
                )
            with Center():
                yield Static(motds.pick(), id="motd")
            with Center():
                yield Static("[ press any key ]", id="hint")
            with Center():
                yield Static(
                    "by d/rksci · [link=https://drksci.com]drksci.com[/link]",
                    id="footer",
                )

    def on_mount(self) -> None:
        # auto-dismiss after 8s if user idle
        self.set_timer(8.0, self.dismiss)

    def on_key(self) -> None:
        self.dismiss()
