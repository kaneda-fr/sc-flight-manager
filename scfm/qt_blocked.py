"""Why the quantum jump is refused. From Game.log: an obstructed destination, or a preparation that failed. From the
altitude: too low over a planet to calibrate. The telemetry says none of them."""
from __future__ import annotations

import math

from scfm.air import CITIES, indoors
from scfm.ui.quantum import duration

HOLD_S = 60.0       # after the last such line
# Metres above sea level under which the drive never calibrates, spooled or not. Nyx I: it stopped at 9,006 and 9,029 m
# in two descents (recordings of 2026-12-29 and 30). A planet not listed is not guessed.
FLOOR_M = {"Nyx I": 9000.0}
# Over Hurston the game sends no altitude, only the density of the air. One over the density goes up in a straight line
# with the height (3.4e-5 a metre, one climb of 13 km from Lorville, 2026-12-30). kg/m3: at Lorville, and where the drive
# stopped calibrating in the one descent recorded. It is not Nyx I's 0.435: each planet has its own.
AIR = {"Hurston": (2.02, 1.18)}
AIR_PER_M = 3.4e-5
CLIMB_MS = 10.0     # slower is not climbing out
SMOOTH_S = 1.0      # the climb and its change are averaged over about this long
GAIN_S = 3.0        # a ship gaining speed goes on for about this long: the best fit on a recorded climb
GAP_S = 5.0         # a climb older than this says nothing
LONGEST_S = 600.0


def _way_out(places: list | None, altitude: float | None, air: float | None) -> tuple[float, float] | None:
    """(height, height where the drive calibrates) over the planet, the last of `places`; None where it is not known."""
    if not places:
        return None
    if altitude is not None and places[-1] in FLOOR_M:
        return altitude, FLOOR_M[places[-1]]
    ground = AIR.get(CITIES.get(places[-1], places[-1]))
    if ground is None or not air or places[-1] in CITIES and indoors(air):
        return None
    return (1 / air - 1 / ground[0]) / AIR_PER_M, (1 / ground[1] - 1 / ground[0]) / AIR_PER_M


def in_atmosphere(places: list | None, altitude: float | None, air: float | None = None) -> bool:
    """Too low over the planet for the drive to calibrate."""
    way = _way_out(places, altitude, air)
    return way is not None and way[0] < way[1]


class ClimbOut:
    """The way left up to where the drive calibrates. At the climb of the moment, not at the speed: level flight gets
    nowhere. The climb's own change counts too, for a while. The G meter would say as much, but not whether the ship
    speeds up or brakes. On a recorded climb: 2.5 s off on average, 6.4 s without the change."""

    def __init__(self) -> None:
        self._climb: float | None = None
        self._last: float | None = None         # the climb as read, not averaged
        self._gain = 0.0                        # m/s²
        self._at = 0.0

    def status(self, places: list | None, altitude: float | None, climb: float | None, target: bool, now: float,
               air: float | None = None) -> dict | None:
        """None above the limit, or with neither a target nor a climb. Without a climb there is no time."""
        after = now - self._at
        if climb is None or self._climb is None or not 0 <= after <= GAP_S:
            self._climb, self._gain = climb, 0.0
        elif after > 0:
            share = -math.expm1(-after / SMOOTH_S)
            self._climb += (climb - self._climb) * share
            self._gain += ((climb - self._last) / after - self._gain) * share
        self._last, self._at = climb, now
        if not in_atmosphere(places, altitude, air):
            return None
        height, floor = _way_out(places, altitude, air)
        rising = self._climb is not None and self._climb >= CLIMB_MS
        if not rising and not target:
            return None
        left = floor - height
        seconds = math.ceil(round(self._time(left), 3)) if rising else None
        if seconds is not None and seconds > LONGEST_S:
            seconds = None
        return {"seconds": seconds, "time": None if seconds is None else duration(seconds),
                "left_m": round(left, -2), "progress": round(max(0.0, height / floor), 3)}

    def _time(self, left: float) -> float:
        extra = self._gain * GAIN_S                         # the speed still to come, or to go
        if self._climb + extra < CLIMB_MS:                  # braking to a stop: it will not last
            return left / self._climb
        low, high = 0.0, left / min(self._climb, self._climb + extra)
        for _ in range(30):
            t = (low + high) / 2
            if self._climb * t + extra * (t + GAIN_S * math.expm1(-t / GAIN_S)) < left:
                low = t
            else:
                high = t
        return high


class QtBlocked:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._why: str | None = None
        self._until = 0.0

    def line(self, line: str, now: float) -> None:
        """A line just written."""
        if 'Added notification "Quantum Travel: Your destination is obstructed' in line:
            why = "obstructed"
        elif "<QT Abort Reason Prep Failed>" in line:
            why = "obstructed" if self.status(now) == "obstructed" else "failed"     # it says more
        else:
            if "<Player Selected Quantum Target" in line:
                self.reset()
            return
        self._why, self._until = why, now + HOLD_S

    def observe(self, state: str | None) -> None:
        """The drive's state: once it goes, nothing blocks it."""
        if state in ("ALIGNING", "TRAVELING"):
            self.reset()

    def status(self, now: float) -> str | None:
        return self._why if now < self._until else None
