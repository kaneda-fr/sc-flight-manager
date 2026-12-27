"""Read-only cockpit presentation: one JSON-safe dict with every cockpit value.

Known -> the value, Unknown -> None, Unsupported -> None with "unsupported" in the
per-field availability map (same convention as `quantum_status`). Nothing is shown unless
the link is live, and nothing is invented: a missing value stays None.
"""
from __future__ import annotations

from dataclasses import fields as dc_fields, is_dataclass

from scfm.mission import resolve, scu_progress
from scfm.state.cockpit import CockpitState
from scfm.state.model import ShipState
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known

ANNUNCIATORS = ("pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl")
SHIELD_LOW = 0.5            # under this, a hit is critical
PROX_FAST = 50.0            # m/s; faster than this, something near is critical (to tune in game)
SLOW_S = 3.0                # a system's fault is critical once it has lasted so long
_FROM_SHIP = ("is_landed", "door_open", "gear", "transformation", "radar_altitude", "hydrogen_fuel",
              "quantum_fuel", "decoys", "noise")
# CockpitState fields shown as-is; annunciators are assembled separately
_FROM_COCKPIT = tuple(f.name for f in dc_fields(CockpitState) if not f.name.startswith("ann_"))
VALUE_KEYS = tuple("in_atmosphere" if k == "atmospheric_density" else k for k in _FROM_SHIP + _FROM_COCKPIT)


def _plain(value):
    """JSON-safe form of a Known value."""
    if isinstance(value, Known):
        return _plain(value.value)
    if value is UNKNOWN or value is UNSUPPORTED:     # a nested value that is not known
        return None
    if is_dataclass(value):
        return {f.name: _plain(getattr(value, f.name)) for f in dc_fields(value)}
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    return value


def _availability(value) -> str:
    return "known" if isinstance(value, Known) else "unsupported" if value is UNSUPPORTED else "unknown"


def _view(view: CockpitState) -> str:
    """"ship" when seated, "on_foot" when on foot or in EVA; with no locomotion, "ship" if a
    vehicle name is known, else "on_foot"."""
    locomotion = view.locomotion
    if isinstance(locomotion, Known):
        if locomotion.value == "SEATED":
            return "ship"
        if locomotion.value in ("ON_FOOT", "EVA"):
            return "on_foot"
    return "ship" if isinstance(view.vehicle_name, Known) else "on_foot"


def _typed(contract, override: str | None):
    """The tracked contract value plus its guessed (or overridden) mission type."""
    if not isinstance(contract, dict):
        return contract
    kind, source = resolve(contract.get("title"), contract.get("objective"), override)
    stops = [{**stop, "scu": _counted(stop.get("text"))} for stop in contract.get("stops") or ()]
    return {**contract, "stops": stops, "type": kind, "type_source": source, "scu": _scu_sum(stops)}


def _counted(text: str | None) -> dict | None:
    """The stop's SCU count; None for an objective that states none."""
    progress = scu_progress(text)
    return progress if progress and progress["total"] is not None else None


def _scu_sum(stops) -> dict | None:
    """SCU done/total over every stop that counts SCU, deliveries and pickups apart."""
    sums = {"deliver": None, "collect": None}
    for stop in stops:
        scu = stop["scu"]
        if scu is None:
            continue
        key = "collect" if scu["action"] == "collect" else "deliver"
        acc = sums[key] or {"done": 0, "total": 0}
        sums[key] = {"done": acc["done"] + scu["done"], "total": acc["total"] + scu["total"]}
    return sums if any(sums.values()) else None


class SlowAlarms:
    """Keeps a system's warning from turning red before it has lasted SLOW_S."""
    def __init__(self) -> None:
        self._since: dict[str, float] = {}

    def lasting(self, names: set[str], now: float) -> set[str]:
        self._since = {name: self._since.get(name, now) for name in names}
        return {name for name, since in self._since.items() if now - since >= SLOW_S}


