"""The one place the protobuf message is read. Design doc §5.

Fields are read by name only; enum names come from the field's own descriptor,
so renumbering between patches changes nothing here. Each ShipState field
declares the (message, field) pairs it reads, parents included (`READS`); if
preflight failed any of them the field is UNSUPPORTED whatever the frame says.
`tests/test_state_requirements.py` keeps READS and `requirements.PHASE_A` in step.

An absent optional parent (no vehicle on foot, no flight block) makes every
field under it UNKNOWN. With the parent present, a non-optional scalar is read
as Known: proto3 cannot tell us more.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Callable

from scfm.state.model import ShipState
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known, Tri

P = "sc.game.telemetry.v1."
Pair = tuple[str, str]
RADAR_MOST_M = 1e6     # more is no reading: FLT_MAX in space (§2.6), 7.8e10 over Hurston away from the ground (2026-12-30)


@dataclass(frozen=True)
class _Path:
    """Optional message fields from the response down to a message."""
    steps: tuple[Pair, ...]     # (short message name, field)

    def then(self, message: str, field: str) -> "_Path":
        return _Path(self.steps + ((message, field),))

    @property
    def pairs(self) -> tuple[Pair, ...]:
        return tuple((P + m, f) for m, f in self.steps)

    def walk(self, msg):
        for _, name in self.steps:
            if not msg.HasField(name):
                return None
            msg = getattr(msg, name)
        return msg


_VEHICLE = _Path((("TelemetryStreamResponse", "vehicle"),)).then("VehicleFrame", "state")
_FLIGHT = _VEHICLE.then("VehicleState", "flight")
_FLIGHT_STATE = _FLIGHT.then("VehicleFlight", "state")
_INSTRUMENTS = _FLIGHT.then("VehicleFlight", "instruments")
_POWER = _VEHICLE.then("VehicleState", "power")
_ANNUNCIATORS = _VEHICLE.then("VehicleState", "annunciators")
_DOORS = _VEHICLE.then("VehicleState", "doors")
_QUANTUM = _VEHICLE.then("VehicleState", "quantum_travel")
_WEAPONS = _Path((("TelemetryStreamResponse", "weapons"),))


# ---- enum and scalar conversions: (message, field name) -> Tri ----

def _short_enum_name(parent, name: str) -> str | None:
    """"ANNUNCIATOR_STATE_MINOR_ON" -> "MINOR_ON"; None for UNSPECIFIED or an
    unlisted number. Prefix is the enum's own name in upper snake case."""
    enum = parent.DESCRIPTOR.fields_by_name[name].enum_type
    value = enum.values_by_number.get(getattr(parent, name))
    if value is None:
        return None
    prefix = re.sub(r"(?<!^)(?=[A-Z])", "_", enum.name).upper() + "_"
    short = value.name.removeprefix(prefix)
    return None if short == "UNSPECIFIED" else short


def _bool(parent, name) -> Tri:
    return Known(bool(getattr(parent, name)))


def _enum(parent, name) -> Tri:
    short = _short_enum_name(parent, name)
    return UNKNOWN if short is None else Known(short)


def _optional_enum(parent, name) -> Tri:
    return _enum(parent, name) if parent.HasField(name) else UNKNOWN


def _enum_bool(true_name: str, false_name: str) -> Callable:
    def convert(parent, name) -> Tri:
        short = _short_enum_name(parent, name)
        return Known(short == true_name) if short in (true_name, false_name) else UNKNOWN
    return convert


def _radar_altitude(parent, name) -> Tri:
    v = getattr(parent, name)
    return UNKNOWN if v == 0.0 or not v < RADAR_MOST_M else Known(v)   # also inf, nan


def _fuel(parent, name) -> Tri:
    v = getattr(parent, name)
    return UNKNOWN if v == 0.0 else Known(v)


def _optional_nonnegative(parent, name) -> Tri:
    if not parent.HasField(name):
        return UNKNOWN
    value = getattr(parent, name)
    return Known(value) if math.isfinite(value) and value >= 0 else UNKNOWN


def _ratio(parent, name) -> Tri:
    value = getattr(parent, name)
    return Known(value) if math.isfinite(value) and 0 <= value <= 1 else UNKNOWN


def _quantum_fuel(parent, name) -> Tri:
    return _ratio(parent, name) if parent.HasField(name) else UNKNOWN


def _destination(parent, name) -> Tri:
    if not parent.HasField(name):
        return UNKNOWN
    location = getattr(parent, name)
    text = location.display_name.strip() or location.id.strip()
    return Known(text) if text else UNKNOWN


# ---- specs ----

