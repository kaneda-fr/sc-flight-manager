import dataclasses

import pytest

from phase_a_schema import DEP, PKG, ann, dep, frame, make_files, make_pool, vehicle
from scfm.schema.pool import load_pool
from scfm.state.model import ShipState
from scfm.state.translate import READS, translate
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known

FIELDS = [f.name for f in dataclasses.fields(ShipState) if f.name != "quantum_progress"]  # derived by the store
OPEN, LOCK, CM = "DOOR_OPEN_STATE_", "DOOR_LOCK_STATE_", "COUNTERMEASURE_TYPE_"


@pytest.fixture(scope="module")
def pool():
    return make_pool()


def run(pool, data=None, unsupported=()):
    return translate(frame(pool, data), set(unsupported))


def flight(**fs):
    return vehicle(flight_state=fs)


def instruments(**fs):
    return vehicle(instruments=fs)


def test_empty_frame_is_all_unknown(pool):
    state = run(pool)
    assert all(getattr(state, f) is UNKNOWN for f in FIELDS)


def test_every_ship_state_field_declares_what_it_reads():
    assert set(READS) == set(FIELDS)


def test_default_ship_state_is_all_unknown():
    assert all(getattr(ShipState(), f) is UNKNOWN for f in FIELDS)


def test_a_full_frame(pool):
    data = {
        **vehicle(
            flight_state={"is_landed": True, "gear": dep("DEPLOYED"),
                          "transformation": dep("RETRACTING")},
            instruments={"radar_altitude": 12.5, "hydrogen_fuel": 0.6, "quantum_fuel": 0.3},
            power={"engines": True, "shield_emitters": True, "weapons": True},
            annunciators={"shld": ann("NOMINAL"), "wpn": ann("OFF"), "qdrv": ann("MINOR_ON"),
                          "prox": ann("MAJOR_FLASHING"), "misl": ann("MAJOR_ON"),
                          "hit": ann("MINOR_FLASHING")},
            doors={"open_state": OPEN + "OPENED", "lock_state": LOCK + "UNLOCKED"}),
        "weapons": {"weapons": [{"ready_to_fire": False}, {"ready_to_fire": True}],
                    "countermeasures": [{"type": CM + "DECOY", "amount": 4},
                                        {"type": CM + "NOISE", "amount": 1}]},
    }
    s = run(pool, data)
    assert s == ShipState(
        is_landed=Known(True), gear=Known("DEPLOYED"), transformation=Known("RETRACTING"),
        radar_altitude=Known(12.5), hydrogen_fuel=Known(pytest.approx(0.6)),
        quantum_fuel=Known(pytest.approx(0.3)),
        engines=Known(True), shield_emitters=Known(True), weapons_powered=Known(True),
        shld=Known("NOMINAL"), wpn=Known("OFF"), qdrv=Known("MINOR_ON"),
        prox=Known("MAJOR_FLASHING"), misl=Known("MAJOR_ON"), hit=Known("MINOR_FLASHING"),
        door_open=Known(True), door_locked=Known(False),
        weapons_ready=Known(True), decoys=Known(4), noise=Known(1))


# ---- presence-based fields ----

@pytest.mark.parametrize("field", ["gear", "transformation"])
def test_absent_optional_enum_is_unknown_and_unspecified_is_unknown(pool, field):
    assert getattr(run(pool, flight(is_landed=True)), field) is UNKNOWN
    assert getattr(run(pool, flight(**{field: dep("UNSPECIFIED")})), field) is UNKNOWN


@pytest.mark.parametrize("name", ["RETRACTED", "DEPLOYING", "DEPLOYED", "RETRACTING"])
def test_deployment_names_are_short(pool, name):
    assert run(pool, flight(gear=dep(name))).gear == Known(name)


def test_is_landed_is_known_false_once_its_parent_is_present(pool):
    assert run(pool, vehicle(flight_state={})).is_landed == Known(False)
    assert run(pool, flight(is_landed=True)).is_landed == Known(True)


# ---- parents ----

