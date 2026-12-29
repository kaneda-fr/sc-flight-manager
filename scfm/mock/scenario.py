"""The mock session: one deterministic hauling run, written as a version 2 recording.

A loop of 225 s at 5 Hz: parked and loading at Lorville, takeoff, cruise (with a light hit),
quantum travel to Area18 (in NAV, shields down), a long way down, landing, delivery. Three hauling contracts come from
synthetic Game.log lines (same shapes as the real log, no player handle or id anywhere); the
tracked one also comes through the telemetry's `tracked_contract`. Along the way: monitored space, a refused
jump, a slow server, the hangar queue, and at the end a ship left behind that is destroyed and claimed, and a
death. Everything is invented.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from collections.abc import Iterable
from pathlib import Path

from google.protobuf import json_format

from scfm.landing import DEFAULT_BRAKE, target_speed
from scfm.mock.schema import frame, make_pool
from scfm.telemetry.session import make_header

FLIGHT_S = 150                           # the flight itself, whose times are used all over this file
HIGH_S = 75                              # the way down from high above, put in at _TOP
LOOP_S = FLIGHT_S + HIGH_S
PAD_M = 240.0                            # the ground's altitude above sea level
HZ = 5
SHIP_CLASS = "CRUS_Starlifter_C2"
DISTANCE_M = 22e9                        # quantum leg Hurston -> ArcCorp, roughly
POWER = (8.0, 146.0)                     # seconds of the loop with the ship powered
NAV = (52.0, 106.0)                      # seconds of the loop spent in the NAV master mode
TRAVEL = (70.0, 100.0)                   # seconds of the loop spent in quantum travel
DEATH_AT = round((148.0 + HIGH_S) * HZ)  # the frame that says the player died
_LEFT = "ANVL_C8_Pisces_100000000001"    # a ship of the player's left behind: made-up id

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

    def add(t: float, text: str, kind: str = " [Notice]") -> None:
        t += HIGH_S if t >= _TOP else 0
        stamp = (started_at + dt.timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
        lines.append((t, f"<{stamp}Z>{kind} {text}"))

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
    nav = "<{0}> [ItemNavigation][CL][1] | NOT AUTH | MOCK[1]|CSCItemNavigation::{1} [Team_CGP4][QuantumTravel]"
    add(60.0, nav.format("Player Selected Quantum Target - Local", "OnPlayerSelectedQuantumTarget|Player has "
                         "selected point 9 as their destination, routing locally"))
    add(60.1, nav.format("Calculate Route!", "CalculateRoute|Adding surface location 9 to end of route. "
                         "New final index 1"))
    add(60.15, nav.format("Found Obstruction while Routing - Routing Around", "ProcessNextNodeForRoute|"))
    add(60.2, nav.format("Calculate Route", "CalculateRoute|Successfully calculated route to 9 fuel estimate "
                         f"{DISTANCE_M / 1e9 * 5_000:.6f}"))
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

    none = "00000000-0000-0000-0000-000000000000"
    note(2.0, "Entered Monitored Space", none)
    add(5.0, "<Vehicle Control Flow> CVehicleMovementBase::ClearDriver: Local client node [-] releasing control "
             f"token for '{_LEFT}' [100000000001]")
    note(24.0, "Exited Monitored Space", none)
    add(57.0, "<QT Abort Reason Prep Failed> [QuantumDrive][AbortNotice] PrepForQT failed.")
    note(67.0, "Quantum Travel: Your destination is obstructed and Quantum Travel cannot be initiated.", none)
    note(108.0, "Entered Monitored Space", none)
    add(101.0, '<SHUDEvent_OnNotification> Added notification "Joined hangar queue.')
    add(101.0, 'Your place: 1. Max. estimated wait: 100.000000 s.: " [9] to queue.', kind="")            # its second line
    note(107.0, "Hangar Request Completed", none)
    note(143.6, "Received Blueprint: Mock Mining Head", none)
    add(144.0, f"<Vehicle Destroyed> Vehicle '{_LEFT}' [100000000001] class 'ANVL_C8_Pisces' (owner player [-], "
               "driver [0]) destroyed: reason [Collision] level [0] -> [2]")
    add(145.0, "<Claim request sent> Sending claim request [mock] to server")
    add(147.0, "<RmTokenResponseClaim> Received claim response [mock] from server, result: Success")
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


# The descent, from the ground up: on the guide's speed at the end, before that a pilot who comes in at
# 150 m/s, brakes late (PULL UP) and hard.
_DOWN, _FINAL, _HOLD, _TOP = 135.0, 122.0, 114.0, 104.0
_STEP = 0.05


def _descent() -> list[float]:
    """Altitudes every _STEP seconds, backwards from the touchdown to _HOLD."""
    heights, height, rate = [0.0], 0.0, 0.0
    for i in range(1, round((_DOWN - _HOLD) / _STEP) + 1):
        if i * _STEP <= _DOWN - _FINAL:
            rate = target_speed(height, DEFAULT_BRAKE)
        else:
            rate = min(150.0, rate + 40 * _STEP)
        height += rate * _STEP
        heights.append(height)
    return heights


_HEIGHTS = _descent()


def _from_high() -> list[tuple[float, float, float]]:
    """(height, total speed, descent rate) every _STEP seconds, backwards from _TOP: too fast at first, then on
    the guide's speed, and careless again at the end."""
    height = _HEIGHTS[-1] + 150 * (_HOLD - _TOP)
    out = []
    for i in range(round(HIGH_S / _STEP) + 1):
        back = i * _STEP
        on_path = target_speed(height, DEFAULT_BRAKE) * _curve(back, (0, 1), (HIGH_S - 22, 1), (HIGH_S - 12, 1.3))
        speed, sink = _curve(back, (0, 175), (8, on_path)), _curve(back, (0, .857), (8, .7))
        out.append((height, speed, speed * sink))
        height += speed * sink * _STEP
    return out


