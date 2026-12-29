"""A hand-built, 5.0-shaped telemetry schema, in code. No third-party .proto.

Used by mock mode (`scfm/mock/scenario.py`) and, through `tests/phase_a_schema.py`, by the
tests. Same layout facts as the 5.0 schema (design doc §2.3): proto3 `optional` parents and
enums, nested enums with long prefixes, repeated weapons and countermeasures, non-optional
scalars, and the GameTelemetryService stream. Fields the app never reads are mostly left
out; a few are kept so the messages look like the real ones. `frame(pool, {...})` builds a
response from a dict.
"""
from google.protobuf import descriptor_pb2, json_format

from scfm.schema.pool import load_pool, message_class

F = descriptor_pb2.FieldDescriptorProto
FDP = descriptor_pb2.FileDescriptorProto
PKG = "sc.game.telemetry.v1"
TYPES = "sc/game/telemetry/v1/types.proto"
API = "sc/game/telemetry/v1/api.proto"

DEP = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_"
ANN = "ANNUNCIATOR_STATE_"
OPEN = "DOOR_OPEN_STATE_"
LOCK = "DOOR_LOCK_STATE_"
CM = "COUNTERMEASURE_TYPE_"

_KINDS = {"bool": F.TYPE_BOOL, "float": F.TYPE_FLOAT, "uint32": F.TYPE_UINT32,
          "string": F.TYPE_STRING, "enum": F.TYPE_ENUM, "message": F.TYPE_MESSAGE,
          "double": F.TYPE_DOUBLE, "uint64": F.TYPE_UINT64, "int32": F.TYPE_INT32,
          "int64": F.TYPE_INT64}


def _enum(container, name, prefix, values):
    e = container.enum_type.add(name=name)
    for number, value in enumerate(("UNSPECIFIED", *values)):
        e.value.add(name=prefix + value, number=number)


def _message(container, name, *fields):
    """fields: (name, number, kind[, type_name][, 'optional' | 'repeated'])"""
    m = container.message_type.add(name=name)
    for fname, number, kind, *rest in fields:
        type_name = next((r for r in rest if r not in ("optional", "repeated")), None)
        f = m.field.add(name=fname, number=number, type=_KINDS[kind], label=F.LABEL_OPTIONAL)
        if type_name:
            f.type_name = f".{PKG}.{type_name}"
        if "repeated" in rest:
            f.label = F.LABEL_REPEATED
        if "optional" in rest:
            f.oneof_index = len(m.oneof_decl)
            f.proto3_optional = True
            m.oneof_decl.add(name=f"_{fname}")
    return m


