"""Generate Win95-inspired sound effects as tiny WAV files.

Pure stdlib (wave + struct + math). No external downloads, no licensing.
Each WAV is a few KB — embeds cleanly in the package.

Run: uv run python scripts/gen_sounds.py
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "gsq_sync" / "assets" / "sounds"
OUT.mkdir(parents=True, exist_ok=True)

SAMPLE_RATE = 22_050  # CD quality / 2 — tiny files, period-accurate for Win95 vibe
AMP_MAX = 0.7


def _env(i: int, n: int, attack: float = 0.02, release: float = 0.15) -> float:
    """ADSR-ish envelope in range [0, 1]."""
    t = i / n
    a = max(attack, 1e-4)
    r = max(release, 1e-4)
    if t < a:
        return t / a
    if t > 1 - r:
        return max(0.0, (1 - t) / r)
    return 1.0


def _write(path: Path, samples: list[float]) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        for s in samples:
            val = max(-1.0, min(1.0, s))
            w.writeframesraw(struct.pack("<h", int(val * 32767)))


def tone(freq: float, duration_s: float, amp: float = AMP_MAX,
         attack: float = 0.02, release: float = 0.2,
         harmonics: tuple[float, ...] = (1.0, 0.25, 0.08)) -> list[float]:
    n = int(duration_s * SAMPLE_RATE)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        v = sum(h * math.sin(2 * math.pi * freq * (k + 1) * t)
                for k, h in enumerate(harmonics))
        out.append(v / sum(harmonics) * amp * _env(i, n, attack, release))
    return out


def chord(freqs: list[float], duration_s: float, **kw) -> list[float]:
    tracks = [tone(f, duration_s, **kw) for f in freqs]
    return [sum(x) / len(tracks) for x in zip(*tracks)]


def sequence(parts: list[list[float]]) -> list[float]:
    out = []
    for p in parts:
        out.extend(p)
    return out


def sweep(f0: float, f1: float, duration_s: float, amp: float = 0.5) -> list[float]:
    n = int(duration_s * SAMPLE_RATE)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        freq = f0 + (f1 - f0) * (i / n)
        out.append(math.sin(2 * math.pi * freq * t) * amp * _env(i, n))
    return out


def silence(duration_s: float) -> list[float]:
    return [0.0] * int(duration_s * SAMPLE_RATE)


# ── The sound bank ────────────────────────────────────────────────────────────
# Note frequencies (equal temperament, A4=440)
C5, D5, E5, F5, G5, A5, B5 = 523.25, 587.33, 659.25, 698.46, 783.99, 880.00, 987.77
C6, E6, G6 = 1046.50, 1318.51, 1567.98
C4, E4, G4 = 261.63, 329.63, 392.00

RECIPES: dict[str, callable] = {
    # tada — ascending triad fanfare (startup / success)
    "tada.wav": lambda: sequence([
        tone(C5, 0.08), tone(E5, 0.08), tone(G5, 0.08),
        chord([C5, E5, G5, C6], 0.45, attack=0.01, release=0.35),
    ]),
    # startup — softer arpeggio
    "startup.wav": lambda: sequence([
        tone(G4, 0.12, amp=0.45), tone(C5, 0.12, amp=0.5),
        tone(E5, 0.12, amp=0.55), chord([G5, C6], 0.45, amp=0.55, release=0.35),
    ]),
    # shutdown — descending triad
    "shutdown.wav": lambda: sequence([
        chord([G5, E5, C5], 0.20, release=0.15),
        chord([E5, C5, G4], 0.20, release=0.15),
        chord([C5, G4, E4], 0.45, release=0.35),
    ]),
    # chord — classic error/warning (a short minor triad hit)
    "chord.wav": lambda: chord([C5, 622.25, G5], 0.35, amp=0.6, attack=0.005, release=0.25),
    # ding — single bell hit
    "ding.wav": lambda: tone(E6, 0.30, amp=0.55, attack=0.002, release=0.28,
                              harmonics=(1.0, 0.5, 0.12, 0.05)),
    # chimes — three-note chime sequence
    "chimes.wav": lambda: sequence([
        tone(E5, 0.18, attack=0.005, release=0.15, harmonics=(1.0, 0.4, 0.1)),
        silence(0.03),
        tone(G5, 0.18, attack=0.005, release=0.15, harmonics=(1.0, 0.4, 0.1)),
        silence(0.03),
        tone(C6, 0.35, attack=0.005, release=0.30, harmonics=(1.0, 0.4, 0.1)),
    ]),
    # notify — soft double-blip
    "notify.wav": lambda: sequence([
        tone(A5, 0.08, amp=0.45, attack=0.005, release=0.06),
        silence(0.04),
        tone(C6, 0.10, amp=0.45, attack=0.005, release=0.08),
    ]),
    # click — short tick
    "click.wav": lambda: tone(2000, 0.015, amp=0.4, attack=0.001, release=0.012,
                               harmonics=(1.0, 0.3)),
    # recycle — descending sweep (delete)
    "recycle.wav": lambda: sweep(1200, 300, 0.25, amp=0.5),
}


def main() -> None:
    total = 0
    for name, gen in RECIPES.items():
        path = OUT / name
        samples = gen()
        _write(path, samples)
        size = path.stat().st_size
        total += size
        print(f"  {name:16} {len(samples):6d} samples  {size:5d} B")
    print(f"total: {total:,} B across {len(RECIPES)} files → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
