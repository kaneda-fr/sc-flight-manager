"""PHASE_A must cover everything ShipState reads, and hold on a phase-A-shaped schema."""
from phase_a_schema import PKG, make_files
from scfm.schema.pool import load_pool
from scfm.schema.requirements import PHASE_A
from scfm.schema.verify import FieldReq, unsupported, verify
from scfm.state.translate import READS


def test_phase_a_verifies_fully_green_against_the_phase_a_schema():
    checks = verify(load_pool(make_files()), PHASE_A)
    assert [(c.req, c.reason) for c in checks if not c.ok] == []
    assert unsupported(checks) == set()


def test_every_pair_ship_state_reads_is_a_phase_a_requirement():
    required = {(r.message, r.field) for r in PHASE_A if isinstance(r, FieldReq)}
    read = {pair for pairs in READS.values() for pair in pairs}
    assert read - required == set()


def test_new_requirements_pin_cardinality_and_enum_values():
    by_key = {(r.message, r.field): r for r in PHASE_A if isinstance(r, FieldReq)}
    weapons = by_key[(f"{PKG}.WeaponsFrame", "weapons")]
    cms = by_key[(f"{PKG}.WeaponsFrame", "countermeasures")]
    assert weapons.repeated and cms.repeated
    assert by_key[(f"{PKG}.TelemetryStreamResponse", "weapons")].presence
    assert by_key[(f"{PKG}.VehicleDoorState", "lock_state")].enum_values == (
        "DOOR_LOCK_STATE_LOCKED", "DOOR_LOCK_STATE_UNLOCKED")
    ctype = by_key[(f"{PKG}.Countermeasures", "type")]
    assert ctype.type_name == f"{PKG}.Countermeasures.CountermeasureType"
    assert set(ctype.enum_values) == {"COUNTERMEASURE_TYPE_DECOY", "COUNTERMEASURE_TYPE_NOISE"}
    assert by_key[(f"{PKG}.Countermeasures", "amount")].kind == "uint32"
    assert by_key[(f"{PKG}.VehiclePowerState", "weapons")].kind == "bool"


def test_a_schema_that_loses_a_read_field_marks_its_ship_state_field_unsupported():
    from phase_a_schema import frame
    from scfm.state.translate import translate
    from scfm.state.tri import UNSUPPORTED
    files = make_files()
    types = files["sc/game/telemetry/v1/types.proto"]
    cm = next(m for m in types.message_type if m.name == "Countermeasures")
    del cm.field[1]                                     # amount is gone
    pool = load_pool(files)
    bad = unsupported(verify(pool, PHASE_A))
    assert bad == {(f"{PKG}.Countermeasures", "amount")}
    s = translate(frame(pool, {}), bad)
    assert s.decoys is UNSUPPORTED and s.noise is UNSUPPORTED and s.gear is not UNSUPPORTED
