"""Tokyo Night accents on a black-base palette.

The background stays near-black with crisp white text, while the accent
colours come from the Tokyo Night family. Consumed in two ways:

  1. As the Textual :class:`~textual.theme.Theme` ``tokyo-night-black`` — use ``$primary``,
     ``$surface``, etc. inside every DEFAULT_CSS block.
  2. As raw hex constants — use these inside Rich markup (``[{PRIMARY}]text[/]``)
     since Rich markup can't read Textual theme variables.
"""

from __future__ import annotations

from textual.theme import Theme

# ── backgrounds ──────────────────────────────────────────────────────────────
BG          = "#080808"   # base screen
SURFACE     = "#101014"   # docked bars (title / footer)
PANEL       = "#181a22"   # inputs / hover
OVERLAY     = "#1c1d21"   # modal interior

# ── text hierarchy ───────────────────────────────────────────────────────────
FG          = "#ffffff"   # primary text
FG_DIM      = "#c6c6c6"   # secondary / zebra-row text
FG_MUTED    = "#8c8c94"   # labels, hints, separators
FG_DISABLED = "#4a4a52"   # very muted, idle, divider glyphs

# ── accents (in priority order — primary first) ──────────────────────────────
PRIMARY     = "#7aa2f7"   # Tokyo Night blue
SECONDARY   = "#bb9af7"   # Tokyo Night purple
ACCENT      = "#7dcfff"   # Tokyo Night cyan
SUCCESS     = "#9ece6a"   # Tokyo Night green
WARNING     = "#e0af68"   # Tokyo Night yellow
ERROR       = "#f7768e"   # Tokyo Night red

# Bright neons — for the splash flag / retrowave art only, NOT the general TUI.
NEON_PINK   = "#ff10f0"   # hot magenta
NEON_CYAN   = "#00ffff"   # electric cyan
NEON_BLUE   = "#6a50ff"   # deeper neon blue
NEON_YELLOW = "#fff333"   # buzzsaw yellow
NEON_PURPLE = "#5600ff"

THEME = Theme(
    name="tokyo-night-black",
    primary=PRIMARY,
    secondary=SECONDARY,
    accent=ACCENT,
    success=SUCCESS,
    warning=WARNING,
    error=ERROR,
    foreground=FG,
    background=BG,
    surface=SURFACE,
    panel=PANEL,
    dark=True,
    variables={
        "fg-dim":      FG_DIM,
        "fg-muted":    FG_MUTED,
        "fg-disabled": FG_DISABLED,
        "text-muted":  FG_MUTED,
        "text-disabled": FG_DISABLED,
        "overlay":     OVERLAY,
        "border":      FG_DISABLED,
        "border-focus": PRIMARY,
        "separator":   FG_DISABLED,
        "surface-alt": PANEL,
    },
)
