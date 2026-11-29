from scfm.schema.diff import diff
from scfm.schema.pool import load_pool
from scfm.schema.verify import FieldReq, RpcReq, unsupported, verify

from schema_fixtures import DEP, PKG, make_files

GEAR = FieldReq(f"{PKG}.VehicleFlightState", "gear", "enum", presence=True,
                type_name=f"{PKG}.VehicleComponentDeploymentState",
                enum_values=(DEP + "RETRACTED", DEP + "DEPLOYED"))
LANDED = FieldReq(f"{PKG}.VehicleFlightState", "is_landed", "bool", presence=False)
STREAM = RpcReq(f"{PKG}.GameTelemetryService", "TelemetryStream",
                f"{PKG}.TelemetryStreamRequest", f"{PKG}.TelemetryStreamResponse",
                server_streaming=True)


def check(files, *reqs):
    return verify(load_pool(files), reqs)


def test_everything_passes_on_the_expected_schema():
    assert all(c.ok for c in check(make_files(), GEAR, LANDED, STREAM))


def test_renumbering_is_harmless():
    assert all(c.ok for c in check(make_files(gear_number=7), GEAR))


def test_lost_presence_fails():
    [c] = check(make_files(gear_optional=False), GEAR)
    assert not c.ok and "presence" in c.reason


def test_changed_type_fails():
    [c] = check(make_files(gear_type="bool"), GEAR)
    assert not c.ok and "type" in c.reason


def test_missing_enum_value_fails():
    req = FieldReq(GEAR.message, "gear", "enum", presence=True, type_name=GEAR.type_name,
                   enum_values=(DEP + "STOWED",))
    [c] = check(make_files(), req)
    assert not c.ok and DEP + "STOWED" in c.reason


def test_missing_field_and_missing_message_fail():
    a, b = check(make_files(), FieldReq(GEAR.message, "nope", "bool"),
                 FieldReq(f"{PKG}.Nope", "x", "bool"))
    assert not a.ok and "no field" in a.reason
    assert not b.ok and "no message" in b.reason


def test_rpc_must_still_be_server_streaming():
    files = make_files()
    files["sc/game/telemetry/v1/api.proto"].service[0].method[0].server_streaming = False
    [c] = check(files, STREAM)
    assert not c.ok and "streaming" in c.reason


def test_unsupported_lists_only_failed_fields():
    checks = check(make_files(gear_optional=False), GEAR, LANDED, STREAM)
    assert unsupported(checks) == {(GEAR.message, "gear")}


# ---- diff ----

def test_diff_of_identical_schemas_is_empty():
    assert diff(make_files(), make_files()) == []


def test_diff_reports_each_kind_of_change():
    text = [str(c) for c in diff(make_files(), make_files(gear_number=7, gear_optional=False,
                                                          extra_field=True))]
    assert any("VehicleFlightState.vtol_mode" in t and t.startswith("+") for t in text)
    assert any("gear" in t and "2 -> 7" in t for t in text)
    assert any("gear" in t and "presence" in t for t in text)


def test_diff_reports_a_removed_message():
    old, new = make_files(), make_files()
    del new["sc/game/telemetry/v1/api.proto"].message_type[0]   # TelemetryStreamRequest
    assert any(str(c).startswith("-") and "TelemetryStreamRequest" in str(c) for c in diff(old, new))


def test_listing_shows_number_type_and_presence():
    from scfm.schema.diff import listing
    lines = listing(make_files())
    assert any(l.endswith("VehicleFlightState.gear  sc.game.telemetry.v1.VehicleComponentDeploymentState (2) optional")
               for l in lines)
    assert any(l.endswith("VehicleFlightState.is_landed  bool (1)") for l in lines)


# ---- repeated (phase A: weapons, countermeasures) ----

from phase_a_schema import PKG as PA_PKG, make_files as phase_a_files  # noqa: E402

WEAPONS = FieldReq(f"{PA_PKG}.WeaponsFrame", "weapons", "message",
                   type_name=f"{PA_PKG}.WeaponState", repeated=True)


def test_repeated_field_passes_when_still_repeated():
    assert all(c.ok for c in check(phase_a_files(), WEAPONS))


def test_repeated_to_singular_fails():
    files = phase_a_files()
    msg = next(m for m in files["sc/game/telemetry/v1/types.proto"].message_type
               if m.name == "WeaponsFrame")
    next(f for f in msg.field if f.name == "weapons").label = 1  # LABEL_OPTIONAL
    [c] = check(files, WEAPONS)
    assert not c.ok and "repeated" in c.reason


def test_singular_to_repeated_fails():
    files = phase_a_files()
    req = FieldReq(f"{PA_PKG}.WeaponsFrame", "preset_name", "string")
    msg = next(m for m in files["sc/game/telemetry/v1/types.proto"].message_type
               if m.name == "WeaponsFrame")
    next(f for f in msg.field if f.name == "preset_name").label = 3  # LABEL_REPEATED
    [c] = check(files, req)
    assert not c.ok and "singular" in c.reason
