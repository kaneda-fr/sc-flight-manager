"""CockpitState: the 5.0 values the cockpit screen shows beyond ShipState (WP1).

Same rules as `translate`: read by name, every pair listed in `COCKPIT_READS` and in
`requirements.COCKPIT`, an absent optional parent or field is UNKNOWN, a field whose
requirement failed preflight is UNSUPPORTED. `translate_cockpit` is pure; the one piece of
memory (contract details arrive once per revision) lives in `StateStore`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known, Tri
from scfm.state.translate import (
    P, Pair, _Path, _Spec, _VEHICLE, _FLIGHT, _FLIGHT_STATE, _INSTRUMENTS, _POWER, _ANNUNCIATORS,
    _bool, _enum, _leaf, _optional_enum, _ratio, _destination)


@dataclass(frozen=True)
class Availability:
    enabled: bool
    active: bool


@dataclass(frozen=True)
class Gauge:
    current: float
    max: float


@dataclass(frozen=True)
class Stop:
    """One objective the HUD showed for the tracked contract (StateStore keeps the log)."""
    text: str
    done: bool


@dataclass(frozen=True)
class ContractDetails:
    title: str
    objective: Tri          # Known(text) or UNKNOWN when no objective is visible
    completed: int
    total: int
    contract_id: str | None = None
    giver: str | None = None
    ends_at_unix_ms: int | None = None      # UTC ms since the epoch; None = no time limit
    stops: tuple[Stop, ...] = ()            # filled by StateStore.cockpit_snapshot


@dataclass(frozen=True)
class ContractFrame:
    """What one frame says about the tracked contract: details only on a new revision."""
    revision: int
    details: ContractDetails | None


# ---- paths ----

_SHIELDS = _VEHICLE.then("VehicleState", "shields")
_MASTER = _VEHICLE.then("VehicleState", "master_mode")
_SETTINGS = _FLIGHT.then("VehicleFlight", "settings")
_BOOST = _INSTRUMENTS.then("VehicleFlightInstruments", "boost")
_ACTOR = _Path((("TelemetryStreamResponse", "actor"),)).then("ActorFrame", "state")
_LOCATION = _ACTOR.then("ActorState", "location")
_CONTRACT = _ACTOR.then("ActorState", "tracked_contract")
_ACTOR_FRAME = _Path((("TelemetryStreamResponse", "actor"),))
_VITALS = _ACTOR_FRAME.then("ActorFrame", "vitals")
_ENVIRONMENT = _ACTOR_FRAME.then("ActorFrame", "environment")


# ---- conversions ----

def _text(parent, name) -> Tri:
    value = getattr(parent, name).strip()
    return Known(value) if value else UNKNOWN


def _finite(parent, name) -> Tri:
    value = getattr(parent, name)
    return Known(value) if math.isfinite(value) else UNKNOWN


def _optional_finite(parent, name) -> Tri:
    return _finite(parent, name) if parent.HasField(name) else UNKNOWN


def _optional_ratio(parent, name) -> Tri:
    return _ratio(parent, name) if parent.HasField(name) else UNKNOWN


def _heading(parent, name) -> Tri:
    value = getattr(parent, name)
    return Known(value) if math.isfinite(value) and 0 <= value <= 360 else UNKNOWN


def _count(parent, name) -> Tri:
    return Known(int(getattr(parent, name)))


def _integer(parent, name) -> Tri:
    return Known(int(getattr(parent, name)))


def _faces(parent, name) -> Tri:
    values = tuple(getattr(parent, name))
    ok = values and all(math.isfinite(v) and 0 <= v <= 1 for v in values)
    return Known(values) if ok else UNKNOWN


def _availability(parent, name) -> Tri:
    if not parent.HasField(name):
        return UNKNOWN
    item = getattr(parent, name)
    return Known(Availability(bool(item.enabled), bool(item.active)))


def _gauge(parent, name) -> Tri:
    if not parent.HasField(name):
        return UNKNOWN
    item = getattr(parent, name)
    if not (math.isfinite(item.current) and math.isfinite(item.max)):
        return UNKNOWN
    return Known(Gauge(item.current, item.max))


# ---- specs ----

def _spec(path, message, field, convert, *extra: Pair) -> _Spec:
    leaf = _leaf(path, message, field, convert)
    return _Spec(leaf.reads + extra, leaf.read)


def _hierarchy(msg) -> Tri:
    location = _LOCATION.walk(msg)
    if location is None:
        return UNKNOWN
    names = tuple(text for item in location.hierarchy
                  if (text := (item.display_name.strip() or item.id.strip())))
    return Known(names) if names else UNKNOWN


def _contract(msg) -> Tri:
    contract = _CONTRACT.walk(msg)
    if contract is None:
        return UNKNOWN
    details = None
    if contract.HasField("details"):
        d = contract.details
        objective = UNKNOWN
        if d.HasField("current_objective") and d.current_objective.text.strip():
            objective = Known(d.current_objective.text.strip())
        details = ContractDetails(
            d.title.strip(), objective, int(d.objectives_completed), int(d.objectives_total),
            contract_id=d.contract_id.strip() or None, giver=d.giver_name.strip() or None,
            ends_at_unix_ms=int(d.ends_at_unix_ms) if d.HasField("ends_at_unix_ms") else None)
    return Known(ContractFrame(int(contract.revision), details))


_LOC_NAME = ((P + "LocationName", "display_name"), (P + "LocationName", "id"))
_CONTRACT_READS = _CONTRACT.pairs + tuple((P + m, f) for m, f in (
    ("ActorContract", "revision"), ("ActorContract", "details"),
    ("ContractDetails", "title"), ("ContractDetails", "current_objective"),
    ("ContractDetails", "contract_id"), ("ContractDetails", "giver_name"),
    ("ContractDetails", "ends_at_unix_ms"),
    ("ContractDetails", "objectives_completed"), ("ContractDetails", "objectives_total"),
    ("ContractObjective", "text")))

_SPECS: dict[str, _Spec] = {
    "vehicle_name": _leaf(_VEHICLE, "VehicleState", "name", _text),
    "vehicle_class_name": _leaf(_VEHICLE, "VehicleState", "class_name", _text),
    "vehicle_manufacturer": _leaf(_VEHICLE, "VehicleState", "manufacturer", _text),
    "vehicle_type": _leaf(_VEHICLE, "VehicleState", "type", _enum),
    "lights_enabled": _leaf(_VEHICLE, "VehicleState", "lights_enabled", _bool),
    "shield_level": _leaf(_SHIELDS, "VehicleShields", "level", _ratio),
    "shield_faces": _leaf(_SHIELDS, "VehicleShields", "faces", _faces),
    "health": _leaf(_VEHICLE, "VehicleState", "health", _optional_ratio),
    "master_mode": _leaf(_MASTER, "VehicleMasterModeState", "mode", _enum),
    "master_mode_spooled": _leaf(_MASTER, "VehicleMasterModeState", "spooled", _bool),
    "vtol": _leaf(_FLIGHT_STATE, "VehicleFlightState", "vtol", _optional_enum),
    **{name: _spec(_SETTINGS, "VehicleFlightSettings", name, _availability,
                   (P + "Availability", "enabled"), (P + "Availability", "active"))
       for name in ("ifcs_coupled", "ifcs_cruise_mode", "ifcs_speed_limiter", "ifcs_esp",
                    "ifcs_g_safe", "ifcs_proximity_assist")},
    "speed": _leaf(_INSTRUMENTS, "VehicleFlightInstruments", "speed", _finite),
    "altitude": _leaf(_INSTRUMENTS, "VehicleFlightInstruments", "altitude", _optional_finite),
    "vertical_speed": _leaf(_INSTRUMENTS, "VehicleFlightInstruments",
                            "vertical_speed_indicator", _finite),
    "atmospheric_density": _leaf(_INSTRUMENTS, "VehicleFlightInstruments",
                                 "atmospheric_density", _finite),
    "heading": _leaf(_INSTRUMENTS, "VehicleFlightInstruments", "heading", _heading),
    "g_meter": _spec(_INSTRUMENTS, "VehicleFlightInstruments", "g_meter", _gauge,
                     (P + "Gauge", "current"), (P + "Gauge", "max")),
    "boost_engaged": _leaf(_BOOST, "VehicleThrusterBoost", "engaged", _bool),
    "boost_reserves": _leaf(_BOOST, "VehicleThrusterBoost", "reserves", _ratio),
    "boost_critical": _leaf(_BOOST, "VehicleThrusterBoost", "critical", _bool),
    **{"power_" + f: _leaf(_POWER, "VehiclePowerState", f, _bool) for f in (
        "powerplants", "engines", "weapons", "coolers", "life_support", "gravity_generators",
        "sensors", "shield_generators", "shield_emitters")},
    **{"ann_" + f: _leaf(_ANNUNCIATORS, "VehicleAnnunciator", f, _enum)
       for f in ("pwr", "thr", "cool", "radr")},
    "player_name": _leaf(_ACTOR, "ActorState", "player_name", _text),
    "crime_stat": _leaf(_ACTOR, "ActorState", "crime_stat", _count),
    "operator_mode": _leaf(_ACTOR, "ActorState", "operator_mode", _optional_enum),
    "location_hierarchy": _Spec(
        _LOCATION.pairs + ((P + "ActorLocation", "hierarchy"),) + _LOC_NAME, _hierarchy),
    "armistice_zone": _leaf(_LOCATION, "ActorLocation", "armistice_zone", _bool),
    "jurisdiction": _spec(_LOCATION, "ActorLocation", "jurisdiction", _destination, *_LOC_NAME),
    "tracked_contract": _Spec(_CONTRACT_READS, _contract),
    # on foot (requirements.ACTOR)
    "locomotion": _leaf(_ACTOR, "ActorState", "locomotion", _enum),
    "crew_role": _leaf(_ACTOR, "ActorState", "crew_role", _enum),
    "seat_name": _leaf(_ACTOR, "ActorState", "seat_name", _text),
    "uec_balance": _leaf(_ACTOR, "ActorState", "uec_balance", _integer),
    **{"vital_" + f: _spec(_VITALS, "ActorVitals", f, _gauge,
                           (P + "Gauge", "current"), (P + "Gauge", "max"))
       for f in ("health", "oxygen", "hunger", "thirst", "body_temperature")},
    "heart_rate": _leaf(_VITALS, "ActorVitals", "heart_rate", _finite),
    "gravity": _leaf(_VITALS, "ActorVitals", "gravity", _finite),
    "pressure": _leaf(_VITALS, "ActorVitals", "pressure", _finite),
    "intoxication_level": _leaf(_VITALS, "ActorVitals", "intoxication_level", _integer),
    "external_temperature": _leaf(_ENVIRONMENT, "ActorEnvironment", "external_temperature", _finite),
    "ambient_radiation_rate": _leaf(_ENVIRONMENT, "ActorEnvironment", "ambient_radiation_rate", _finite),
    "breathable_atmosphere": _leaf(_ENVIRONMENT, "ActorEnvironment", "breathable_atmosphere", _bool),
}


@dataclass(frozen=True)
class CockpitState:
    vehicle_name: Tri = UNKNOWN
    vehicle_class_name: Tri = UNKNOWN
    vehicle_manufacturer: Tri = UNKNOWN
    vehicle_type: Tri = UNKNOWN            # "SPACESHIP" | "GROUND" | "GRAVLEV" | "BOAT"
    lights_enabled: Tri = UNKNOWN
    shield_level: Tri = UNKNOWN            # 0..1
    shield_faces: Tri = UNKNOWN            # tuple of 1, 2 or 4 ratios: Front, Back, Left, Right
    health: Tri = UNKNOWN                  # 0..1
    master_mode: Tri = UNKNOWN             # "NAVIGATION" | "SCM" | "STEALTH"
    master_mode_spooled: Tri = UNKNOWN
    vtol: Tri = UNKNOWN
    ifcs_coupled: Tri = UNKNOWN            # Known(Availability)
    ifcs_cruise_mode: Tri = UNKNOWN
    ifcs_speed_limiter: Tri = UNKNOWN
    ifcs_esp: Tri = UNKNOWN
    ifcs_g_safe: Tri = UNKNOWN
    ifcs_proximity_assist: Tri = UNKNOWN
    speed: Tri = UNKNOWN                   # m/s
    altitude: Tri = UNKNOWN                # m above sea level, only near a planet
    vertical_speed: Tri = UNKNOWN          # m/s
    atmospheric_density: Tri = UNKNOWN     # kg/m3, of the air around the ship (a hangar's too)
    heading: Tri = UNKNOWN                 # degrees 0..360
    g_meter: Tri = UNKNOWN                 # Known(Gauge(current, peak))
    boost_engaged: Tri = UNKNOWN
    boost_reserves: Tri = UNKNOWN          # 0..1
    boost_critical: Tri = UNKNOWN          # below the game's threshold: no boost until it has refilled
    power_powerplants: Tri = UNKNOWN
    power_engines: Tri = UNKNOWN
    power_weapons: Tri = UNKNOWN
    power_coolers: Tri = UNKNOWN
    power_life_support: Tri = UNKNOWN
    power_gravity_generators: Tri = UNKNOWN
    power_sensors: Tri = UNKNOWN
    power_shield_generators: Tri = UNKNOWN
    power_shield_emitters: Tri = UNKNOWN
    # the four annunciators ShipState does not carry (its shld/wpn/qdrv/prox/misl/hit are the rest)
    ann_pwr: Tri = UNKNOWN
    ann_thr: Tri = UNKNOWN
    ann_cool: Tri = UNKNOWN
    ann_radr: Tri = UNKNOWN
    # actor
    player_name: Tri = UNKNOWN
    crime_stat: Tri = UNKNOWN
    operator_mode: Tri = UNKNOWN
    location_hierarchy: Tri = UNKNOWN      # tuple of names, outermost first
    armistice_zone: Tri = UNKNOWN
    jurisdiction: Tri = UNKNOWN
    # on foot / seated
    locomotion: Tri = UNKNOWN              # "ON_FOOT" | "EVA" | "SEATED"
    crew_role: Tri = UNKNOWN               # "PILOT" | "GUNNER" | "CREW"
    seat_name: Tri = UNKNOWN
    uec_balance: Tri = UNKNOWN             # int
    vital_health: Tri = UNKNOWN            # Known(Gauge(current, max))
    vital_oxygen: Tri = UNKNOWN
    vital_hunger: Tri = UNKNOWN
    vital_thirst: Tri = UNKNOWN
    vital_body_temperature: Tri = UNKNOWN  # Gauge in degrees Celsius
    heart_rate: Tri = UNKNOWN              # bpm
    gravity: Tri = UNKNOWN                 # G
    pressure: Tri = UNKNOWN                # atmospheres
    intoxication_level: Tri = UNKNOWN      # 0 sober .. 3 overdosed
    external_temperature: Tri = UNKNOWN    # degrees Celsius outside the suit
    ambient_radiation_rate: Tri = UNKNOWN
    breathable_atmosphere: Tri = UNKNOWN
    # translate_cockpit: Known(ContractFrame); StateStore.cockpit_snapshot: Known(ContractDetails)
    tracked_contract: Tri = UNKNOWN


COCKPIT_READS: dict[str, tuple[Pair, ...]] = {name: spec.reads for name, spec in _SPECS.items()}


def translate_cockpit(msg, unsupported: set[Pair]) -> CockpitState:
    """`unsupported` is `verify.unsupported(checks)`."""
    return CockpitState(**{
        name: UNSUPPORTED if unsupported.intersection(spec.reads) else spec.read(msg)
        for name, spec in _SPECS.items()
    })
