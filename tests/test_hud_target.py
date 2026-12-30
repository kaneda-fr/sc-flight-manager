"""A jump whose target was not chosen in the map: Game.log only has the number of a fuel request, a few seconds
before, and no arrival (2026-12-30, a landing at a hub on Nyx I)."""
import pytest
from test_jump_eta import NAV, SHIP, q
from test_places import ONE, TWO, join, load, planet, save
from test_quantum_target import base, select

from scfm.base_place import BasePlace
from scfm.jump_eta import HINT_S, LEG_S, JumpEta
from scfm.places import PlaceBook

HUB, STORE = "Demo Main Site AA11BB", "Demo Main Site CC22DD"
MOON = ["Nyx System", "Nyx", "Nyx I"]


def ask(eta, point, now=0.0, live=True):
    eta.line(NAV.format("Player Requested Fuel to Quantum Target - Server Routing",
                        f"OnPlayerRequestFuelToQuantumTarget|Player has requested fuel calculation to destination {point}"), live, now)


def go(eta, state, km=None, now=0.0, name=None):
    eta.observe({**q(state, km and km / 1e6, km and 10.0), "destination": name}, SHIP, now)


def leap(eta, now=10.0, left=1, name=None):
    go(eta, "IDLE", now=now)
    go(eta, "TRAVELING", 2803, now, name)
    go(eta, "TRAVELING", left, now + 41, name)


def part(to, number, name, kind):
    to.line("<2026-12-30T10:14:40.459Z> [Notice] <InitializeSlotMetadata_Success> Harvestable Slot Host "
            f"[location_ht_a_logistics_xl_hub_002_{kind} ({name})][{number}] has sucessfully found metadata for [193] slots. [Team_CGP2][Harvestable]")


def test_the_number_asked_just_before_the_jump_is_its_target():
    eta = JumpEta()
    base(eta, 22, "Demo Hub")
    ask(eta, 22)
    assert eta.target == (False, None)                      # looking at a target in the map writes it too
    leap(eta)
    assert eta.target == (True, "Demo Hub") and eta.surface
    go(eta, "COOLDOWN")
    assert eta.target == (False, None) and not eta.surface
    assert eta.take_arrival() == "22" and eta.take_arrival() is None


def test_its_name_may_come_during_the_jump():
    eta = JumpEta()
    ask(eta, 22)
    leap(eta)
    assert eta.target == (True, None) and not eta.surface
    base(eta, 22, "Demo Hub")
    assert eta.target == (True, "Demo Hub") and eta.surface


@pytest.mark.parametrize("why", ["old", "past", "elsewhere", "chosen"])
def test_the_number_is_not_the_target_when(why):
    eta = JumpEta()
    base(eta, 22, "Demo Hub"), base(eta, 23, "Demo Fort")
    if why == "chosen":
        select(eta, 23, gm=2803e-6, surface=True)
    ask(eta, 22, live=why != "past")
    leap(eta, now=HINT_S + 1 if why == "old" else 10, name="Demo Station" if why == "elsewhere" else None)
    assert eta.target[1] == ("Demo Fort" if why == "chosen" else None)
    go(eta, "COOLDOWN")
    assert eta.take_arrival() == ("23" if why == "chosen" else None)


def test_the_planet_named_by_the_telemetry_agrees():
    eta = JumpEta()
    planet(eta, "nyx1", 5), base(eta, 22, "Demo Hub")
    ask(eta, 22)
    leap(eta, name="Nyx I")
    assert eta.target == (True, "Demo Hub")


def test_a_jump_stopped_on_the_way_did_not_arrive():
    eta = JumpEta()
    base(eta, 22, "Demo Hub"), ask(eta, 22)
    leap(eta, left=900)
    go(eta, "COOLDOWN")
    assert eta.take_arrival() is None


def test_landing_then_names_the_base_but_never_a_station():
    for kind, name in (("base", "Demo Hub"), ("stop", None)):
        eta, place = JumpEta(), BasePlace()
        eta.places.learn("22", "Demo Hub", kind)
        ask(eta, 22), leap(eta), go(eta, "COOLDOWN")
        place.observe(eta.take_arrival(), False, False, MOON, 100)
        place.observe(None, True, False, MOON, 200)
        assert place.point == "22" and place.name(eta.base_name) == name


