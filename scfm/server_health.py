"""The server's frame rate as ok / slow / bad. Normal is 6 to 15; a band counts once it lasted HOLD_S, so
a short dip says nothing: on 4.4 h of recordings the lamp changes 6 times, against 56 with 5 s."""
from __future__ import annotations

SLOW, BAD = 6.0, 3.0        # fps under which the server is
HOLD_S = 15.0               # in a band before it is said
LOST_S = 5.0                # without a reading before it is unknown


class ServerHealth:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._state: str | None = None
        self._band, self._since = None, 0.0     # of the latest readings
        self._low: float | None = None          # since when under SLOW
        self._seen = float("-inf")

    def observe(self, fps: float | None, now: float) -> None:
        """One frame's server fps, None when it gives none."""
        if now - self._seen >= LOST_S:
            self.reset()
        if fps is None:
            return
        self._seen = now
        band = "bad" if fps < BAD else "slow" if fps < SLOW else "ok"
        if band != self._band:
            self._band, self._since = band, now
        self._low = None if band == "ok" else now if self._low is None else self._low
        if now - self._since >= HOLD_S:
            self._state = band
        elif self._low is not None and now - self._low >= HOLD_S and self._state != "bad":
            self._state = "slow"                # back and forth between slow and bad

    def status(self, now: float) -> str | None:
        return self._state if now - self._seen < LOST_S else None
