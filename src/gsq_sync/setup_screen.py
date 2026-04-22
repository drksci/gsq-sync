"""First-run setup screen — pick sync folder, confirm, save.

Shown on first launch (Config.configured == False) or after --reset-config.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Input, Label, Static

from . import sounds, voice
from .config import Config, default_sync_root, save_config


class SetupScreen(Screen[Config]):
    BINDINGS = [Binding("escape", "app.quit", "quit")]
    DEFAULT_CSS = """
    SetupScreen { align: center middle; background: $background; }
    #box {
        width: 92; max-width: 96; padding: 1 3 2 3;
        border: round $primary; background: $surface;
    }
    #eyebrow {
        color: $secondary;
        text-style: bold;
        padding-bottom: 1;
    }
    #title {
        text-style: bold;
        color: $foreground;
        padding-bottom: 1;
    }
    #blurb {
        color: $fg-dim;
        padding-bottom: 1;
    }
    #facts {
        layout: grid;
        grid-size: 2;
        grid-columns: 16 1fr;
        grid-gutter: 0 1;
        margin: 1 0;
        padding: 1 2;
        border: round $panel;
        background: $background;
    }
    .fact-label {
        color: $text-muted;
        text-style: bold;
        text-align: right;
    }
    .fact-value { color: $foreground; height: auto; }
    #label {
        color: $secondary;
        padding-top: 1;
        text-style: bold;
    }
    #path-row {
        height: auto;
        align-vertical: middle;
    }
    #path {
        width: 1fr;
        margin: 1 1 0 0;
        background: $panel;
        color: $foreground;
        border: round $accent;
    }
    #path:focus { border: round $primary; }
    #default {
        width: 16;
        margin-top: 1;
    }
    #hint {
        color: $text-muted;
        padding-top: 1;
        text-style: italic;
    }
    #status {
        padding-top: 1;
        min-height: 2;
        color: $text-muted;
    }
    #actions { padding-top: 1; }
    Button {
        margin-right: 1;
        background: $panel;
        color: $foreground;
    }
    Button.-primary { background: $primary; color: $surface; text-style: bold; }
    """

    def __init__(self, current: Config) -> None:
        super().__init__()
        self.current = current
        self._path = str(current.sync_root if current.sync_root else default_sync_root())

    def compose(self) -> ComposeResult:
        default_path = str(default_sync_root())
        with Container(id="box"):
            yield Static("FIRST RUN", id="eyebrow")
            yield Label("Choose where gsq-sync should keep its local mirror", id="title")
            yield Static(
                "We will use this folder for downloaded report files, the cached "
                "catalogue, and the local index used by the app.",
                id="blurb",
            )
            with Container(id="facts"):
                yield Static("Default", classes="fact-label")
                yield Static(default_path, classes="fact-value")
                yield Static("Resolved", classes="fact-label")
                yield Static("", id="resolved", classes="fact-value")
                yield Static("Creates", classes="fact-label")
                yield Static(
                    "Report-type folders, cached package metadata, and sync state.",
                    classes="fact-value",
                )
                yield Static("Next", classes="fact-label")
                yield Static(
                    "After you continue, gsq-sync can open straight into the live catalogue view.",
                    classes="fact-value",
                )
            yield Label("Sync folder:", id="label")
            with Horizontal(id="path-row"):
                yield Input(value=self._path, placeholder=default_path, id="path")
                yield Button("Use default", id="default")
            yield Static(
                "A large mirror can grow over time, so a roomy writable location is best.",
                id="hint",
            )
            yield Static("", id="status")
            with Horizontal(id="actions"):
                yield Button(voice.say("button", "confirm"), id="ok", variant="primary")
                yield Button(voice.say("button", "quit"), id="quit")

    def on_mount(self) -> None:
        sounds.play("startup")
        self._refresh_preview(self._path)
        self.query_one("#path", Input).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        sounds.play("click")
        if event.button.id == "default":
            default_path = str(default_sync_root())
            path_input = self.query_one("#path", Input)
            path_input.value = default_path
            self._refresh_preview(default_path)
            path_input.focus()
            return
        if event.button.id == "quit":
            self.app.exit()
            return
        self._confirm()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "path":
            self._refresh_preview(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._confirm()

    def _confirm(self) -> None:
        path_str = self.query_one("#path", Input).value.strip()
        if not path_str:
            self._warn("Choose a folder before continuing.")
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

    def _refresh_preview(self, raw_path: str) -> None:
        resolved = self.query_one("#resolved", Static)
        status = self.query_one("#status", Static)
        path_str = raw_path.strip()
        if not path_str:
            resolved.update("[dim]Waiting for a folder path[/]")
            status.update("[dim]Enter a writable folder path, or use the default.[/]")
            return

        try:
            path = Path(path_str).expanduser().resolve()
        except Exception:
            path = Path(path_str).expanduser()

        resolved.update(str(path))
        if path.exists() and not path.is_dir():
            status.update("[bold #f7768e]That path already exists as a file, not a folder.[/]")
        elif path.exists():
            status.update("[bold #9ece6a]Existing folder detected. We'll reuse it safely.[/]")
        else:
            status.update("[bold #7aa2f7]Folder will be created the first time you continue.[/]")

    def _warn(self, msg: str) -> None:
        self.query_one("#status", Static).update(f"[bold #e0af68]{msg}[/]")
