"""The seconds left until the quantum drive can jump. The game gives only how far the spool and the calibration are.

In every recorded calibration (Intrepid and Hull B, December 2026) it grew by 20 % a second: 5 s in all, waiting while
the nose is off the target. Another drive's own pace is taken over as it calibrates. The spool fills as steadily: 7.2 s
in the Hull B, 5.8 s in the Intrepid. After a jump the drive also cools down, 9.5 s most often. The three run together, and none of
the 17 recorded jumps began before all were over."""
from __future__ import annotations

import math

READY = .995            # calibrated: the drive is locked
PACE = .2               # a second
SPOOL_PACE = .139       # a second, the slower of the two drives recorded
COOLDOWN_S = 9.5        # 11.3 and 11.9 s twice: it then stays at 1
FLICKER_S = 1.0         # a cooldown is also given for up to 0.8 s as the drive is switched on
TRUST_S = 1.0           # the usual pace counts for as much as this long of the measured one


class LockCountdown:
    def __init__(self, usual: float = PACE) -> None:
        self._usual = usual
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
            pace = (self._grown + self._usual * TRUST_S) / (self._took + TRUST_S)
            left = math.ceil(round((READY - ratio) / pace, 3))
            self._left = left if self._left is None else min(left, self._left)
        return self._left                       # off the target it waits


class JumpCountdown:
    """Until the spool, the lock and the cooldown are all over."""

    def __init__(self) -> None:
        self._lock, self._spool = LockCountdown(), LockCountdown(SPOOL_PACE)
        self._cooling_since: float | None = None

    def seconds(self, spool: float | None, ratio: float | None, cooling: bool, target: bool, now: float) -> int | None:
        """None without a target, before anything has started, and once the drive can jump."""
        lock, spooling = self._lock.seconds(ratio, now), self._spool.seconds(spool, now)
        if not cooling:
            self._cooling_since = None
        elif self._cooling_since is None:
            self._cooling_since = now
        cooled = now - self._cooling_since if cooling else 0.0
        if not target or ratio is None or spool is None:
            return None
        waits = [spooling, lock, max(1, math.ceil(round(COOLDOWN_S - cooled, 3))) if cooled >= FLICKER_S else None]
        if all(x is None for x in waits):
            return None
        if lock is None and ratio < READY:
            waits.append(math.ceil(1 / PACE))       # the lock has not begun
        return max(x for x in waits if x is not None)