def make_files(*, legacy=False, cockpit=True, actions=False):
    """`legacy` drops the 5.0 quantum contract; `cockpit=False` drops the 5.0 cockpit
    groups (shields, master mode, settings, actor, ...) and leaves altitude non-optional."""
    cockpit = cockpit and not legacy
    types = FDP(name=TYPES, package=PKG, syntax="proto3")
    _enum(types, "VehicleComponentDeploymentState", DEP,
          ("RETRACTED", "DEPLOYING", "DEPLOYED", "RETRACTING"))
    dep = "VehicleComponentDeploymentState"

    _message(types, "VehicleFlightState",
             ("is_landed", 1, "bool"),
             ("gear", 2, "enum", dep, "optional"),
             ("vtol", 3, "enum", dep, "optional"),
             ("transformation", 4, "enum", dep, "optional"))
    extra_instruments = ()
    extra_flight = ()
    if cockpit:
        _message(types, "Availability", ("enabled", 1, "bool"), ("active", 2, "bool"))
        _message(types, "Gauge", ("current", 1, "float"), ("max", 2, "float"))
        _message(types, "VehicleThrusterBoost", ("engaged", 1, "bool"), ("output", 2, "float"),
                 ("reserves", 3, "float"), ("critical", 4, "bool"))
        _message(types, "VehicleFlightSettings",
                 *((n, i, "message", "Availability") for i, n in enumerate(
                     ("ifcs_coupled", "ifcs_esp", "ifcs_gravity_compensation", "ifcs_g_safe",
                      "ifcs_cruise_mode"), 1)),
                 ("ifcs_spacebreak_enables_boost", 6, "bool"),
                 ("ifcs_speed_limiter", 7, "message", "Availability"),
                 ("ifcs_proximity_assist", 8, "message", "Availability"))
        extra_instruments = (("g_meter", 4, "message", "Gauge", "optional"),
                             ("boost", 5, "message", "VehicleThrusterBoost"),
                             ("vertical_speed_indicator", 8, "float"), ("heading", 10, "float"),
                             ("atmospheric_density", 11, "float"))
        extra_flight = (("settings", 2, "message", "VehicleFlightSettings"),)
    _message(types, "VehicleFlightInstruments",
             ("speed", 1, "float"), ("hydrogen_fuel", 2, "float"),
             (("quantum_fuel", 3, "float") if legacy else ("quantum_fuel", 3, "float", "optional")),
             (("altitude", 6, "float", "optional") if cockpit else ("altitude", 6, "float")),
             ("radar_altitude", 7, "float"), *extra_instruments)
    _message(types, "VehicleFlight",
             ("state", 1, "message", "VehicleFlightState"),
             ("instruments", 3, "message", "VehicleFlightInstruments"), *extra_flight)
    _message(types, "VehiclePowerState",
             *((n, i, "bool") for i, n in enumerate(
                 ("powerplants", "engines", "weapons", "coolers", "life_support",
                  "gravity_generators", "sensors", "shield_generators", "shield_emitters"), 1)))

    ann = _message(types, "VehicleAnnunciator",
                   *((n, i, "enum", "VehicleAnnunciator.AnnunciatorState") for i, n in enumerate(
                       ("pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl"), 1)))
    _enum(ann, "AnnunciatorState", ANN, ("NOMINAL", "OFF", "MINOR_FLASHING", "MINOR_ON",
                                         "MAJOR_FLASHING", "MAJOR_ON"))
    door = _message(types, "VehicleDoorState",
                    ("open_state", 1, "enum", "VehicleDoorState.DoorOpenState"),
                    ("lock_state", 2, "enum", "VehicleDoorState.DoorLockState"))
    _enum(door, "DoorOpenState", OPEN, ("OPENED", "CLOSED"))
    _enum(door, "DoorLockState", LOCK, ("UNLOCKED", "LOCKED"))

    extra_state = ()
    if cockpit:
        _enum(types, "VehicleType", "VEHICLE_TYPE_", ("SPACESHIP", "GROUND", "GRAVLEV", "BOAT"))
        _enum(types, "VehicleMasterMode", "VEHICLE_MASTER_MODE_", ("NAVIGATION", "SCM", "STEALTH"))
        _message(types, "VehicleShields", ("level", 1, "float"), ("faces", 2, "float", "repeated"))
        _message(types, "VehicleMasterModeState",
                 ("mode", 1, "enum", "VehicleMasterMode"), ("spooled", 2, "bool"))
        extra_state = (("name", 1, "string"), ("class_name", 2, "string"),
                       ("manufacturer", 3, "string"), ("type", 4, "enum", "VehicleType"),
                       ("lights_enabled", 5, "bool"),
                       ("shields", 10, "message", "VehicleShields", "optional"),
                       ("health", 11, "float", "optional"),
                       ("master_mode", 12, "message", "VehicleMasterModeState", "optional"))
    _message(types, "VehicleState", *extra_state,
             ("doors", 6, "message", "VehicleDoorState", "optional"),
             ("annunciators", 7, "message", "VehicleAnnunciator", "optional"),
             ("flight", 8, "message", "VehicleFlight", "optional"),
             ("power", 9, "message", "VehiclePowerState", "optional"))
    _message(types, "VehicleFrame", ("state", 2, "message", "VehicleState", "optional"))

    if not legacy:
        _enum(types, "QuantumTravelState", "QUANTUM_TRAVEL_STATE_",
              ("OFF", "IDLE", "ALIGNING", "TRAVELING", "COOLDOWN"))
        _message(types, "LocationName", ("id", 1, "string"), ("display_name", 2, "string"))
        _message(types, "VehicleQuantumTravel",
                 ("state", 1, "enum", "QuantumTravelState"),
                 ("spool_ratio", 2, "float"), ("calibration_ratio", 3, "float"),
                 ("destination", 4, "message", "LocationName", "optional"),
                 ("eta_seconds", 5, "float", "optional"),
                 ("remaining_distance_m", 6, "double", "optional"))
        state = next(m for m in types.message_type if m.name == "VehicleState")
        state.field.add(name="quantum_travel", number=13, type=F.TYPE_MESSAGE,
                        type_name=f".{PKG}.VehicleQuantumTravel", label=F.LABEL_OPTIONAL)

    _message(types, "WeaponsSettings", ("gimbals_locked", 1, "bool"))
    _message(types, "WeaponState",
             ("name", 1, "string"), ("is_powered", 2, "bool"),
             ("ready_to_fire", 3, "bool"), ("contained_in_preset", 4, "bool"))
    cm = _message(types, "Countermeasures",
                  ("type", 1, "enum", "Countermeasures.CountermeasureType"),
                  ("amount", 2, "uint32"))
    _enum(cm, "CountermeasureType", CM, ("DECOY", "NOISE"))
    _message(types, "WeaponsFrame",
             ("settings", 1, "message", "WeaponsSettings"),
             ("preset_index", 2, "uint32"), ("preset_name", 3, "string"),
             ("weapons", 4, "message", "WeaponState", "repeated"),
             ("countermeasures", 5, "message", "Countermeasures", "repeated"))

    api = FDP(name=API, package=PKG, syntax="proto3", dependency=[TYPES])
    api.message_type.add(name="TelemetryStreamRequest")
    _message(api, "TelemetryStreamResponse",
             ("vehicle", 3, "message", "VehicleFrame"),
             ("weapons", 4, "message", "WeaponsFrame"))
    if not legacy:
        _message(types, "FrameHeader", ("sequence", 1, "uint64"))
        response = next(m for m in api.message_type if m.name == "TelemetryStreamResponse")
        response.field.add(name="header", number=1, type=F.TYPE_MESSAGE,
                           type_name=f".{PKG}.FrameHeader", label=F.LABEL_OPTIONAL)
    if cockpit:
        _enum(types, "ActorOperatorMode", "ACTOR_OPERATOR_MODE_",
              ("INACTIVE", "FLIGHT", "COMBAT", "TURRET", "MISSILE", "SCANNING", "MINING",
               "QUANTUM_NAVIGATION", "REFUEL"))
        _message(types, "ActorLocation",
                 ("hierarchy", 1, "message", "LocationName", "repeated"),
                 ("jurisdiction", 2, "message", "LocationName", "optional"),
                 ("armistice_zone", 3, "bool"))
        _message(types, "ContractObjective", ("text", 1, "string"))
        _message(types, "ContractDetails",
                 ("contract_id", 1, "string"), ("title", 2, "string"), ("giver_name", 3, "string"),
                 ("current_objective", 4, "message", "ContractObjective", "optional"),
                 ("objectives_completed", 5, "uint32"), ("objectives_total", 6, "uint32"),
                 ("ends_at_unix_ms", 7, "int64", "optional"))
        _enum(types, "ActorLocomotionState", "ACTOR_LOCOMOTION_STATE_", ("ON_FOOT", "EVA", "SEATED"))
        _enum(types, "ActorCrewRole", "ACTOR_CREW_ROLE_", ("PILOT", "GUNNER", "CREW"))
        _message(types, "ActorVitals",
                 ("health", 1, "message", "Gauge"), ("oxygen", 2, "message", "Gauge"),
                 ("hunger", 3, "message", "Gauge"), ("thirst", 4, "message", "Gauge"),
                 ("body_temperature", 5, "message", "Gauge"), ("heart_rate", 7, "float"),
                 ("gravity", 8, "float"), ("pressure", 9, "float"),
                 ("intoxication_level", 10, "int32"))
        _message(types, "ActorEnvironment",
                 ("external_temperature", 1, "float"), ("ambient_radiation_rate", 2, "float"),
                 ("breathable_atmosphere", 3, "bool"))
        _message(types, "ActorContract", ("revision", 1, "uint32"),
                 ("details", 2, "message", "ContractDetails", "optional"))
        _message(types, "ActorState",
                 ("locomotion", 1, "enum", "ActorLocomotionState"),
                 ("crew_role", 2, "enum", "ActorCrewRole"), ("seat_name", 3, "string"),
                 ("uec_balance", 4, "int64"),
                 ("operator_mode", 5, "enum", "ActorOperatorMode", "optional"),
                 ("location", 6, "message", "ActorLocation", "optional"),
                 ("tracked_contract", 7, "message", "ActorContract", "optional"),
                 ("crime_stat", 8, "uint32"), ("player_name", 9, "string"))
        _message(types, "ActorFrame", ("vitals", 1, "message", "ActorVitals"),
                 ("state", 2, "message", "ActorState"),
                 ("environment", 3, "message", "ActorEnvironment"))
        response = next(m for m in api.message_type if m.name == "TelemetryStreamResponse")
        response.field.add(name="actor", number=6, type=F.TYPE_MESSAGE,
                           type_name=f".{PKG}.ActorFrame", label=F.LABEL_OPTIONAL)
        _message(types, "VideoMemory", ("used_mb", 1, "uint32"), ("budget_mb", 2, "uint32"))
        _message(types, "NetworkStats", ("ping_ms", 1, "float"), ("packet_loss_percent", 2, "float"))
        _message(types, "ServerPerformance", ("fps", 1, "float"))
        _message(types, "GameDebugInfo", ("fps", 1, "float"), ("frame_time_ms", 2, "float"),
                 ("main_thread_ms", 3, "float"), ("render_thread_ms", 4, "float"),
                 ("gpu_ms", 5, "float", "optional"), ("vram", 6, "message", "VideoMemory", "optional"),
                 ("network", 7, "message", "NetworkStats", "optional"),
                 ("server", 8, "message", "ServerPerformance", "optional"))
        _message(types, "GameFrame", ("debug", 1, "message", "GameDebugInfo", "optional"))
        event = _message(types, "GameEvent", ("type", 1, "enum", "GameEvent.GameEventType"))
        _enum(event, "GameEventType", "GAME_EVENT_TYPE_",
              ("ACTOR_SPAWN", "ACTOR_DEAD", "ACTOR_ENTER_SEAT", "ACTOR_LEAVE_SEAT", "ACTOR_RESPAWN", "ACTOR_DOWNED"))
        _message(types, "EventsFrame", ("events", 1, "message", "GameEvent", "repeated"))
        response.field.add(name="events", number=5, type=F.TYPE_MESSAGE,
                           type_name=f".{PKG}.EventsFrame", label=F.LABEL_OPTIONAL)
        response.field.add(name="game", number=7, type=F.TYPE_MESSAGE,
                           type_name=f".{PKG}.GameFrame", label=F.LABEL_OPTIONAL)
    svc = api.service.add(name="GameTelemetryService")
    svc.method.add(name="TelemetryStream", input_type=f".{PKG}.TelemetryStreamRequest",
                   output_type=f".{PKG}.TelemetryStreamResponse", server_streaming=True)
    if actions:
        _add_actions(api, svc)
    return {TYPES: types, API: api}


