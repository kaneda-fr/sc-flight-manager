"""Times of this game session, for FLIGHT DATA while landed (WP29). Pure: the caller
passes the monotonic clock and `is_landed` as the live telemetry gives it."""
from __future__ import annotations

MAX_GAP_S = 5.0     # a longer silence between two frames is not counted as flight


class FlightLog:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """The game restarted (or the replayed recording starts over)."""
        self.airborne_s = 0.0
        self.landed: bool | None = None          # as of the last frame; None = unknown
        self._landed_at: float | None = None     # the landing that was seen happening
        self._last_known: bool | None = None
        self._airborne_at: float | None = None   # previous frame, when it was airborne

    def unlink(self) -> None:
        """The telemetry link is not live: nothing is known until the next frame."""
        self.landed = self._last_known = self._airborne_at = None

    def observe(self, landed: bool | None, now: float) -> None:
        if self._airborne_at is not None:
            gap = now - self._airborne_at
            if 0 <= gap <= MAX_GAP_S:
                self.airborne_s += gap
        self.landed = landed
        self._airborne_at = now if landed is False else None
        if landed is None:
            return
        if not landed:
            self._landed_at = None
        elif self._last_known is False:
            self._landed_at = now
        self._last_known = landed

    def landed_for(self, now: float) -> float | None:
        if not self.landed or self._landed_at is None:
            return None
        return now - self._landed_at