@dataclass(frozen=True)
class _Spec:
    reads: tuple[Pair, ...]
    read: Callable[[object], Tri]


def _leaf(path: _Path, message: str, field: str, convert: Callable) -> _Spec:
    def read(msg) -> Tri:
        parent = path.walk(msg)
        return UNKNOWN if parent is None else convert(parent, field)
    return _Spec(path.pairs + ((P + message, field),), read)


def _weapons_ready(msg) -> Tri:
    frame = _WEAPONS.walk(msg)
    if frame is None or not frame.weapons:
        return UNKNOWN
    return Known(any(w.ready_to_fire for w in frame.weapons))


def _stock(kind: str) -> Callable:
    def read(msg) -> Tri:
        frame = _WEAPONS.walk(msg)
        if frame is None:
            return UNKNOWN
        amounts = [c.amount for c in frame.countermeasures if _short_enum_name(c, "type") == kind]
        return Known(sum(amounts)) if amounts else UNKNOWN
    return read


_WEAPONS_READS = _WEAPONS.pairs + ((P + "WeaponsFrame", "weapons"),)
_COUNTERMEASURE_READS = _WEAPONS.pairs + (
    (P + "WeaponsFrame", "countermeasures"),
    (P + "Countermeasures", "type"), (P + "Countermeasures", "amount"))

_SPECS: dict[str, _Spec] = {
    "is_landed": _leaf(_FLIGHT_STATE, "VehicleFlightState", "is_landed", _bool),
    "gear": _leaf(_FLIGHT_STATE, "VehicleFlightState", "gear", _optional_enum),
    "transformation": _leaf(_FLIGHT_STATE, "VehicleFlightState", "transformation", _optional_enum),
    "radar_altitude": _leaf(_INSTRUMENTS, "VehicleFlightInstruments", "radar_altitude", _radar_altitude),
    "hydrogen_fuel": _leaf(_INSTRUMENTS, "VehicleFlightInstruments", "hydrogen_fuel", _fuel),
    "quantum_fuel": _leaf(_INSTRUMENTS, "VehicleFlightInstruments", "quantum_fuel", _quantum_fuel),
    "quantum_state": _leaf(_QUANTUM, "VehicleQuantumTravel", "state", _enum),
    "quantum_destination": _Spec(
        _QUANTUM.pairs + ((P + "VehicleQuantumTravel", "destination"),
                          (P + "LocationName", "display_name"), (P + "LocationName", "id")),
        _leaf(_QUANTUM, "VehicleQuantumTravel", "destination", _destination).read),
    "quantum_eta_seconds": _leaf(_QUANTUM, "VehicleQuantumTravel", "eta_seconds", _optional_nonnegative),
    "quantum_remaining_distance_m": _leaf(_QUANTUM, "VehicleQuantumTravel", "remaining_distance_m", _optional_nonnegative),
    "quantum_spool_ratio": _leaf(_QUANTUM, "VehicleQuantumTravel", "spool_ratio", _ratio),
    "quantum_calibration_ratio": _leaf(_QUANTUM, "VehicleQuantumTravel", "calibration_ratio", _ratio),
    "engines": _leaf(_POWER, "VehiclePowerState", "engines", _bool),
    "shield_emitters": _leaf(_POWER, "VehiclePowerState", "shield_emitters", _bool),
    "weapons_powered": _leaf(_POWER, "VehiclePowerState", "weapons", _bool),
    **{f: _leaf(_ANNUNCIATORS, "VehicleAnnunciator", f, _enum)
       for f in ("shld", "wpn", "qdrv", "prox", "misl", "hit")},
    "door_open": _leaf(_DOORS, "VehicleDoorState", "open_state", _enum_bool("OPENED", "CLOSED")),
    "door_locked": _leaf(_DOORS, "VehicleDoorState", "lock_state", _enum_bool("LOCKED", "UNLOCKED")),
    "weapons_ready": _Spec(_WEAPONS_READS + ((P + "WeaponState", "ready_to_fire"),), _weapons_ready),
    "decoys": _Spec(_COUNTERMEASURE_READS, _stock("DECOY")),
    "noise": _Spec(_COUNTERMEASURE_READS, _stock("NOISE")),
}

# ShipState field -> the (message, field) pairs it reads, parents included.
READS: dict[str, tuple[Pair, ...]] = {name: spec.reads for name, spec in _SPECS.items()}


def translate(msg, unsupported: set[Pair]) -> ShipState:
    """`unsupported` is `verify.unsupported(checks)`."""
    return ShipState(**{
        name: UNSUPPORTED if unsupported.intersection(spec.reads) else spec.read(msg)
        for name, spec in _SPECS.items()
    })
