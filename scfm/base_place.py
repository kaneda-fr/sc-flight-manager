"""The ground base the ship has landed at. The telemetry stops at the planet and Game.log never says it outright.

Worked out, so only when all of it holds: the jump was to a base on the ground, the drive arrived there (Game.log
says so, or the jump ended with nothing left to go, scfm/jump_eta.py), and the ship landed within REACH_S (3 min 45 s in the one trip recorded, 2026-12-29).
A short hop on the spot keeps it. Another jump, another place in the telemetry, or a longer flight ends it: the
planet alone is shown again. Not saved, and not known when the app starts after the arrival.
"""
from __future__ import annotations

from collections.abc import Callable

REACH_S = 600.0
HOP_S = 60.0


class BasePlace:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._point: str | None = None              # the base's number, arrived at or landed at
        self._until = 0.0                           # when a landing stops being there
        self._landed = False
        self._touched = False                       # landed since the arrival
        self._places: list | None = None

    def observe(self, arrival: str | None, landed: bool | None, traveling: bool, places: list | None, now: float) -> None:
        """`arrival`: the base just arrived at. `landed`, `places`: None when unknown, as on foot for the first."""
        if traveling:
            self.reset()
        if arrival is not None:
            self.reset()
            self._point, self._until = arrival, now + REACH_S
        if self._point is None:
            return
        if self._landed:
            if places and self._places and places != self._places:
                return self.reset()
            self._places = self._places or places
            if landed is False:
                self._landed, self._until = False, now + HOP_S
        elif now > self._until:
            self.reset()
        elif landed:
            self._landed = self._touched = True
            self._places = places

    @property
    def near(self) -> str | None:
        """The number of the base arrived at, until the landing."""
        return None if self._touched else self._point

    @property
    def point(self) -> str | None:
        """The number of the base landed at."""
        return self._point if self._landed else None

    def name(self, name_of: Callable[[str], str | None]) -> str | None:
        return name_of(self._point) if self._landed and self._point else None
