"""Every rule row of the phase-A plan, table-driven."""
import pytest

from phase_a_schema import S
from scfm.policy import evaluate
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known

POSITIONS = ["A1", "A2", "B1", "B2", "B3", "G1", "G2", "G3"]
OFF = ("off", "solid")
GS = ("green", "solid")


def shape(leds, pos):
    return leds[pos].color, leds[pos].pattern


def check(page, pos, rows):
    for state, expected in rows:
        got = shape(evaluate(state, page), pos)
        assert got == expected, f"{page} {pos} {state}: {got} != {expected}"


def test_always_eight_positions_on_every_page_and_state():
    for page in ("combat", "hauling", "salvage", "mining"):
        for state in (S(), S(gear="DEPLOYED"), S(engines=False, door_open=True)):
            assert sorted(evaluate(state, page)) == sorted(POSITIONS)


def test_unknown_page_is_an_error():
    with pytest.raises(ValueError):
        evaluate(S(), "racing")


def test_every_led_has_a_reason():
    for page in ("combat", "hauling", "salvage", "mining"):
        for led in evaluate(S(gear="DEPLOYED"), page).values():
            assert led.reason


# ---- no-link signature ----

@pytest.mark.parametrize("page", ["combat", "hauling", "salvage", "mining"])
def test_no_state_is_all_amber_slow(page):
    leds = evaluate(None, page)
    assert sorted(leds) == sorted(POSITIONS)
    assert {(l.color, l.pattern) for l in leds.values()} == {("amber", "slow")}
    assert all("no game link" in l.reason for l in leds.values())


# ---- G1: gear, every page ----

GEAR = [
    (S(gear="DEPLOYED"), GS),
    (S(gear="DEPLOYING"), ("alt", "fast")),
    (S(gear="RETRACTING"), ("alt", "fast")),
    (S(gear="RETRACTED"), OFF),
    (S(), OFF),
    (S(gear=UNSUPPORTED), OFF),
    # alarm: retracted and prox >= MINOR_ON
    (S(gear="RETRACTED", prox="NOMINAL"), OFF),
    (S(gear="RETRACTED", prox="OFF"), OFF),
    (S(gear="RETRACTED", prox="MINOR_ON"), ("red", "ultra")),
    (S(gear="RETRACTED", prox="MINOR_FLASHING"), ("red", "ultra")),
    (S(gear="RETRACTED", prox="MAJOR_ON"), ("red", "ultra")),
    (S(gear="RETRACTED", prox="MAJOR_FLASHING"), ("red", "ultra")),
    # ... or radar altitude known in (0, 50)
    (S(gear="RETRACTED", radar_altitude=49.9), ("red", "ultra")),
    (S(gear="RETRACTED", radar_altitude=0.5), ("red", "ultra")),
    (S(gear="RETRACTED", radar_altitude=50.0), OFF),
    (S(gear="RETRACTED", radar_altitude=3000.0), OFF),
    (S(gear="RETRACTED", radar_altitude=UNKNOWN), OFF),        # 0.0 and FLT_MAX normalise here
    (S(gear="RETRACTED", radar_altitude=UNSUPPORTED), OFF),
    (S(gear="RETRACTED", radar_altitude=UNKNOWN, prox=UNKNOWN), OFF),
    (S(gear="RETRACTED", radar_altitude=UNKNOWN, prox="MINOR_ON"), ("red", "ultra")),
    (S(gear="RETRACTED", radar_altitude=20.0, prox=UNSUPPORTED), ("red", "ultra")),
    # the alarm needs gear known RETRACTED
    (S(prox="MAJOR_ON", radar_altitude=5.0), OFF),
    (S(gear="DEPLOYED", prox="MAJOR_ON", radar_altitude=5.0), GS),
    (S(gear="DEPLOYING", prox="MAJOR_ON"), ("alt", "fast")),
]


@pytest.mark.parametrize("page", ["combat", "hauling", "salvage", "mining"])
def test_g1_gear_on_every_page(page):
    check(page, "G1", GEAR)


def test_g1_alarm_reason_names_the_values():
    r = evaluate(S(gear="RETRACTED", prox="MINOR_ON", radar_altitude=30.0), "combat")["G1"].reason
    assert "gear" in r and "RETRACTED" in r and "prox" in r and "MINOR_ON" in r and "30" in r


# ---- combat ----

