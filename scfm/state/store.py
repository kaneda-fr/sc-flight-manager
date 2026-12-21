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

from scfm.state.cockpit import CockpitState, ContractFrame
from scfm.state.model import ShipState, severity_rank
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known

LATCHED = ("hit", "misl")
_ALERTS = ("MINOR_ON", "MINOR_FLASHING", "MAJOR_ON", "MAJOR_FLASHING")


CONTRACT_CACHE = 8


class StateStore:
    def __init__(self, hold: float = 0.8) -> None:
        self.hold = hold
        self._state: ShipState | None = None
        self._cockpit: CockpitState | None = None
        self._contracts: dict[int, object] = {}      # revision -> ContractDetails
        # (destination, remaining distance at the jump's first TRAVELING frame | None)
        self._jump: tuple[object, float | None] | None = None
        # field -> [(time seen, alert name)] of alerts not yet expired
        self._alerts: dict[str, list[tuple[float, str]]] = {f: [] for f in LATCHED}

    def update(self, state: ShipState, now: float, cockpit: CockpitState | None = None) -> None:
        self._state = state
        self._cockpit = cockpit
        self._track_contract(cockpit)
        self._track_jump(state)
        for field, seen in self._alerts.items():
            seen[:] = [(t, v) for t, v in seen if now - t < self.hold]
            value = getattr(state, field)
            if isinstance(value, Known) and value.value in _ALERTS:
                seen.append((now, value.value))

    def _track_contract(self, cockpit: CockpitState | None) -> None:
        """Details come once per revision: cache them, forget everything when the
        tracked contract is gone."""
        tracked = UNKNOWN if cockpit is None else cockpit.tracked_contract
        if not (isinstance(tracked, Known) and isinstance(tracked.value, ContractFrame)):
            self._contracts.clear()
            return
        frame = tracked.value
        if frame.details is not None:
            self._contracts.pop(frame.revision, None)
            self._contracts[frame.revision] = frame.details
            while len(self._contracts) > CONTRACT_CACHE:
                self._contracts.pop(next(iter(self._contracts)))

    def _track_jump(self, state: ShipState) -> None:
        """Remember the remaining distance at the first TRAVELING frame of this jump.
        A new jump starts when the state leaves TRAVELING or the destination changes."""
        phase = state.quantum_state
        if not (isinstance(phase, Known) and phase.value == "TRAVELING"):
            self._jump = None
            return
        destination = state.quantum_destination
        if self._jump is not None and isinstance(destination, Known) \
                and destination != self._jump[0]:
            self._jump = None
        if self._jump is None:
            remaining = state.quantum_remaining_distance_m
            self._jump = (destination, remaining.value if isinstance(remaining, Known) else None)
        elif not isinstance(self._jump[0], Known) and isinstance(destination, Known):
            self._jump = (destination, self._jump[1])

    def _progress(self, state: ShipState):
        inputs = (state.quantum_state, state.quantum_remaining_distance_m)
        if any(v is UNSUPPORTED for v in inputs):
            return UNSUPPORTED
        remaining = state.quantum_remaining_distance_m
        if self._jump is None or self._jump[1] is None or not self._jump[1] > 0 \
                or not isinstance(remaining, Known):
            return UNKNOWN
        return Known(min(1.0, max(0.0, 1 - remaining.value / self._jump[1])))

    def cockpit_snapshot(self) -> CockpitState | None:
        """The last cockpit frame, with the tracked contract resolved from the revision
        cache: Known(ContractDetails), UNKNOWN while details have not arrived."""
        if self._cockpit is None:
            return None
        tracked = self._cockpit.tracked_contract
        if isinstance(tracked, Known) and isinstance(tracked.value, ContractFrame):
            details = self._contracts.get(tracked.value.revision)
            tracked = UNKNOWN if details is None else Known(details)
            return replace(self._cockpit, tracked_contract=tracked)
        return self._cockpit

    def snapshot(self, now: float) -> ShipState | None:
        """The last frame, with each latched field raised to the worst alert
        younger than `hold`. None before the first frame and after `clear()`."""
        if self._state is None:
            return None
        held = {"quantum_progress": self._progress(self._state)}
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
        self._cockpit = None
        self._contracts.clear()
        self._jump = None
        for seen in self._alerts.values():
            seen.clear()
