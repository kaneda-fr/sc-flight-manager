"""The ground around Nyx I's bases, from the height picture in the player's own game files.

The picture (4096 x 2048 points of 16 bits, one per 1.5 km at the equator) holds no scale. The bases stand on that ground
and their altitude is known, so they give it: a straight line through all of them. When they do not agree
with the picture, there is no ground rather than a wrong one.
"""
from __future__ import annotations

import array
import base64
import math
import statistics
import struct

PLANET = "Data\\Textures\\planets\\global\\nyx\\nyx1\\nyx1_elev.dds"
RADIUS = 1_000_000              # metres, Nyx I
STEP, SPAN = 1500, 20           # a square of 41 x 41 points, 30 km each way
FEWEST, GAP = 10, 250           # bases needed; how far off half of them may be, metres
_HEAD = 128


def around(dds: bytes, sites: list) -> list[tuple[int, str]] | None:
    """For each site (metres from the planet's centre): its altitude, and the ground's height above or below it, as
    16-bit numbers in base64: rows from south to north, each from west to east."""
    if len(dds) < _HEAD or dds[:4] != b"DDS ":
        return None
    high, wide = struct.unpack_from("<II", dds, 12)
    if not high or not wide or len(dds) != _HEAD + 2 * high * wide:
        return None
    points = memoryview(dds)[_HEAD:].cast("H")              # little-endian, as the PCs that run the game

    def value(lat: float, lon: float) -> float:
        u, v = lon / (2 * math.pi) % 1 * wide - .5, (.5 - lat / math.pi) * high - .5
        i, j = math.floor(u), math.floor(v)
        a, b = u - i, v - j
        top, low = min(high - 1, max(0, j)) * wide, min(high - 1, max(0, j + 1)) * wide
        west, east = i % wide, (i + 1) % wide
        return (points[top + west] * (1 - a) + points[top + east] * a) * (1 - b) + (points[low + west] * (1 - a) + points[low + east] * a) * b

    where = [(math.asin(z / r), math.atan2(y, x), r - RADIUS) for x, y, z in sites if (r := math.hypot(x, y, z))]
    if len(where) < FEWEST or len(where) != len(sites):
        return None
    seen = [value(lat, lon) for lat, lon, _ in where]
    try:
        scale, zero = statistics.linear_regression(seen, [alt for *_, alt in where])
    except statistics.StatisticsError:                      # all the same
        return None
    if scale <= 0 or statistics.median(abs(scale * s + zero - alt) for s, (*_, alt) in zip(seen, where)) > GAP:
        return None
    out = []
    for s, (lat, lon, alt) in zip(seen, where):
        narrow = max(.01, math.cos(lat))
        rows = array.array("h", (max(-32000, min(32000, round(scale * (value(lat + n * STEP / RADIUS, lon + e * STEP / RADIUS / narrow) - s))))
                                 for n in range(-SPAN, SPAN + 1) for e in range(-SPAN, SPAN + 1)))
        out.append((round(alt), base64.b64encode(rows.tobytes()).decode()))
    return out