WEAPON_FIELDS = ["weapons_ready", "decoys", "noise"]
POWER_FIELDS = ["engines", "shield_emitters", "weapons_powered"]
VEHICLE_FIELDS = [f for f in FIELDS if f not in WEAPON_FIELDS]
PARENT_CASES = [
    # (frame, fields that must be UNKNOWN because a parent is absent)
    ({}, FIELDS),
    ({"vehicle": {}}, VEHICLE_FIELDS),
    ({"vehicle": {"state": {}}}, VEHICLE_FIELDS),
    ({"vehicle": {"state": {"flight": {}}}}, VEHICLE_FIELDS),
    # power present but empty: the bools are Known(False), the rest still unknown
    (vehicle(power={}), [f for f in VEHICLE_FIELDS if f not in POWER_FIELDS]),
]


@pytest.mark.parametrize("data,unknown", PARENT_CASES)
def test_absent_parents_make_their_fields_unknown(pool, data, unknown):
    s = run(pool, data)
    for f in unknown:
        assert getattr(s, f) is UNKNOWN, f


def test_vehicle_present_with_no_weapons_frame_leaves_weapon_fields_unknown(pool):
    s = run(pool, flight(is_landed=True))
    assert (s.weapons_ready, s.decoys, s.noise) == (UNKNOWN,) * 3 and s.is_landed == Known(True)


def test_on_foot_has_weapons_unknown_without_vehicle(pool):
    s = run(pool, {"weapons": {"weapons": [{"ready_to_fire": True}]}})
    assert s.weapons_ready == Known(True) and s.engines is UNKNOWN


# ---- sentinels ----

@pytest.mark.parametrize("value,expected", [
    (0.0, UNKNOWN), ("3.4028234663852886e+38", UNKNOWN),   # FLT_MAX, as ParseDict wants it
    (2e38, UNKNOWN), ("Infinity", UNKNOWN), ("NaN", UNKNOWN), (0.5, Known(pytest.approx(0.5))), (49.9, Known(pytest.approx(49.9))),
    (9.9e5, Known(pytest.approx(9.9e5))),
    (7.790757e10, UNKNOWN),                          # over Hurston, away from the ground
])
def test_radar_altitude_sentinels(pool, value, expected):
    assert run(pool, instruments(radar_altitude=value)).radar_altitude == expected


def test_radar_altitude_absent_with_instruments_present_is_unknown(pool):
    assert run(pool, instruments(speed=100.0)).radar_altitude is UNKNOWN


@pytest.mark.parametrize("field", ["hydrogen_fuel"])
@pytest.mark.parametrize("value,expected", [
    (0.0, UNKNOWN), (0.05, Known(pytest.approx(0.05))), (1.0, Known(1.0)),
    (5000.0, Known(5000.0)),   # scale oddity is policy's call, not translate's
])
def test_fuel_zero_is_unknown(pool, field, value, expected):
    assert getattr(run(pool, instruments(**{field: value})), field) == expected


# ---- enums, doors, weapons ----

@pytest.mark.parametrize("field", ["shld", "wpn", "qdrv", "prox", "misl", "hit"])
@pytest.mark.parametrize("name", ["NOMINAL", "OFF", "MINOR_FLASHING", "MINOR_ON",
                                  "MAJOR_FLASHING", "MAJOR_ON"])
def test_annunciator_short_names(pool, field, name):
    s = run(pool, vehicle(annunciators={field: ann(name)}))
    assert getattr(s, field) == Known(name)


@pytest.mark.parametrize("field", ["shld", "wpn", "qdrv", "prox", "misl", "hit"])
def test_unspecified_or_unset_annunciator_is_unknown(pool, field):
    assert getattr(run(pool, vehicle(annunciators={})), field) is UNKNOWN
    assert getattr(run(pool, vehicle(annunciators={field: ann("UNSPECIFIED")})), field) is UNKNOWN


@pytest.mark.parametrize("open_state,lock_state,open_,locked", [
    ("OPENED", "LOCKED", Known(True), Known(True)),
    ("CLOSED", "UNLOCKED", Known(False), Known(False)),
    ("CLOSED", "LOCKED", Known(False), Known(True)),
    ("UNSPECIFIED", "UNSPECIFIED", UNKNOWN, UNKNOWN),
    ("OPENED", "UNSPECIFIED", Known(True), UNKNOWN),
])
def test_doors(pool, open_state, lock_state, open_, locked):
    s = run(pool, vehicle(doors={"open_state": OPEN + open_state, "lock_state": LOCK + lock_state}))
    assert (s.door_open, s.door_locked) == (open_, locked)


