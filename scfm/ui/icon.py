"""The app's icon, drawn in code: a gauge around a ship, on a dark plate (user, 2026-12-27).

The tray shows the overall state with it: the arc's colour, and its length like the cockpit's gauges, so
that the state reads without the colour. The program, its shortcuts and the installer use the "ok" one.
"""
from __future__ import annotations

COLOURS = {"ok": (59, 224, 127), "degraded": (255, 178, 63), "down": (255, 77, 77)}
_LENGTH = {"ok": 1.0, "degraded": .62, "down": .25}
_PLATE, _EDGE, _TRACK = (20, 27, 32), (91, 104, 112), (70, 83, 92)
_SHIP, _SHIP_OFF = (242, 251, 253), (169, 182, 191)
_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def draw(level: str, size: int = 64):
    """A square RGBA picture. An unknown level looks like "starting": no arc, the ship dimmed."""
    from PIL import Image, ImageDraw
    big = 1024                                  # drawn large, then reduced: PIL's shapes have hard edges
    k = big / 64
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((k, k, 63 * k, 63 * k), radius=13 * k, fill=_PLATE, outline=_EDGE, width=round(2 * k))
    width = 8 if size <= 32 else 6.5
    r = 22 + width / 2
    box = tuple(v * k for v in (32 - r, 33 - r, 32 + r, 33 + r))
    d.arc(box, 135, 405, fill=_TRACK, width=round(width * k))
    if level in COLOURS:
        d.arc(box, 135, 135 + 270 * _LENGTH[level], fill=COLOURS[level], width=round(width * k))
    d.polygon([(x * k, y * k) for x, y in ((32, 19), (43, 45), (32, 39), (21, 45))],
              fill=_SHIP if level in COLOURS else _SHIP_OFF)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def save_ico(path) -> None:
    """Every size drawn for itself, not reduced from the largest."""
    *small, largest = (draw("ok", s) for s in _SIZES)
    largest.save(path, format="ICO", sizes=[(s, s) for s in _SIZES], append_images=small)