class AirWatch:
    """In the air of a planet or not. The game gives an altitude only near one: without it, the air is a
    hangar's. Between the two limits the answer stays what it was, so that the lamp does not flicker."""
    ENTER, LEAVE = 0.01, 0.005              # kg/m3; placeholders: 0.00007 measured in space, 0.69 at 5 km

    def __init__(self) -> None:
        self._inside = False

    def inside(self, density: float | None, altitude: float | None) -> bool | None:
        if density is None:
            return None
        self._inside = altitude is not None and density > (self.LEAVE if self._inside else self.ENTER)
        return self._inside


def _critical(values: dict, slow: SlowAlarms, now: float) -> list[str]:
    """The warnings shown red whatever level the game gives them; one the game does not light stays dark.

    At once: a missile always, the telemetry has no distance for it; a hit when a shield is under half, or
    switched off; something near when flying fast. After SLOW_S: a power or thruster fault in flight, and
    shields all empty, except in NAV, which takes them down.
    """
    lit = {a for a, s in values["annunciators"].items() if s and s.startswith(("MINOR", "MAJOR"))}
    shields = [x for x in (values["shield_level"], *(values["shield_faces"] or ())) if x is not None]
    bare = values["power_shield_generators"] is False or any(x < SHIELD_LOW for x in shields)
    level, faces = values["shield_level"], values["shield_faces"]
    empty = level == 0 or level is None and bool(faces) and all(x == 0 for x in faces)
    flying, mode, speed = values["is_landed"] is False, values["master_mode"], values["speed"]
    at_once = {"misl": True, "hit": bare, "prox": speed is not None and speed > PROX_FAST}
    lasting = {"pwr": flying, "thr": flying, "shld": empty and mode is not None and mode != "NAVIGATION"}
    red = {a for a, yes in at_once.items() if yes and a in lit}
    red |= slow.lasting({a for a, yes in lasting.items() if yes and a in lit}, now)
    return [a for a in ANNUNCIATORS if a in red]


def cockpit_status(ship: ShipState | None, cockpit: CockpitState | None, link: str,
                   received_at: float | None = None, mission_override: str | None = None, *,
                   slow: SlowAlarms | None = None, now: float = 0.0, air: AirWatch | None = None) -> dict:
    """`slow` remembers, from one call to the next, since when (`now`) a fault has lasted; `air`, whether
    the ship was in an atmosphere."""
    ship, view = ship or ShipState(), cockpit or CockpitState()
    live = link == "live"
    raw = {**{k: getattr(ship, k) for k in _FROM_SHIP},
           **{k: getattr(view, k) for k in _FROM_COCKPIT}}
    annunciators = {a: getattr(view, "ann_" + a) if hasattr(view, "ann_" + a) else getattr(ship, a)
                    for a in ANNUNCIATORS}
    values = {k: _plain(v) if live and isinstance(v, Known) else None for k, v in raw.items()}
    values["tracked_contract"] = _typed(values["tracked_contract"], mission_override)
    density = values.pop("atmospheric_density")
    values["in_atmosphere"] = (air or AirWatch()).inside(density, values["altitude"])
    values["view"] = _view(view) if live and cockpit is not None else None
    values["annunciators"] = {a: v.value if live and isinstance(v, Known) else None
                              for a, v in annunciators.items()}
    availability = {k: _availability(v) for k, v in raw.items()}
    availability["in_atmosphere"] = availability.pop("atmospheric_density")
    availability["annunciators"] = {a: _availability(v) for a, v in annunciators.items()}
    status = ("auth_required" if link == "auth_required" else
              "stale" if link == "waiting" else "disconnected" if not live else
              "unavailable" if cockpit is None else "live")
    return {"status": status, "values": values, "availability": availability,
            "critical": _critical(values, slow or SlowAlarms(), now),
            "received_at": received_at if live else None}