def test_doors_message_present_but_empty_is_unknown(pool):
    s = run(pool, vehicle(doors={}))
    assert (s.door_open, s.door_locked) == (UNKNOWN, UNKNOWN)


@pytest.mark.parametrize("ready,expected", [
    ([], UNKNOWN),
    ([False], Known(False)),
    ([False, True], Known(True)),
    ([True, True], Known(True)),
])
def test_weapons_ready_is_any(pool, ready, expected):
    data = {"weapons": {"weapons": [{"ready_to_fire": r} for r in ready]}}
    assert run(pool, data).weapons_ready == expected


@pytest.mark.parametrize("entries,decoys,noise", [
    ([], UNKNOWN, UNKNOWN),
    ([("DECOY", 3)], Known(3), UNKNOWN),
    ([("NOISE", 0)], UNKNOWN, Known(0)),
    ([("DECOY", 2), ("DECOY", 5), ("NOISE", 1)], Known(7), Known(1)),
    ([("UNSPECIFIED", 9)], UNKNOWN, UNKNOWN),
])
def test_countermeasures_sum_per_type(pool, entries, decoys, noise):
    data = {"weapons": {"countermeasures": [{"type": CM + t, "amount": a} for t, a in entries]}}
    s = run(pool, data)
    assert (s.decoys, s.noise) == (decoys, noise)


# ---- unsupported ----

def test_every_read_pair_marks_its_fields_unsupported_and_only_those(pool):
    full = {
        **vehicle(flight_state={"is_landed": True, "gear": dep("DEPLOYED")},
                  instruments={"radar_altitude": 5.0}, power={"engines": True},
                  annunciators={"hit": ann("NOMINAL")}, doors={"open_state": OPEN + "OPENED"}),
        "weapons": {"weapons": [{"ready_to_fire": True}]},
    }
    for pair in {p for pairs in READS.values() for p in pairs}:
        s = run(pool, full, {pair})
        for f in FIELDS:
            expected = pair in READS[f]
            assert (getattr(s, f) is UNSUPPORTED) == expected, (pair, f)


def test_unsupported_wins_over_whatever_the_frame_says(pool):
    s = run(pool, vehicle(power={"shield_emitters": True}),
            {(PKG + ".VehiclePowerState", "shield_emitters")})
    assert s.shield_emitters is UNSUPPORTED and s.engines == Known(False)


def test_unsupported_parent_covers_every_descendant(pool):
    s = run(pool, None, {(PKG + ".VehicleState", "power")})
    assert (s.engines, s.shield_emitters, s.weapons_powered) == (UNSUPPORTED,) * 3
    assert s.gear is UNKNOWN


def test_unsupported_vehicle_covers_all_vehicle_fields_but_not_weapons(pool):
    s = run(pool, None, {(PKG + ".TelemetryStreamResponse", "vehicle")})
    assert all(getattr(s, f) is UNSUPPORTED for f in FIELDS
               if f not in ("weapons_ready", "decoys", "noise"))
    assert s.weapons_ready is UNKNOWN


def test_unsupported_weapons_leaf_fields(pool):
    s = run(pool, None, {(PKG + ".Countermeasures", "amount")})
    assert (s.decoys, s.noise) == (UNSUPPORTED,) * 2 and s.weapons_ready is UNKNOWN


def test_unsupported_pairs_unrelated_to_the_state_are_ignored(pool):
    assert run(pool, None, {(PKG + ".Nope", "x")}) == ShipState()


# ---- by name, never by number ----

def test_renumbered_fields_and_enum_values_still_translate():
    files = make_files()
    types = files["sc/game/telemetry/v1/types.proto"]
    for m in types.message_type:
        for f in m.field:
            f.number += 40
        for e in m.enum_type:
            for v in e.value:
                v.number = 0 if v.name.endswith("UNSPECIFIED") else 100 - v.number
    for e in types.enum_type:
        for v in e.value:
            v.number = 0 if v.name.endswith("UNSPECIFIED") else 100 - v.number
    pool = load_pool(files)
    data = {**vehicle(flight_state={"gear": DEP + "DEPLOYING"},
                      annunciators={"hit": ann("MINOR_ON")}),
            "weapons": {"countermeasures": [{"type": CM + "NOISE", "amount": 2}]}}
    s = translate(frame(pool, data), set())
    assert (s.gear, s.hit, s.noise) == (Known("DEPLOYING"), Known("MINOR_ON"), Known(2))
