"""Why the game just refused the quantum jump, from Game.log: an obstructed destination, or a preparation
that failed. The telemetry says neither."""
from __future__ import annotations

HOLD_S = 60.0       # after the last such line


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
