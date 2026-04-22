"""First-run setup screen — pick sync folder, confirm, save.

Shown on first launch (Config.configured == False) or after --reset-config.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Container, Horizontal, Middle, Vertical
from textual.screen import Screen
from textual.widgets import Button, Input, Label, Static

from . import sounds, voice
from .config import Config, default_sync_root, save_config


class SetupScreen(Screen[Config]):
    BINDINGS = [Binding("escape", "app.quit", "quit")]
    DEFAULT_CSS = """
    SetupScreen { align: center middle; background: #eff1f5; }
    #box { width: 72; padding: 2 3; border: tall #1e66f5; background: #eff1f5; }
    #title { text-style: bold; color: #1e66f5; padding-bottom: 1; }
    #blurb { color: #4c4f69; padding-bottom: 1; }
    #label { color: #4c4f69; padding-top: 1; }
    #hint { color: #8c8fa1; padding-top: 1; }
    #status { color: #40a02b; padding-top: 1; }
    #warn { color: #df8e1d; padding-top: 1; }
    Input { margin: 1 0; }
    Button { margin: 0 1; }
    """

    def __init__(self, current: Config) -> None:
        super().__init__()
        self.current = current
        self._path = str(current.sync_root if current.sync_root else default_sync_root())

    def compose(self) -> ComposeResult:
        with Container(id="box"):
            yield Label("Righto, fresh install ay.", id="title")
            yield Static(
                "Pick where ya want ya reports saved cunt. Can change it later.\n"
                "Report types'll get their own subfolder automatically "
                "(e.g. {root}/queensland-government-mining-journal/).",
                id="blurb",
            )
            yield Label("Sync folder:", id="label")
            yield Input(value=self._path, placeholder=str(default_sync_root()), id="path")
            yield Static(
                "Defaults are sensible. If the folder doesn't exist, she'll "
                "be made. Plenty of room recommended — full catalogue is TB-scale, "
                "but filters keep it tractable.",
                id="hint",
            )
            yield Static("", id="status")
            with Horizontal():
                yield Button(voice.say("button", "confirm"), id="ok", variant="primary")
                yield Button(voice.say("button", "quit"), id="quit")

    def on_mount(self) -> None:
        sounds.play("startup")
        self.query_one("#path", Input).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        sounds.play("click")
        if event.button.id == "quit":
            self.app.exit()
            return
        self._confirm()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._confirm()

    def _confirm(self) -> None:
        path_str = self.query_one("#path", Input).value.strip()
        if not path_str:
            self._warn("Empty path cunt — pick somewhere.")
            return
        path = Path(path_str).expanduser().resolve()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except PermissionError:
            self._warn(voice.say("error", "permission_denied", path=str(path)))
            sounds.play("error")
            return
        except OSError as e:
            self._warn(f"Can't use that path: {e}")
            sounds.play("error")
            return
        # Verify writable with a sentinel file
        sentinel = path / ".gsqsync-write-test"
        try:
            sentinel.write_text("ok")
            sentinel.unlink()
        except Exception as e:
            self._warn(f"Path isn't writable: {e}")
            sounds.play("error")
            return
        cfg = replace(self.current, sync_root=path, configured=True)
        save_config(cfg)
        sounds.play("success")
        self.dismiss(cfg)

    def _warn(self, msg: str) -> None:
        self.query_one("#status", Static).update(f"[bold #df8e1d]{msg}[/]")
