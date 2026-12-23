"""The mock session: one deterministic hauling run, written as a version 2 recording.

A loop of 150 s at 5 Hz: parked and loading at Lorville, takeoff, cruise (with a light hit),
quantum travel to Area18 (in NAV, shields down), approach, landing, delivery. Three hauling contracts come from
synthetic Game.log lines (same shapes as the real log, no player handle or id anywhere); the
tracked one also comes through the telemetry's `tracked_contract`. Everything is invented.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from collections.abc import Iterable
from pathlib import Path

from google.protobuf import json_format

from scfm.mock.schema import frame, make_pool
from scfm.telemetry.session import make_header

LOOP_S = 150
HZ = 5
SHIP_CLASS = "CRUS_Starlifter_C2"
DISTANCE_M = 22e9                        # quantum leg Hurston -> ArcCorp, roughly
TRAVEL = (70.0, 100.0)                   # seconds of the loop spent in quantum travel

_M = tuple(f"{n}0000000-mock-4000-8000-00000000000{n}" for n in (1, 2, 3))
_DEF = tuple(f"{n}0000000-mock-4def-8000-00000000000{n}" for n in (1, 2, 3))
_TITLES = ("Member Rank - Small Cargo Haul", "Senior Rank - Medium Cargo Haul",
           "Experienced Rank - Large Cargo Haul")
# per contract: (goods, pickup, ((drop-off, SCU), ...)). Together they exceed the C2's hold (696), so
# the Titanium only fits once something has been unloaded. UEX has a distance for every pair of these
# stations (it has none between a station and the city under it).
_HAULS = (("Waste", "Lorville", (("Area18", 146),)),
          ("Quartz", "Lorville", (("Area18", 164), ("Seraphim Station", 127))),
          ("Titanium", "Port Tressler", (("Seraphim Station", 420),)))
# one pickup bigger than the hold: no route can exist (tests)
OVER_CAPACITY_HAULS = _HAULS[:2] + (("Titanium", "Port Tressler", (("Seraphim Station", 820),)),)


def _objective(kind: str, contract: int, leg: int = 0) -> str:
    return f"{kind}_mock000{contract + 1}-0000-4000-8000-000000000001_{leg}"


# ---- Game.log ----

def _gamelog(started_at: dt.datetime, hauls: tuple) -> list[tuple[float, str]]:
    lines: list[tuple[float, str]] = []

    def add(t: float, text: str) -> None:
        stamp = (started_at + dt.timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
        lines.append((t, f"<{stamp}Z> [Notice] {text}"))

    def note(t: float, text: str, mission: str, objective: str = "") -> None:
        add(t, f'<SHUDEvent_OnNotification> Added notification "{text}: " [9] to queue. '
               f"New queue size: 1, MissionId: [{mission}], ObjectiveId: [{objective}] "
               "[Team_CoreGameplayFeatures][Missions][Comms]")

    def state(t: float, mission: str, objective: str) -> None:
        add(t, "<ObjectiveUpserted> Received ObjectiveUpserted push message for: "
               f"mission_id {mission} - objective_id {objective} - state "
               "MISSION_OBJECTIVE_STATE_COMPLETED - created 0 [Team_GameServices][Missions]")

    for n, (goods, pickup, drops) in enumerate(hauls):
        t = 0.4 + n * 0.6
        mission = _M[n]
        note(t, f"Contract Accepted:  {_TITLES[n]}", mission)
        objectives = [_objective("pickup", n)] + [_objective("dropoff", n, i)
                                                  for i in range(len(drops))]
        for objective in objectives:
            add(t + 0.1, "<CLocalMissionPhaseMarker::CreateMarker> Creating objective marker: "
                f"missionId [{mission}], generator name [Covalex_Hauling], contract "
                f"[HaulCargo_Mock_{n + 1}], contractDefinitionId[{_DEF[n]}], objectiveId "
                f"[{objective}], markerEntityId [1]")
        note(t + 0.2, f"New Objective: Collect {goods} from {pickup}.", mission, objectives[0])
        for i, (place, scu) in enumerate(drops):
            note(t + 0.3 + i * 0.1, f"New Objective: Deliver 0/{scu} SCU of {goods} to {place}",
                 mission, objectives[1 + i])

    state(11.0, _M[0], _objective("pickup", 0))              # loaded while parked at Lorville
    state(13.0, _M[1], _objective("pickup", 1))
    waste, quartz = hauls[0][2][0][1], hauls[1][2][0][1]
    note(138.0, f"New Objective: Deliver {waste}/{waste} SCU of Waste to Area18", _M[0],
         _objective("dropoff", 0))
    note(140.0, f"New Objective: Deliver {quartz}/{quartz} SCU of Quartz to Area18", _M[1],
         _objective("dropoff", 1))
    state(141.0, _M[0], _objective("dropoff", 0))
    add(143.0, "<MissionEnded> Received MissionEnded push message for: "
               f"mission_id {_M[0]} - mission_state MISSION_STATE_COMPLETED "
               "[Team_GameServices][Missions]")
    note(143.4, "Awarded 45,250 aUEC", "00000000-0000-0000-0000-000000000000")
    return lines


# ---- telemetry ----

def _curve(t: float, *points: tuple[float, float]) -> float:
    """Smoothstep between (time, value) keyframes, flat outside them."""
    if t <= points[0][0]:
        return points[0][1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t <= t1:
            x = (t - t0) / (t1 - t0)
            return v0 + (v1 - v0) * x * x * (3 - 2 * x)
    return points[-1][1]


def _altitude(t: float) -> float | None:
    if t < 55:
        return _curve(t, (18, 0), (28, 180), (55, 32_000))
    if t > 104:
        return _curve(t, (104, 32_000), (122, 900), (135, 0))
    return None                                      # deep space: no altitude


def _speed(t: float) -> float:
    wobble = 14 * math.sin(t / 2.3) * _curve(t, (26, 0), (32, 1), (48, 1), (55, 0))
    return max(0.0, wobble + _curve(
        t, (18, 0), (24, 35), (36, 190), (52, 230), (66, 1_150), (70, 1_150), (84, 195_000),
        (86, 195_000), (100, 1_100), (106, 620), (120, 210), (130, 45), (135, 0)))


def _quantum(t: float) -> dict:
    target = {"id": "mock-area18", "display_name": "Area18"}
    start, end = TRAVEL
    out = {"state": "OFF" if t < 22 or t >= 112 else "IDLE", "spool_ratio": 0,
           "calibration_ratio": 0}
    if 58 <= t < start:
        out["spool_ratio"] = _curve(t, (58, 0), (67, 1))
    if 60 <= t < start:
        out.update(state="ALIGNING", destination=target,
                   calibration_ratio=_curve(t, (60, 0), (69, 1)))
    elif start <= t < end:
        out.update(state="TRAVELING", destination=target, spool_ratio=1, calibration_ratio=1,
                   eta_seconds=end - t,
                   remaining_distance_m=_curve(t, (start, DISTANCE_M), (end, 12_000)))
    elif end <= t < end + 6:
        out["state"] = "COOLDOWN"
    out["state"] = "QUANTUM_TRAVEL_STATE_" + out["state"]
    return out


def _gear(t: float) -> str:
    name = ("DEPLOYED" if t < 22 else "RETRACTING" if t < 26 else "RETRACTED" if t < 116
            else "DEPLOYING" if t < 120 else "DEPLOYED")
    return "VEHICLE_COMPONENT_DEPLOYMENT_STATE_" + name


def _location(t: float) -> tuple[str, ...]:
    if t < 50:
        return ("Stanton", "Hurston", "Lorville")
    if t < TRAVEL[1]:
        return ("Stanton",)
    return ("Stanton", "ArcCorp", "Area18")


def _tracked(t: float, ends_at_ms: int, hauls: tuple) -> dict:
    n, done = 0, 0
    waste, everus = hauls[0][2][0][1], hauls[1][2][1][1]
    if t < 11:
        revision, text = 1, "Collect Waste from Lorville."
    elif t < 138:
        revision, text, done = 2, f"Deliver 0/{waste} SCU of Waste to Area18", 1
    elif t < 143:
        revision, text, done = 3, f"Deliver {waste}/{waste} SCU of Waste to Area18", 1
    else:                                            # the first one is finished
        revision, text, done, n = 4, f"Deliver 0/{everus} SCU of Quartz to Seraphim Station", 2, 1
    return {"revision": revision, "details": {
        "contract_id": _DEF[n], "title": _TITLES[n], "giver_name": "Covalex",
        "current_objective": {"text": text}, "objectives_completed": done,
        "objectives_total": len(hauls[n][2]) + 1, "ends_at_unix_ms": ends_at_ms}}


def _frame(t: float, sequence: int, ends_at_ms: int, hauls: tuple) -> dict:
    landed = t < 18 or t >= 135
    engines = 8 <= t < 146
    spooled = 58 <= t < TRAVEL[1]
    nav = 52 <= t < 106
    hit = 40 <= t < 42
    door = ("OPENED", "UNLOCKED") if t < 14 or t >= 139 else ("CLOSED", "LOCKED")
    # the light hit, then the master mode: NAV takes the shields down, SCM charges them again
    shields = _curve(t, (39.5, 1), (42, 0.58), (44, 0.62), (51, 1), (52, 1), (58, 0), (106, 0), (116, 1))
    altitude = _altitude(t)
    later = _altitude(t + 1 / HZ)
    climb = (later - altitude) * HZ if altitude is not None and later is not None else 0
    turn = abs(math.sin(t / 3.1)) * (0 if landed else 1)

    def on(value: bool) -> dict:
        return {"enabled": True, "active": value}

    instruments = {
        "speed": _speed(t), "vertical_speed_indicator": climb,
        "heading": (212 + _curve(t, (18, 0), (60, 85), (70, 96), (104, 96), (135, 171))) % 360,
        "g_meter": {"current": 1.0 + 1.6 * turn, "max": 4.8},
        "boost": {"engaged": 30 <= t < 35, "output": 1.0 if 30 <= t < 35 else 0.0,
                  "reserves": _curve(t, (30, 1), (35, 0.45), (55, 1))},
        "hydrogen_fuel": _curve(t, (8, 0.91), (70, 0.74), (100, 0.73), (135, 0.62)),
        "quantum_fuel": _curve(t, (TRAVEL[0], 0.86), (TRAVEL[1], 0.61)),
        "radar_altitude": altitude if altitude is not None and altitude < 2_000 else 0,
    }
    if altitude is not None:
        instruments["altitude"] = altitude
    annunciators = {name: "ANNUNCIATOR_STATE_NOMINAL" for name in
                    ("pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl")}
    if not engines:
        annunciators.update(pwr="ANNUNCIATOR_STATE_OFF", thr="ANNUNCIATOR_STATE_OFF")
    if 40 <= t < 46:
        annunciators["shld"] = "ANNUNCIATOR_STATE_MINOR_ON"
    if hit:
        annunciators["hit"] = "ANNUNCIATOR_STATE_MINOR_FLASHING"
    ratio = lambda current, maximum=100: {"current": current, "max": maximum}

    return {
        "header": {"sequence": sequence},
        "vehicle": {"state": {
            "name": "C2 Hercules", "class_name": SHIP_CLASS,
            "manufacturer": "Crusader Industries", "type": "VEHICLE_TYPE_SPACESHIP",
            "lights_enabled": t >= 16,
            "shields": {"level": shields,
                        "faces": [shields ** 2, shields ** 0.8, shields, shields]},
            "health": _curve(t, (40, 1), (43, 0.93)),
            "master_mode": {"mode": "VEHICLE_MASTER_MODE_" + ("NAVIGATION" if nav else "SCM"),
                            "spooled": spooled},
            "doors": {"open_state": "DOOR_OPEN_STATE_" + door[0],
                      "lock_state": "DOOR_LOCK_STATE_" + door[1]},
            "power": {name: engines or name == "life_support" for name in
                      ("powerplants", "engines", "weapons", "coolers", "life_support",
                       "gravity_generators", "sensors", "shield_generators", "shield_emitters")},
            "annunciators": annunciators,
            "flight": {
                "state": {"is_landed": landed, "gear": _gear(t),
                          "vtol": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED",
                          "transformation": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED"},
                "settings": {"ifcs_coupled": on(True), "ifcs_esp": on(False),
                             "ifcs_gravity_compensation": on(True), "ifcs_g_safe": on(True),
                             "ifcs_cruise_mode": on(36 <= t < 52),
                             "ifcs_speed_limiter": on(not nav),
                             "ifcs_proximity_assist": on(t < 26 or t >= 116)},
                "instruments": instruments},
            "quantum_travel": _quantum(t)}},
        "weapons": {
            "settings": {"gimbals_locked": False},
            "weapons": [{"name": "Turret", "is_powered": engines,
                         "ready_to_fire": engines and not landed and not nav,
                         "contained_in_preset": True}],
            "countermeasures": [
                {"type": "COUNTERMEASURE_TYPE_DECOY", "amount": 24 if t < 41 else 22},
                {"type": "COUNTERMEASURE_TYPE_NOISE", "amount": 8}]},
        "actor": {
            "vitals": {"health": ratio(100), "oxygen": ratio(100),
                       "hunger": ratio(_curve(t, (0, 82), (150, 80))),
                       "thirst": ratio(_curve(t, (0, 76), (150, 73))),
                       "body_temperature": ratio(36.8, 42), "heart_rate": 68 + 30 * turn,
                       "gravity": 1.0, "pressure": 1.0},
            "environment": {"external_temperature": 21, "breathable_atmosphere": True},
            "state": {
                "locomotion": "ACTOR_LOCOMOTION_STATE_SEATED",
                "crew_role": "ACTOR_CREW_ROLE_PILOT", "seat_name": "Pilot",
                "uec_balance": 182_400 + (45_250 if t >= 143 else 0),
                "operator_mode": "ACTOR_OPERATOR_MODE_"
                                 + ("QUANTUM_NAVIGATION" if nav else "FLIGHT"),
                "location": {"hierarchy": [{"display_name": n} for n in _location(t)],
                             "armistice_zone": t < 26 or t >= 120},
                "tracked_contract": _tracked(t, ends_at_ms, hauls)}},
    }


def write(path: str | Path, *, started_at: dt.datetime, hauls: tuple = _HAULS) -> Path:
    """Write the whole loop to `path`; the same `started_at` gives the same bytes. Blocking."""
    ends_at_ms = int((started_at + dt.timedelta(minutes=45)).timestamp() * 1000)
    return save(path, started_at, _gamelog(started_at, hauls),
                ((i / HZ, _frame(i / HZ, i + 1, ends_at_ms, hauls)) for i in range(LOOP_S * HZ)))


def save(path: str | Path, started_at: dt.datetime, lines: list[tuple[float, str]],
         frames: Iterable[tuple[float, dict]]) -> Path:
    """Write Game.log lines and frames, each with its time in seconds, as one recording."""
    path = Path(path)
    pool = make_pool()
    items = [(t, "gamelog", line) for t, line in lines]
    for t, fields in frames:
        msg = frame(pool, fields)
        items.append((t, "frame", json_format.MessageToDict(
            msg, preserving_proto_field_name=True)))
    items.sort(key=lambda item: item[0])            # stable: log lines before the same frame
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(make_header(pool, started_at)) + "\n")
        for t, kind, payload in items:
            out.write(json.dumps({"t": round(t, 3), kind: payload}) + "\n")
    tmp.replace(path)
    return path