def test_the_parts_of_a_hub_go_with_its_core():
    book = PlaceBook()
    part(book, 990793233208, HUB, "core")
    part(book, 990793233174, STORE, "sublocation_002_storage")
    part(book, 990793239999, "Demo Town EE33FF", "sublocation_001_habitation")      # too far in number: another hub's
    assert book.hubs() == {STORE: HUB}
    book.leave()
    assert book.hubs() == {}


def test_the_game_s_own_number_of_a_place_is_kept_with_it(tmp_path):
    def at(number):
        eta.line(f"<2026-12-30T10:17:13.000Z> [Notice] <Update Inventory Location> Player [-] is changing location. "
                 f"Landing [1] -> [{number}]. Location [1] -> [{number}]. Pending [0] [Team_CoreGameplayFeatures][Inventory]")
    eta = JumpEta()
    join(eta, ONE)
    base(eta, 22, "Demo Hub")
    at(4246276195)
    for _ in range(2):
        eta.places.landed("22")
    at(4246276199), eta.places.landed("22"), eta.places.landed(None), eta.places.landed("77")
    save(eta.places, tmp_path)
    again = load(tmp_path)
    assert again.servers[ONE]["22"]["locations"] == [4246276195, 4246276199] and set(again.servers[ONE]) == {"22"}
    eta.places.leave(), join(eta, TWO)
    base(eta, 22, "Demo Hub"), eta.places.landed("22")
    assert "locations" not in eta.places.servers[TWO]["22"]             # the number was the other game's


def test_the_core_names_the_target_and_the_base():
    from scfm.mock.schema import frame, make_pool
    from tests.test_core_wp48 import make
    pool = make_pool()
    hub, core, now = make()

    def tick(state="IDLE", landed=False, km=None):
        now[0] += 1
        travel = {"state": "QUANTUM_TRAVEL_STATE_" + state, "calibration_ratio": 0}
        if km:
            travel.update(remaining_distance_m=km * 1e3, eta_seconds=5)
        core.on_frame(frame(pool, {"vehicle": {"state": {
            "class_name": SHIP, "flight": {"state": {"is_landed": landed}}, "quantum_travel": travel}}}))
        return hub.snapshot()

    tick()
    core.replay_gamelog(NAV.format("Player Requested Fuel to Quantum Target", "x|Player has requested fuel calculation to destination 990793233208"))
    assert tick("TRAVELING", km=2803)["quantum"]["destination"] is None
    for number, name, kind in ((990793233208, HUB, "core"), (990793233174, STORE, "sublocation_002_storage")):
        core.replay_gamelog("<2026-12-30T10:14:40.459Z> [Notice] <InitializeSlotMetadata_Success> Harvestable Slot Host "
                            f"[location_ht_a_logistics_xl_hub_002_{kind} ({name})][{number}] has sucessfully found metadata for [193] slots.")
    assert tick("TRAVELING", km=1)["quantum"]["destination"] == HUB
    assert tick("COOLDOWN")["base"] is None
    snap = tick(landed=True)
    assert snap["base"] == HUB and snap["hubs"] == {STORE: HUB}


def test_a_route_flown_in_two_jumps_arrives_at_the_second():
    """2026-12-29: to the planet, then, 33 s later, over the ground to the base chosen in the map."""
    eta = JumpEta()
    base(eta, 22, "Demo Hub"), select(eta, 22, gm=2803e-6, surface=True)
    leap(eta), go(eta, "COOLDOWN", now=51)
    eta.take_arrival()
    leap(eta, now=84)
    assert eta.target == (True, "Demo Hub") and eta.surface
    go(eta, "COOLDOWN", now=126)
    assert eta.take_arrival() == "22"
    leap(eta, now=126 + LEG_S + 1)                          # much later: another jump, not known where to
    assert eta.target == (False, None)
    go(eta, "COOLDOWN", now=400)
    assert eta.take_arrival() is None
