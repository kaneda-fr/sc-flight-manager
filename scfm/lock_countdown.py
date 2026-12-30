"""The seconds left until the quantum drive is locked on its target. The game gives only how far the calibration is.

In every recorded calibration (Intrepid and Hull B, December 2026) it grew by 20 % a second: 5 s in all, waiting while
the nose is off the target. Another drive's own pace is taken over as it calibrates."""
from __future__ import annotations

import math

READY = .995            # calibrated: the drive is locked
PACE = .2               # a second
TRUST_S = 1.0           # the usual pace counts for as much as this long of the measured one


class LockCountdown:
    def __init__(self) -> None:
        self._ratio: float | None = None
        self._at = 0.0
        self._clear()

    def _clear(self) -> None:
        self._grown = self._took = 0.0
        self._left: int | None = None

    def seconds(self, ratio: float | None, now: float) -> int | None:
        """Whole seconds, never going up within one calibration. None when it does not calibrate, or is done."""
        last, after = self._ratio, now - self._at
        self._ratio, self._at = ratio, now
        if ratio is None or last is None or ratio >= READY or ratio < last or after < 0:
            self._clear()                       # falling: what a jump or another target left behind
            return None
        if ratio > last:
            self._grown += ratio - last
            self._took += after
            pace = (self._grown + PACE * TRUST_S) / (self._took + TRUST_S)
            left = math.ceil(round((READY - ratio) / pace, 3))
            self._left = left if self._left is None else min(left, self._left)
        return self._left                       # off the target it waits
