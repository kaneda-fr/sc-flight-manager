"""Hauling page rules (phase-A plan table). Pure: ShipState -> Led per position."""
from __future__ import annotations

from scfm.policy.gear import gear
from scfm.policy.led import Led, off
from scfm.policy.shared import alarm, deployable, fuel, on_ground, status
from scfm.state.model import ShipState
from scfm.state.tri import Known, describe


def engines(state: ShipState) -> Led:
    e = state.engines
    if e == Known(True):
        return Led("green", "solid", "engines: True")
    if e != Known(False):
        return off(f"engines: {describe(e)}")
    landed, text = on_ground(state.is_landed)
    if landed:
        return Led("amber", "solid", f"engines: False, {text}")
    return Led("red", "ultra", f"engines: False, {text}")


def doors(state: ShipState) -> Led:
    opened, locked = state.door_open, state.door_locked
    if opened == Known(True):
        landed, text = on_ground(state.is_landed)
        if landed:
            return Led("amber", "fast", f"door open, {text}")
        return Led("red", "ultra", f"door open, {text}")
    if opened != Known(False):
        return off(f"door_open: {describe(opened)}")
    if locked == Known(True):
        return Led("green", "solid", "door closed, door_locked: True")
    if locked == Known(False):
        return Led("green", "slow", "door closed, door_locked: False")
    return off(f"door closed, door_locked: {describe(locked)}")


RULES = {
    "G1": gear,
    "G2": lambda s: deployable("transformation", s.transformation),
    "G3": lambda s: fuel("quantum_fuel", s.quantum_fuel),
    "A1": lambda s: fuel("hydrogen_fuel", s.hydrogen_fuel),
    "A2": lambda s: status("qdrv", s.qdrv),
    "B1": engines,
    "B2": doors,
    "B3": lambda s: alarm("prox", s.prox),
}