def _altitude(t: float) -> float | None:
    if t < 55:
        return _curve(t, (18, 0), (28, 180), (55, 32_000))
    if t >= _DOWN:
        return 0
    if t > _HOLD:
        x = (_DOWN - t) / _STEP
        i = int(x)
        return _HEIGHTS[i] + (x - i) * (_HEIGHTS[min(i + 1, len(_HEIGHTS) - 1)] - _HEIGHTS[i])
    if t >= _TOP:
        return _HEIGHTS[-1] + 150 * (_HOLD - t)
    return None                                      # deep space: no altitude


def _speed(t: float) -> float:
    if t >= _DOWN - 1 / HZ:
        return 0.0
    if _TOP <= t < _DOWN - 1 / HZ:
        descent = (_altitude(t) - _altitude(t + 1 / HZ)) * HZ
        return math.hypot(descent, _curve(t, (_TOP, 90), (120, 90), (130, 3), (_DOWN, 0)))
    wobble = 14 * math.sin(t / 2.3) * _curve(t, (26, 0), (32, 1), (48, 1), (55, 0))
    return max(0.0, wobble + _curve(
        t, (18, 0), (24, 35), (36, 190), (52, 230), (66, 1_150), (70, 1_150), (84, 195_000),
        (86, 195_000), (100, 1_100), (_TOP, 420)))


def _dock_speeds() -> list[float]:
    """Speeds every _STEP seconds, backwards from the pad: on the guide's path, after a late hard braking."""
    speeds, way = [0.0], 0.0
    for i in range(1, round((_DOWN - TRAVEL[1]) / _STEP) + 1):
        on_path = target_speed(way, DEFAULT_BRAKE)
        speed = on_path if i * _STEP <= 26 else min(420.0, speeds[-1] + 22 * _STEP)
        speeds.append(speed)
        way += speed * _STEP
    return speeds


_DOCK_SPEEDS = _dock_speeds()


