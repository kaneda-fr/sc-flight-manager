"""Combat page rules (phase-A plan table). Pure: ShipState -> Led per position."""
from __future__ import annotations

from scfm.policy.gear import gear
from scfm.policy.led import Led, off
from scfm.policy.shared import alarm, status, stock
from scfm.state.model import ShipState, severity_rank
from scfm.state.tri import Known, describe


def shields_online(state: ShipState) -> Led:
    se = state.shield_emitters
    if se == Known(True):
        return Led("green", "solid", "shield_emitters: True")
    return off(f"shield_emitters: {describe(se)}")


def weapons(state: ShipState) -> Led:
    powered = state.weapons_powered
    if powered == Known(True):
        ready = state.weapons_ready
        if ready == Known(True):
            return Led("red", "solid", "weapons_powered: True, weapons_ready: True")
        return Led("amber", "slow", f"weapons_powered: True, weapons_ready: {describe(ready)}")
    return off(f"weapons_powered: {describe(powered)}")


def shield_status(state: ShipState) -> Led:
    if state.shield_emitters == Known(False):
        return off("shield_emitters: False (stealth, dark is correct)")
    return status("shld", state.shld)


def missile_or_hit(state: ShipState) -> Led:
    """Worse of the two; both come from the store already latched (§5)."""
    seen = [v for v in (state.misl, state.hit) if isinstance(v, Known)]
    both = f"misl: {describe(state.misl)}, hit: {describe(state.hit)}"
    if not seen:
        return off(both)
    worst = max(seen, key=lambda v: severity_rank(v.value))
    return alarm(f"worse of ({both})", worst)


RULES = {
    "G1": gear,
    "G2": shields_online,
    "G3": weapons,
    "A1": shield_status,
    "A2": lambda s: status("wpn", s.wpn),
    "B1": lambda s: stock("decoys", s.decoys),
    "B2": lambda s: stock("noise", s.noise),
    "B3": missile_or_hit,
}