def _add_actions(api, svc):
    """TriggerGameAction + ListTriggerableActions, shaped like the 5.0 api.proto."""
    _enum(api, "TriggerGameActionStatus", "TRIGGER_GAME_ACTION_STATUS_",
          ("OK", "UNKNOWN_ACTION", "MAP_INACTIVE", "RATE_LIMITED", "FAILED",
           "HOLD_NOT_ALLOWED", "FILTERED"))
    _message(api, "TriggerGameActionRequest", ("action_name", 1, "string"))
    _message(api, "TriggerGameActionResponse",
             ("status", 1, "enum", "TriggerGameActionStatus"), ("message", 2, "string"))
    _message(api, "ListTriggerableActionsRequest")
    _message(api, "TriggerableAction",
             ("action_name", 1, "string"), ("category", 2, "string"), ("holdable", 3, "bool"))
    _message(api, "ListTriggerableActionsResponse",
             ("actions", 1, "message", "TriggerableAction", "repeated"))
    for name in ("TriggerGameAction", "ListTriggerableActions"):
        svc.method.add(name=name, input_type=f".{PKG}.{name}Request",
                       output_type=f".{PKG}.{name}Response")


def make_pool():
    """The full 5.0 shape: every requirement in `schema/requirements.py` verifies."""
    return load_pool(make_files(actions=True))


def frame(pool, data=None):
    """A TelemetryStreamResponse from a nested dict of field names. Unknown
    names raise, so a typo in a test cannot silently build an empty frame."""
    msg = message_class(pool, f"{PKG}.TelemetryStreamResponse")()
    return json_format.ParseDict(data or {}, msg)


def dep(name):
    return DEP + name


def ann(name):
    return ANN + name


def vehicle(*, flight_state=None, instruments=None, power=None, annunciators=None,
            doors=None):
    """Wrap the given sub-dicts in the vehicle -> state -> ... path."""
    state = {}
    flight = {}
    if flight_state is not None:
        flight["state"] = flight_state
    if instruments is not None:
        flight["instruments"] = instruments
    if flight:
        state["flight"] = flight
    for key, value in (("power", power), ("annunciators", annunciators), ("doors", doors)):
        if value is not None:
            state[key] = value
    return {"vehicle": {"state": state}}
