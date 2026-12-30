"""Short jumps around one planet cost more fuel than their distance says (scfm/jump_eta.py). Numbers of 2026-12-27 to 30."""
import pytest

from scfm.jump_eta import JumpEta

SHIP, BASE, CORE = "CRUS_Intrepid", "9001", "9002"
LONG = 89283.554688, 17.85386           # fuel, Gm: 5000.8 per Gm
HOP = 5.1101, .00048150881              # 482 km, where that rate says 1,022 km
NAV = "<2026-12-30T15:55:43.246Z> [Notice] <{}> [ItemNavigation][CL][1] | NOT AUTH | X[1]|CSCItemNavigation::{} [Team_CGP4][QuantumTravel]"


def book():
    eta = JumpEta()
    for number, name in ((BASE, "Test Main Site"), (CORE, "Test Depot")):
        eta.places.learn(number, name, "base")
    return eta


def select(eta, cost, point=BASE):
    eta.line(NAV.format("Player Selected Quantum Target - Local", f"OnPlayerSelectedQuantumTarget|Player has selected point {point} as their destination, routing locally"))
    eta.line(NAV.format("Calculate Route!", f"CalculateRoute|Adding surface location {point} to end of route. New final index 1"))
    eta.line(NAV.format("Calculate Route", f"CalculateRoute|Successfully calculated route to {point} fuel estimate {cost:.6f}"))


def q(state="IDLE", gm=None, eta=None):
    return {"status": "live", "state": state, "remaining_distance_m": gm and gm * 1e9, "eta_seconds": eta}


def start(eta, cost, gm):
    select(eta, cost)
    eta.observe(q(), SHIP)
    eta.observe(q("TRAVELING", gm, 28.0), SHIP)


def fly(eta, cost, gm):
    start(eta, cost, gm)
    eta.observe(q("TRAVELING", gm / 1e4, .1), SHIP)
    eta.observe(q("COOLDOWN"), SHIP)


@pytest.mark.parametrize("cost, gm", [HOP, (2.168034, .00016448)])
def test_a_short_hop_keeps_its_target_and_arrives_there(cost, gm):
    eta = book()
    fly(eta, *LONG)
    eta.take_arrival()
    start(eta, cost, gm)
    assert eta.target == (True, "Test Main Site")
    eta.observe(q("TRAVELING", 1e-9, .1), SHIP)
    eta.observe(q("COOLDOWN"), SHIP)
    assert eta.take_arrival() == BASE


def test_a_short_hop_does_not_change_what_a_long_jump_costs():
    eta = book()
    fly(eta, *LONG), fly(eta, *HOP)
    select(eta, LONG[0])
    assert eta.route_gm() == pytest.approx(LONG[1], rel=.001)
    start(eta, *LONG)
    assert eta.target == (True, "Test Main Site")


def test_a_rate_an_older_version_learned_from_a_hop_is_put_right_by_the_next_long_jump():
    eta = book()
    eta.merge_json({"ships": {SHIP: {"units": 13181.4, "speed": None, "jumps": [[.00016, 22.8]], "stops": []}}})
    start(eta, *HOP)
    assert eta.target[1] == "Test Main Site"
    eta.observe(q("COOLDOWN"), SHIP)
    start(eta, *LONG)
    assert eta.target[1] == "Test Main Site"
    eta.observe(q("COOLDOWN"), SHIP)
    again = JumpEta()
    again.merge_json(eta.to_json())
    fly(again, *HOP)
    select(again, LONG[0])
    assert again.route_gm() == pytest.approx(LONG[1], rel=.001)


@pytest.mark.parametrize("cost, gm", [(89288.421875, .00328), (151.519043, .00071), (LONG[0], 12.0), (HOP[0], 17.8)])
def test_another_target_taken_since_still_drops_the_name(cost, gm):
    eta = book()
    fly(eta, *LONG)
    start(eta, cost, gm)
    assert eta.target == (False, None)
