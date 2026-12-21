"""ShipState: what the policy sees. Not the protobuf message (design doc §5).

Every field is tri-state (`scfm.state.tri`). Annunciators are kept as their short
enum names ("NOMINAL", "MINOR_FLASHING", ...) so that policy and latches share
one severity order.
"""
from __future__ import annotations

from dataclasses import dataclass

from scfm.state.tri import UNKNOWN, Tri

# Worst last. Names the policy can rank; anything else ranks below all of them.
SEVERITY = ("OFF", "NOMINAL", "MINOR_ON", "MINOR_FLASHING", "MAJOR_ON", "MAJOR_FLASHING")


def severity_rank(name: object) -> int:
    return SEVERITY.index(name) if name in SEVERITY else -1


@dataclass(frozen=True)
class ShipState:
    # flight state
    is_landed: Tri = UNKNOWN
    gear: Tri = UNKNOWN              # "RETRACTED" | "DEPLOYING" | "DEPLOYED" | "RETRACTING"
    transformation: Tri = UNKNOWN    # same names; the Hauling spindle
    # instruments (0.0 and FLT_MAX are normalised to UNKNOWN, §2.6)
    radar_altitude: Tri = UNKNOWN
    hydrogen_fuel: Tri = UNKNOWN
    quantum_fuel: Tri = UNKNOWN
    # 5.0 PU quantum drive; distances are metres, ETA is seconds, ratios 0..1.
    quantum_state: Tri = UNKNOWN
    quantum_destination: Tri = UNKNOWN
    quantum_eta_seconds: Tri = UNKNOWN
    quantum_remaining_distance_m: Tri = UNKNOWN
    quantum_spool_ratio: Tri = UNKNOWN
    quantum_calibration_ratio: Tri = UNKNOWN
    # derived by StateStore, not read from the frame: 0..1 along the current leg
    quantum_progress: Tri = UNKNOWN
    # power
    engines: Tri = UNKNOWN
    shield_emitters: Tri = UNKNOWN
    weapons_powered: Tri = UNKNOWN
    # annunciators, short enum names
    shld: Tri = UNKNOWN
    wpn: Tri = UNKNOWN
    qdrv: Tri = UNKNOWN
    prox: Tri = UNKNOWN
    misl: Tri = UNKNOWN
    hit: Tri = UNKNOWN
    # doors
    door_open: Tri = UNKNOWN
    door_locked: Tri = UNKNOWN
    # weapons frame
    weapons_ready: Tri = UNKNOWN
    decoys: Tri = UNKNOWN
    noise: Tri = UNKNOWN