COMBAT = {
    "G2": [(S(shield_emitters=True), GS), (S(shield_emitters=False), OFF),
           (S(), OFF), (S(shield_emitters=UNSUPPORTED), OFF)],
    "G3": [
        (S(weapons_powered=False), OFF),
        (S(weapons_powered=False, weapons_ready=True), OFF),
        (S(weapons_powered=True, weapons_ready=True), ("red", "solid")),
        (S(weapons_powered=True, weapons_ready=False), ("amber", "slow")),
        (S(weapons_powered=True), ("amber", "slow")),                          # ready unknown
        (S(weapons_powered=True, weapons_ready=UNSUPPORTED), ("amber", "slow")),
        (S(), OFF),                                                           # power unknown
        (S(weapons_powered=UNSUPPORTED, weapons_ready=True), OFF),
    ],
    "A1": [
        (S(shield_emitters=True, shld="NOMINAL"), GS),
        (S(shield_emitters=True, shld="MINOR_ON"), ("amber", "solid")),
        (S(shield_emitters=True, shld="MINOR_FLASHING"), ("amber", "slow")),
        (S(shield_emitters=True, shld="MAJOR_ON"), ("red", "solid")),
        (S(shield_emitters=True, shld="MAJOR_FLASHING"), ("red", "fast")),
        (S(shield_emitters=True, shld="OFF"), OFF),
        (S(shield_emitters=False, shld="MAJOR_FLASHING"), OFF),                # stealth
        (S(shield_emitters=False, shld="NOMINAL"), OFF),
        (S(shield_emitters=True), OFF),                                       # shld unknown
        (S(shield_emitters=True, shld=UNSUPPORTED), OFF),
        (S(shld="NOMINAL"), GS),                                              # emitters unknown: show shld
        (S(shield_emitters=UNSUPPORTED, shld="MINOR_ON"), ("amber", "solid")),
    ],
    "A2": [(S(wpn="NOMINAL"), GS), (S(wpn="OFF"), OFF), (S(wpn="MINOR_FLASHING"), ("amber", "slow")),
           (S(wpn="MAJOR_ON"), ("red", "solid")), (S(wpn="MAJOR_FLASHING"), ("red", "fast")),
           (S(), OFF), (S(wpn=UNSUPPORTED), OFF)],
    "B1": [(S(decoys=0), ("red", "slow")), (S(decoys=1), ("amber", "solid")),
           (S(decoys=2), ("amber", "solid")), (S(decoys=3), GS), (S(decoys=UNKNOWN), OFF),
           (S(decoys=UNSUPPORTED), OFF)],
    "B2": [(S(noise=0), ("red", "slow")), (S(noise=2), ("amber", "solid")),
           (S(noise=9), GS), (S(), OFF), (S(noise=UNSUPPORTED), OFF)],
    "B3": [
        (S(misl="NOMINAL", hit="NOMINAL"), OFF),
        (S(misl="OFF", hit="OFF"), OFF),
        (S(misl="MINOR_ON", hit="NOMINAL"), ("amber", "solid")),
        (S(misl="NOMINAL", hit="MINOR_FLASHING"), ("amber", "slow")),
        (S(misl="MINOR_ON", hit="MAJOR_FLASHING"), ("red", "fast")),      # worse of the two
        (S(misl="MAJOR_ON", hit="MINOR_FLASHING"), ("red", "solid")),
        (S(misl="MAJOR_FLASHING", hit="MAJOR_ON"), ("red", "fast")),
        (S(misl="MINOR_ON"), ("amber", "solid")),                         # hit unknown
        (S(hit="MAJOR_ON", misl=UNSUPPORTED), ("red", "solid")),
        (S(), OFF), (S(hit=UNSUPPORTED, misl=UNSUPPORTED), OFF),
    ],
}


@pytest.mark.parametrize("pos", COMBAT)
def test_combat_rows(pos):
    check("combat", pos, COMBAT[pos])


def test_combat_reasons_name_rule_and_values():
    leds = evaluate(S(shield_emitters=True, shld="MINOR_ON", weapons_powered=True,
                      weapons_ready=True, decoys=2, misl="MAJOR_ON", hit="MINOR_ON"), "combat")
    assert "shld" in leds["A1"].reason and "MINOR_ON" in leds["A1"].reason
    assert "weapons" in leds["G3"].reason and "ready" in leds["G3"].reason
    assert "decoys" in leds["B1"].reason and "2" in leds["B1"].reason
    assert "misl" in leds["B3"].reason and "MAJOR_ON" in leds["B3"].reason
    assert "shield_emitters" in evaluate(S(shield_emitters=False), "combat")["G2"].reason
    assert "stealth" in evaluate(S(shield_emitters=False, shld="NOMINAL"), "combat")["A1"].reason


# ---- hauling ----

