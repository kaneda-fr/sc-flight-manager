"""G1, every page: landing gear (design doc §6.1-6.2, phase-A plan).

Safety-of-flight stays page-invariant. The retracted-near-ground alarm is driven
primarily by the game's own `prox` annunciator, with radar altitude as a second
trigger only when it is a real reading in (0, 50): 0.0 and FLT_MAX are already
UNKNOWN by the time they get here (§2.6).
"""
from __future__ import annotations

from scfm.policy.led import Led
from scfm.policy.shared import deployable
from scfm.state.model import ShipState, severity_rank
from scfm.state.tri import Known

_PROX_ALARM = severity_rank("MINOR_ON")


def gear(state: ShipState) -> Led:
    led = deployable("gear", state.gear)
    if state.gear != Known("RETRACTED"):
        return led
    causes = []
    if isinstance(state.prox, Known) and severity_rank(state.prox.value) >= _PROX_ALARM:
        causes.append(f"prox: {state.prox.value}")
    if isinstance(state.radar_altitude, Known) and 0 < state.radar_altitude.value < 50:
        causes.append(f"radar_altitude: {state.radar_altitude.value:g} in (0, 50)")
    if causes:
        return Led("red", "ultra", f"gear: RETRACTED with {', '.join(causes)}")
    return led
