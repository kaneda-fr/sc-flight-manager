"""Which mission a rise of the wallet pays. The real Game.log gives no amount at the end of a mission (no
"Awarded" line in any recording of 2026-12-27) and the telemetry no reward, only the balance.

A finished mission takes the first rise from EARLY_S before its line is read to LATE_S after. Both are
guesses: no payment was ever recorded. So a sale in that time is taken for the payment, and two missions
paid in one movement leave the second without an amount."""
from __future__ import annotations

EARLY_S, LATE_S = 5.0, 30.0


class Payments:
    def __init__(self) -> None:
        self._waiting: list[tuple[float, object]] = []      # (when, mission); a mission has `reward`
        self._rises: list[tuple[float, int]] = []
        self._balance: int | None = None

    def completed(self, mission, now: float) -> None:
        self._waiting.append((now, mission))
        self._match(now)

    def balance(self, value: int | None, now: float) -> bool:
        """None: unknown (the link is down); the next one is then no movement. True when a mission was paid."""
        before, self._balance = self._balance, value
        if value is None or before is None or value <= before:
            return False
        self._rises.append((now, value - before))
        return self._match(now)

    def _match(self, now: float) -> bool:
        self._waiting = [w for w in self._waiting if now - w[0] <= LATE_S]
        self._rises = [r for r in self._rises if now - r[0] <= EARLY_S]
        paid = False
        for rise in list(self._rises):
            # an amount the log gave: this is that payment, already counted
            waiting = (next((w for w in self._waiting if w[1].reward == rise[1]), None)
                       or next((w for w in self._waiting if w[1].reward is None), None))
            if waiting is None:
                continue
            self._waiting.remove(waiting)
            self._rises.remove(rise)
            if waiting[1].reward is None:
                waiting[1].reward, paid = rise[1], True
        return paid
