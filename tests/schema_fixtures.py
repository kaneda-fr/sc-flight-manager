"""Hand-built telemetry descriptors and a fake StarCitizen.exe around them.

Mirrors the real layout: two files in one package, api.proto importing
types.proto, enum values with long prefixes, a proto3 `optional` field.
"""
import struct

from google.protobuf import descriptor_pb2

FDP = descriptor_pb2.FileDescriptorProto
F = descriptor_pb2.FieldDescriptorProto
PKG = "sc.game.telemetry.v1"
TYPES = "sc/game/telemetry/v1/types.proto"
API = "sc/game/telemetry/v1/api.proto"
DEP = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_"


def make_files(*, gear_optional=True, gear_number=2, gear_type="enum", extra_field=False, actions=False):
    types = FDP(name=TYPES, package=PKG, syntax="proto3")
    e = types.enum_type.add(name="VehicleComponentDeploymentState")
    for n, v in [("UNSPECIFIED", 0), ("RETRACTED", 1), ("DEPLOYING", 2), ("DEPLOYED", 3), ("RETRACTING", 4)]:
        e.value.add(name=DEP + n, number=v)
    m = types.message_type.add(name="VehicleFlightState")
    m.field.add(name="is_landed", number=1, type=F.TYPE_BOOL, label=F.LABEL_OPTIONAL)
    gear = m.field.add(name="gear", number=gear_number, label=F.LABEL_OPTIONAL)
    if gear_type == "enum":
        gear.type = F.TYPE_ENUM
        gear.type_name = f".{PKG}.VehicleComponentDeploymentState"
    else:
        gear.type = F.TYPE_BOOL
    if gear_optional:
        m.oneof_decl.add(name="_gear")
        gear.oneof_index = 0
        gear.proto3_optional = True
    if extra_field:
        m.field.add(name="vtol_mode", number=9, type=F.TYPE_BOOL, label=F.LABEL_OPTIONAL)

    api = FDP(name=API, package=PKG, syntax="proto3", dependency=[TYPES])
    api.message_type.add(name="TelemetryStreamRequest")
    resp = api.message_type.add(name="TelemetryStreamResponse")
    resp.field.add(name="flight", number=3, type=F.TYPE_MESSAGE, label=F.LABEL_OPTIONAL,
                   type_name=f".{PKG}.VehicleFlightState")
    svc = api.service.add(name="GameTelemetryService")
    svc.method.add(name="TelemetryStream", input_type=f".{PKG}.TelemetryStreamRequest",
                   output_type=f".{PKG}.TelemetryStreamResponse", server_streaming=True)
    if actions:
        add_actions(api, svc)
    return {TYPES: types, API: api}


def add_actions(api, svc):
    """TriggerGameAction + ListTriggerableActions, shaped like the 5.0 api.proto."""
    st = api.enum_type.add(name="TriggerGameActionStatus")
    for i, n in enumerate(["UNSPECIFIED", "OK", "UNKNOWN_ACTION", "MAP_INACTIVE", "RATE_LIMITED",
                           "FAILED", "HOLD_NOT_ALLOWED", "FILTERED"]):
        st.value.add(name="TRIGGER_GAME_ACTION_STATUS_" + n, number=i)
    rq = api.message_type.add(name="TriggerGameActionRequest")
    rq.field.add(name="action_name", number=1, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    rs = api.message_type.add(name="TriggerGameActionResponse")
    rs.field.add(name="status", number=1, type=F.TYPE_ENUM, label=F.LABEL_OPTIONAL,
                 type_name=f".{PKG}.TriggerGameActionStatus")
    rs.field.add(name="message", number=2, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    api.message_type.add(name="ListTriggerableActionsRequest")
    ta = api.message_type.add(name="TriggerableAction")
    ta.field.add(name="action_name", number=1, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    ta.field.add(name="category", number=2, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    ta.field.add(name="holdable", number=3, type=F.TYPE_BOOL, label=F.LABEL_OPTIONAL)
    lr = api.message_type.add(name="ListTriggerableActionsResponse")
    lr.field.add(name="actions", number=1, type=F.TYPE_MESSAGE, label=F.LABEL_REPEATED,
                 type_name=f".{PKG}.TriggerableAction")
    svc.method.add(name="TriggerGameAction", input_type=f".{PKG}.TriggerGameActionRequest",
                   output_type=f".{PKG}.TriggerGameActionResponse")
    svc.method.add(name="ListTriggerableActions",
                   input_type=f".{PKG}.ListTriggerableActionsRequest",
                   output_type=f".{PKG}.ListTriggerableActionsResponse")


def version_resource(a, b, c, d):
    """VS_VERSION_INFO key, then VS_FIXEDFILEINFO: signature, struct version,
    file version MS, file version LS."""
    return ("VS_VERSION_INFO".encode("utf-16-le") + b"\x00\x00"
            + struct.pack("<IIII", 0xFEEF04BD, 0x00010000, a << 16 | b, c << 16 | d))


def fake_exe(files, version=(4, 10, 3, 12345)):
    """A blob shaped like the exe: PE-ish noise, the version resource, a decoy
    string that only *names* a telemetry .proto, and the descriptors in reverse
    dependency order (api before types)."""
    noise = b"\x00" * 16 + b"MZ\x90\x00 not a descriptor \x00" * 4
    decoy = b"\x0a" + bytes([len(b"sc/game/telemetry/v1/decoy.proto")]) + b"sc/game/telemetry/v1/decoy.proto"
    blobs = [f.SerializeToString() for f in reversed(list(files.values()))]
    parts = [noise, version_resource(*version) if version else b"", noise, decoy, noise]
    for blob in blobs:
        parts += [blob, noise]
    return b"".join(parts)