HAULING = {
    "G2": [(S(transformation="DEPLOYED"), GS), (S(transformation="DEPLOYING"), ("alt", "fast")),
           (S(transformation="RETRACTING"), ("alt", "fast")), (S(transformation="RETRACTED"), OFF),
           (S(), OFF), (S(transformation=UNSUPPORTED), OFF)],
    "G3": [(S(quantum_fuel=0.8), GS), (S(quantum_fuel=0.2), ("amber", "slow")),
           (S(quantum_fuel=0.05), ("red", "fast")), (S(quantum_fuel=300.0), OFF),
           (S(quantum_fuel=UNKNOWN), OFF), (S(quantum_fuel=UNSUPPORTED), OFF)],
    "A1": [(S(hydrogen_fuel=0.8), GS), (S(hydrogen_fuel=0.25), ("amber", "slow")),
           (S(hydrogen_fuel=0.09), ("red", "fast")), (S(hydrogen_fuel=1.5), OFF),
           (S(), OFF), (S(hydrogen_fuel=UNSUPPORTED), OFF)],
    "A2": [(S(qdrv="NOMINAL"), GS), (S(qdrv="OFF"), OFF), (S(qdrv="MINOR_ON"), ("amber", "solid")),
           (S(qdrv="MAJOR_FLASHING"), ("red", "fast")), (S(), OFF), (S(qdrv=UNSUPPORTED), OFF)],
    "B1": [
        (S(engines=True), GS),
        (S(engines=True, is_landed=False), GS),
        (S(engines=False, is_landed=True), ("amber", "solid")),
        (S(engines=False, is_landed=False), ("red", "ultra")),
        (S(engines=False), ("red", "ultra")),                      # landed unknown -> airborne
        (S(engines=False, is_landed=UNKNOWN), ("red", "ultra")),
        (S(engines=False, is_landed=UNSUPPORTED), ("red", "ultra")),
        (S(), OFF), (S(engines=UNSUPPORTED, is_landed=False), OFF),
    ],
    "B2": [
        (S(door_open=False, door_locked=True), GS),
        (S(door_open=False, door_locked=False), ("green", "slow")),
        (S(door_open=True, is_landed=True), ("amber", "fast")),
        (S(door_open=True, is_landed=False), ("red", "ultra")),
        (S(door_open=True), ("red", "ultra")),                     # landed unknown -> airborne
        (S(door_open=True, door_locked=True, is_landed=UNSUPPORTED), ("red", "ultra")),
        (S(door_open=True, door_locked=UNKNOWN, is_landed=True), ("amber", "fast")),
        (S(), OFF), (S(door_open=UNSUPPORTED, door_locked=True), OFF),
        (S(door_open=False), OFF),                                 # closed, lock unknown: no claim
        (S(door_open=False, door_locked=UNSUPPORTED), OFF),
        (S(door_locked=True), OFF),                                # open state unknown
    ],
    "B3": [(S(prox="NOMINAL"), OFF), (S(prox="OFF"), OFF), (S(prox="MINOR_ON"), ("amber", "solid")),
           (S(prox="MINOR_FLASHING"), ("amber", "slow")), (S(prox="MAJOR_ON"), ("red", "solid")),
           (S(prox="MAJOR_FLASHING"), ("red", "fast")), (S(), OFF), (S(prox=UNSUPPORTED), OFF)],
}


@pytest.mark.parametrize("pos", HAULING)
def test_hauling_rows(pos):
    check("hauling", pos, HAULING[pos])


def test_hauling_ignores_combat_only_fields():
    leds = evaluate(S(shield_emitters=True, decoys=0, misl="MAJOR_ON", hit="MAJOR_ON",
                      weapons_powered=True), "hauling")
    assert shape(leds, "B3") == OFF and shape(leds, "G2") == OFF and shape(leds, "B1") == OFF


def test_hauling_reasons_name_rule_and_values():
    leds = evaluate(S(engines=False, is_landed=False, door_open=True, quantum_fuel=0.05), "hauling")
    assert "engines" in leds["B1"].reason and "airborne" in leds["B1"].reason
    assert "door" in leds["B2"].reason and "open" in leds["B2"].reason
    assert "quantum_fuel" in leds["G3"].reason and "0.05" in leds["G3"].reason
    unknown_landed = evaluate(S(engines=False), "hauling")["B1"].reason
    assert "is_landed" in unknown_landed and "unknown" in unknown_landed


# ---- salvage / mining: not built in phase A ----

@pytest.mark.parametrize("page", ["salvage", "mining"])
def test_unbuilt_pages_show_gear_only(page):
    state = S(gear="DEPLOYED", engines=True, shield_emitters=True, decoys=4, prox="MAJOR_ON",
              door_open=True, quantum_fuel=0.5, hit="MAJOR_ON")
    leds = evaluate(state, page)
    assert shape(leds, "G1") == GS
    for pos in POSITIONS:
        if pos != "G1":
            assert shape(leds, pos) == OFF and leds[pos].reason == "page not built"
