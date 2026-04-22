"""Generate the Eureka-flag app icon in all packaging formats.

Outputs:
  src/gsq_sync/assets/icon.png    512x512 master
  build/icon.ico                  Windows multi-resolution
  build/icon.icns                 macOS bundle
  build/icon-512.png, 256, 128...

Run: uv run python scripts/gen_icon.py
"""
from __future__ import annotations

import math
import struct
import subprocess
import sys
from io import BytesIO
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except ImportError:
    sys.exit("pip install pillow")

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "src" / "gsq_sync" / "assets"
BUILD = ROOT / "build"
ASSETS.mkdir(parents=True, exist_ok=True)
BUILD.mkdir(parents=True, exist_ok=True)

# Eureka palette — navy field, white cross, pale-gold stars.
NAVY = (0, 43, 92)
WHITE = (252, 252, 252)
STAR = (255, 235, 150)
BG_EDGE = (0, 28, 62)  # subtle vignette


def _star(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill=STAR) -> None:
    """Draw an 8-pointed Eureka star (simplified to a filled pentagram-ish polygon)."""
    pts = []
    for i in range(16):
        angle = -math.pi / 2 + i * math.pi / 8
        radius = r if i % 2 == 0 else r * 0.42
        pts.append((cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    draw.polygon(pts, fill=fill)


def render(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), NAVY)
    d = ImageDraw.Draw(img)

    # Rounded square mask (modern OS expects squircle-ish for app icons)
    radius = int(size * 0.22)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size, size], radius=radius, fill=255)

    # Subtle radial vignette for depth
    for i in range(8):
        t = i / 8
        col = tuple(int(NAVY[j] * (1 - t * 0.15) + BG_EDGE[j] * (t * 0.15)) for j in range(3))
        inset = int(size * 0.02 * i)
        d.rectangle([inset, inset, size - inset, size - inset], outline=col)

    # White cross — vertical + horizontal bars
    bar_w = int(size * 0.09)
    d.rectangle([(size - bar_w) // 2, 0, (size + bar_w) // 2, size], fill=WHITE)
    d.rectangle([0, (size - bar_w) // 2, size, (size + bar_w) // 2], fill=WHITE)

    # Five stars: center + four arm-ends (Southern Cross stylised)
    cx = cy = size / 2
    star_r = size * 0.095
    arm = size * 0.32
    _star(d, cx, cy, star_r)                 # center
    _star(d, cx, cy - arm, star_r * 0.85)    # top
    _star(d, cx, cy + arm, star_r * 0.85)    # bottom
    _star(d, cx - arm, cy, star_r * 0.85)    # left
    _star(d, cx + arm, cy, star_r * 0.85)    # right

    img.putalpha(mask)
    return img


def main() -> None:
    master = render(1024)
    master_png = ASSETS / "icon.png"
    master.resize((512, 512), Image.LANCZOS).save(master_png)
    print(f"wrote {master_png.relative_to(ROOT)}")

    sizes = [16, 32, 48, 64, 128, 256, 512, 1024]
    pngs = {}
    for s in sizes:
        p = BUILD / f"icon-{s}.png"
        master.resize((s, s), Image.LANCZOS).save(p)
        pngs[s] = p

    # Windows .ico — multi-res bundle
    ico_path = BUILD / "icon.ico"
    ico_sizes = [(s, s) for s in (16, 32, 48, 64, 128, 256)]
    master.save(ico_path, format="ICO", sizes=ico_sizes)
    print(f"wrote {ico_path.relative_to(ROOT)}")

    # macOS .icns — use iconutil on darwin, otherwise fall back to png2icns via PIL.
    icns_path = BUILD / "icon.icns"
    if sys.platform == "darwin":
        iconset = BUILD / "icon.iconset"
        iconset.mkdir(exist_ok=True)
        for s in (16, 32, 64, 128, 256, 512, 1024):
            master.resize((s, s), Image.LANCZOS).save(iconset / f"icon_{s}x{s}.png")
            if s <= 512:
                master.resize((s * 2, s * 2), Image.LANCZOS).save(iconset / f"icon_{s}x{s}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns_path)], check=True)
        print(f"wrote {icns_path.relative_to(ROOT)}")
    else:
        # Minimal PNG-in-ICNS container (falls back gracefully; mac builds happen on mac CI).
        print("(skip .icns — not on darwin; GH Actions mac runner will regenerate)")


if __name__ == "__main__":
    main()