def in_space(frame_: dict, t: float) -> None:
    """Turn the frame's take-off or landing into one at a station: no altitude, straight in or out."""
    state = frame_["vehicle"]["state"]
    instruments = state["flight"]["instruments"]
    instruments.pop("altitude", None)
    instruments.update(radar_altitude=0, vertical_speed_indicator=0)
    if t > TRAVEL[1]:
        instruments["speed"] = _DOCK_SPEEDS[max(0, round((_DOWN - t) / _STEP))]
        frame_["actor"]["state"]["location"]["armistice_zone"] = t >= 109
        if 121 <= t < 135:
            state["annunciators"]["prox"] = "ANNUNCIATOR_STATE_MINOR_ON"


def _quantum(t: float) -> dict:
    target = {"id": "mock-area18", "display_name": "Area18"}
    start, end = TRAVEL
    out = {"state": "OFF" if t < 22 or t >= 112 else "IDLE", "spool_ratio": 0,
           "calibration_ratio": 0}
    if NAV[0] <= t < start:                          # the drive spools as soon as the ship is in NAV, target or not
        out["spool_ratio"] = _curve(t, (NAV[0], 0), (NAV[0] + 9, 1))
    if 60 <= t < start:
        # as the game does: IDLE and no destination until the last moment
        out.update(calibration_ratio=_curve(t, (60, 0), (66, 1)))
        if t >= start - 0.5:
            out.update(state="ALIGNING", destination=target)
    elif start <= t < end:
        out.update(state="TRAVELING", destination=target, spool_ratio=1, calibration_ratio=1,
                   eta_seconds=end - t,
                   remaining_distance_m=_curve(t, (start, DISTANCE_M), (end, 12_000)))
    elif end <= t < _TOP:
        out["state"] = "COOLDOWN"
    out["state"] = "QUANTUM_TRAVEL_STATE_" + out["state"]
    return out


def _air(height: float) -> float:
    return 1.2 * math.exp(-max(0.0, height) / 8_500)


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
    engines = POWER[0] <= t < POWER[1]
    spooled = 58 <= t < TRAVEL[1]
    nav = NAV[0] <= t < NAV[1]
    hit = 39.5 <= t < 43
    door = ("OPENED", "UNLOCKED") if t < 14 or t >= 139 else ("CLOSED", "LOCKED")
    # the shields are empty without power and charge from 0 when it comes on; NAV takes them down, SCM charges them again
    charge = _curve(t, (POWER[0], 0), (POWER[0] + 10, 1), (52, 1), (58, 0), (106, 0), (116, 1)) if engines else 0
    # the light hit: separate shots at the front, one on the right; once the front is empty the hull takes the last two
    front = _curve(t, (39.5, 1), (39.6, 0.7), (40.3, 0.7), (40.4, 0.35), (41.1, 0.35), (41.2, 0), (44, 0), (51, 1))
    right = _curve(t, (40.7, 1), (40.8, 0.8), (44, 0.8), (51, 1))
    faces = [front * charge, charge, charge, right * charge]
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
                  "reserves": _curve(t, (30, 1), (35, 0.1), (55, 1)), "critical": 34 <= t < 40},
        "hydrogen_fuel": _curve(t, (8, 0.91), (70, 0.74), (100, 0.73), (135, 0.62)),
        "quantum_fuel": _curve(t, (TRAVEL[0], 0.86), (TRAVEL[1], 0.61)),
        "radar_altitude": altitude if altitude is not None and altitude < 2_000 else 0,
    }
    if altitude is not None:
        instruments["altitude"] = altitude + PAD_M
        instruments["atmospheric_density"] = _air(altitude)
    annunciators = {name: "ANNUNCIATOR_STATE_NOMINAL" for name in
                    ("pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl")}
    if not engines:
        annunciators.update(pwr="ANNUNCIATOR_STATE_OFF", thr="ANNUNCIATOR_STATE_OFF")
    if 40 <= t < 46:
        annunciators["shld"] = "ANNUNCIATOR_STATE_MINOR_ON"
    if 42.5 <= t < 50:                               # the last shot costs a thruster: amber, then red
        annunciators["thr"] = "ANNUNCIATOR_STATE_MINOR_ON"
    if hit:
        annunciators["hit"] = "ANNUNCIATOR_STATE_MINOR_FLASHING"
    ratio = lambda current, maximum=100: {"current": current, "max": maximum}

    return {
        "header": {"sequence": sequence},
        "vehicle": {"state": {
            "name": "C2 Hercules", "class_name": SHIP_CLASS,
            "manufacturer": "Crusader Industries", "type": "VEHICLE_TYPE_SPACESHIP",
            "lights_enabled": t >= 16,
            "shields": {"level": sum(faces) / 4,
                        "faces": faces},
            "health": _curve(t, (41.7, 1), (41.8, 0.97), (42.5, 0.97), (42.6, 0.93)),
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
                "uec_balance": 182_400 - (350 if t >= 15 else 0) + (45_250 if t >= 143 else 0),     # a fee
                "operator_mode": "ACTOR_OPERATOR_MODE_"
                                 + ("QUANTUM_NAVIGATION" if nav else "FLIGHT"),
                "location": {"hierarchy": [{"display_name": n} for n in _location(t)],
                             "armistice_zone": t < 26 or t >= 120},
                "tracked_contract": _tracked(t, ends_at_ms, hauls)}},
        "game": {"debug": _performance(t)},
    }


