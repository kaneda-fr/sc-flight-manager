"""The latest ShipState plus latches for transient alerts. Design doc §5.

`annunciators.hit` can last a single frame (~71 ms at 14 Hz), below reliable
perception, so `hit` and `misl` hold for a minimum of `hold` seconds. The
latches live here, not in the page: an alert raised on Hauling must still be
showing when the knob turns to Combat 200 ms later.

Time is passed in (`update(state, now)`, `snapshot(now)`), never read, so tests
run on a fake clock and `policy.evaluate` stays pure.
"""
from __future__ import annotations

from dataclasses import replace

from scfm.state.model import ShipState, severity_rank
from scfm.state.tri import Known

LATCHED = ("hit", "misl")
_ALERTS = ("MINOR_ON", "MINOR_FLASHING", "MAJOR_ON", "MAJOR_FLASHING")


class StateStore:
    def __init__(self, hold: float = 0.8) -> None:
        self.hold = hold
        self._state: ShipState | None = None
        # field -> [(time seen, alert name)] of alerts not yet expired
        self._alerts: dict[str, list[tuple[float, str]]] = {f: [] for f in LATCHED}

    def update(self, state: ShipState, now: float) -> None:
        self._state = state
        for field, seen in self._alerts.items():
            seen[:] = [(t, v) for t, v in seen if now - t < self.hold]
            value = getattr(state, field)
            if isinstance(value, Known) and value.value in _ALERTS:
                seen.append((now, value.value))

    def snapshot(self, now: float) -> ShipState | None:
        """The last frame, with each latched field raised to the worst alert
        younger than `hold`. None before the first frame and after `clear()`."""
        if self._state is None:
            return None
        held = {}
        for field, seen in self._alerts.items():
            live = getattr(self._state, field)
            alive = [v for t, v in seen if now - t < self.hold]
            if not alive:
                continue
            worst = max(alive, key=severity_rank)
            if not isinstance(live, Known) or severity_rank(worst) > severity_rank(live.value):
                held[field] = Known(worst)
        return replace(self._state, **held)

    def clear(self) -> None:
        self._state = None
        for seen in self._alerts.values():
            seen.clear()
