"""Height over the ground from the density of the air, where the game sends no altitude.

It gives one over Nyx I, none over Hurston (2026-12-30): there only the density tells how high the ship is. The same
height has the same density on the way down and up: within 7 m from Lorville's hangar floor to 15 km, in one landing
and one take-off, the height being the vertical speed summed up. Other planets have their own air, not measured yet.
"""
from __future__ import annotations

import math

INDOORS = 1.199991          # kg/m3: every hangar's own air, at stations and in cities alike
INDOORS_BAND = 2e-5         # as read, give or take
THIN = 0.05                 # traces are read around stations and high over Nyx I: up to 0.041
CITIES = {"Lorville": "Hurston"}
# metres over the pads of the planet's city = a polynomial of ln(density), highest power first
_CURVE = {"Hurston": (-5736.0, 15714.6, -29548.4, 15041.6)}


def indoors(air: float | None) -> bool:
    return air is not None and abs(air - INDOORS) < INDOORS_BAND


def height(places, air: float | None) -> float | None:
    """Metres over the pads of the city (Hurston: Lorville's). `places` is the telemetry's list, the nearest last."""
    curve = _CURVE.get(CITIES.get(places[-1], places[-1])) if places else None
    # 10 km up the planet's own air is as dense as a hangar's: only in the city is it a hangar
    if curve is None or not air or air < THIN or places[-1] in CITIES and indoors(air):
        return None
    x, out = math.log(air), 0.0
    for factor in curve:
        out = out * x + factor
    return out


def over_ground(places, air: float | None) -> bool:
    """In the air of a planet, or in a hangar of one of its cities; a station's hangar has air too."""
    if indoors(air):
        return bool(places) and (places[-1] in CITIES or places[-1] in _CURVE)
    return air is not None and air >= THIN