_FROM_HIGH = _from_high()


def _performance(t: float) -> dict:
    """Invented: smooth in flight, limited by the main thread near the ground."""
    main = 11 + 9 * (t < 30 or t >= 116) + 1.5 * math.sin(t)
    frame_ms = main + 0.8
    return {"fps": 1000 / frame_ms, "frame_time_ms": frame_ms, "main_thread_ms": main,
            "render_thread_ms": 4.0, "gpu_ms": 9.5, "vram": {"used_mb": 9200, "budget_mb": 15400},
            "network": {"ping_ms": 32 + 3 * math.sin(t / 5), "packet_loss_percent": 0},
            # 6 to 15 is usual; a slow spell in cruise, a bad one in the jump
            "server": {"fps": 2.0 if 80 <= t < 98 else 4.5 if 36 <= t < 56 else 11 + 2 * math.sin(t / 9)}}


def _loop_frame(t: float, sequence: int, ends_at_ms: int, hauls: tuple) -> dict:
    """The flight, held at _TOP for the way down from high above."""
    if sequence == DEATH_AT:
        out = _frame(t - HIGH_S, sequence, ends_at_ms, hauls)
        out["events"] = {"events": [{"type": "GAME_EVENT_TYPE_ACTOR_DEAD"}]}
        return out
    if not _TOP <= t < _TOP + HIGH_S:
        return _frame(t if t < _TOP else t - HIGH_S, sequence, ends_at_ms, hauls)
    out = _frame(_TOP, sequence, ends_at_ms, hauls)
    height, speed, sink = _FROM_HIGH[round((_TOP + HIGH_S - t) / _STEP)]
    out["vehicle"]["state"]["flight"]["instruments"].update(
        altitude=height + PAD_M, atmospheric_density=_air(height), radar_altitude=0, speed=speed, vertical_speed_indicator=-sink)
    return out


def write(path: str | Path, *, started_at: dt.datetime, hauls: tuple = _HAULS) -> Path:
    """Write the whole loop to `path`; the same `started_at` gives the same bytes. Blocking."""
    ends_at_ms = int((started_at + dt.timedelta(minutes=45)).timestamp() * 1000)
    return save(path, started_at, _gamelog(started_at, hauls),
                ((i / HZ, _loop_frame(i / HZ, i + 1, ends_at_ms, hauls)) for i in range(LOOP_S * HZ)))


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
