"""A hand-built, phase-A-shaped telemetry schema, in code. No third-party .proto.

Same layout facts as the 5.0 schema (design doc §2.3): proto3
`optional` parents and enums, nested enums with long prefixes, repeated weapons
and countermeasures, non-optional scalars, and the GameTelemetryService stream.
Fields phase A never reads are mostly left out; a few are kept so the messages
look like the real ones. `frame(pool, {...})` builds a response from a dict.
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
          "double": F.TYPE_DOUBLE, "uint64": F.TYPE_UINT64}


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


def make_files(*, legacy=False):
    types = FDP(name=TYPES, package=PKG, syntax="proto3")
    _enum(types, "VehicleComponentDeploymentState", DEP,
          ("RETRACTED", "DEPLOYING", "DEPLOYED", "RETRACTING"))
    dep = "VehicleComponentDeploymentState"

    _message(types, "VehicleFlightState",
             ("is_landed", 1, "bool"),
             ("gear", 2, "enum", dep, "optional"),
             ("vtol", 3, "enum", dep, "optional"),
             ("transformation", 4, "enum", dep, "optional"))
    _message(types, "VehicleFlightInstruments",
             ("speed", 1, "float"), ("hydrogen_fuel", 2, "float"),
             (("quantum_fuel", 3, "float") if legacy else ("quantum_fuel", 3, "float", "optional")),
             ("altitude", 6, "float"), ("radar_altitude", 7, "float"))
    _message(types, "VehicleFlight",
             ("state", 1, "message", "VehicleFlightState"),
             ("instruments", 3, "message", "VehicleFlightInstruments"))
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

    _message(types, "VehicleState",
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
    svc = api.service.add(name="GameTelemetryService")
    svc.method.add(name="TelemetryStream", input_type=f".{PKG}.TelemetryStreamRequest",
                   output_type=f".{PKG}.TelemetryStreamResponse", server_streaming=True)
    return {TYPES: types, API: api}


def make_pool():
    return load_pool(make_files())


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


def S(**fields):
    """A ShipState from plain values; Known and the markers pass through."""
    from scfm.state.model import ShipState
    from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known

    def wrap(v):
        return v if v is UNKNOWN or v is UNSUPPORTED or isinstance(v, Known) else Known(v)
    return ShipState(**{k: wrap(v) for k, v in fields.items()})
