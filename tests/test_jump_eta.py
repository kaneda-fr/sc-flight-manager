"""Time a quantum jump will take, before it starts (scfm/jump_eta.py)."""
import asyncio

import pytest

from scfm.jump_eta import JumpEta, load_jumps, save_jumps

SHIP, V, RAMP, UNITS = "CRUS_Intrepid", .263, 15.4, 5000.8       # as measured on a real jump
NAV = "<2026-12-27T14:52:00.688Z> [Notice] <{}> [ItemNavigation][CL][1] | NOT AUTH | X[1]|CSCItemNavigation::{} [Team_CGP4][QuantumTravel]"


def select(eta, gm, legs=1):
    eta.line(NAV.format("Player Selected Quantum Target - Local", "OnPlayerSelectedQuantumTarget|Player has selected point 9 as their destination, routing locally"))
    eta.line(NAV.format("Calculate Route!", f"CalculateRoute|Adding surface location 9 to end of route. New final index {legs}"))
    eta.line(NAV.format("Calculate Route", f"CalculateRoute|Successfully calculated route to 9 fuel estimate {gm * UNITS:.6f}"))


def seconds(gm):
    return gm / V + RAMP


def q(state="IDLE", gm=None, eta=None):
    return {"status": "live", "state": state, "remaining_distance_m": gm and gm * 1e9, "eta_seconds": eta}


def jump(eta, gm, ship=SHIP):
    select(eta, gm)
    eta.observe(q(), ship)
    learned = eta.observe(q("TRAVELING", gm, seconds(gm)), ship)
    for part in (.8, .6, .5, .4, .2):
        learned |= eta.observe(q("TRAVELING", gm * part, gm * part / V + RAMP / 2), ship)
    return eta.observe(q("COOLDOWN"), ship) or learned


def test_nothing_before_the_first_jump_then_the_time_of_any_long_one():
    eta = JumpEta()
    select(eta, 17.85)
    eta.observe(q(), SHIP)
    assert eta.seconds() is None
    assert jump(eta, 17.85)
    assert eta.seconds() is None                         # arrived: no route any more
    select(eta, 17.85)
    assert eta.seconds() == pytest.approx(seconds(17.85), abs=1)
    select(eta, 40)
    assert eta.seconds() == pytest.approx(seconds(40), abs=1)
    select(eta, 1)                                       # too short to reach its cruise speed: not known
    assert eta.seconds() is None


def test_a_short_jump_is_known_once_flown_and_between_two_known_ones():
    eta = JumpEta()
    jump(eta, 17.85), jump(eta, 1)
    select(eta, 1.05)
    assert eta.seconds() == pytest.approx(seconds(1), abs=1)
    select(eta, 3)
    assert seconds(1) < eta.seconds() < seconds(17.85)


def test_a_new_target_another_ship_or_a_route_of_several_jumps_is_not_known():
    eta = JumpEta()
    jump(eta, 17.85)
    select(eta, 20)
    eta.observe(q(), "DRAK_Cutlass_Black")
    assert eta.seconds() is None
    eta.observe(q(), SHIP)
    assert eta.seconds()
    select(eta, 20, legs=3)
    assert eta.seconds() is None
    select(eta, 20)
    eta.line(NAV.format("Player Selected Quantum Target - Local", "OnPlayerSelectedQuantumTarget|Player has selected point 8 as their destination, routing locally"))
    assert eta.seconds() is None


def test_a_jump_already_under_way_teaches_nothing():
    eta = JumpEta()
    select(eta, 17.85)
    eta.observe(q("TRAVELING", 9, 42), SHIP)
    eta.observe(q("COOLDOWN"), SHIP)
    assert eta.to_json() == {"ships": {}}


def test_it_is_saved_and_bad_files_are_ignored(tmp_path):
    eta, path = JumpEta(), tmp_path / "sub" / "jumps.json"
    jump(eta, 17.85)
    asyncio.run(save_jumps(eta, path))
    again = JumpEta()
    asyncio.run(load_jumps(again, path))
    again.observe(q(), SHIP)
    select(again, 17.85)
    assert again.seconds() == pytest.approx(seconds(17.85), abs=1)
    for bad in ("[]", '{"ships": {"A": 3, "B": {"units": -1, "speed": "x", "jumps": [[1]]}}}', "{"):
        path.write_text(bad)
        fresh = JumpEta()
        asyncio.run(load_jumps(fresh, path))
        assert fresh.to_json() == {"ships": {}}


def test_the_core_publishes_the_time_at_lock_only():
    from phase_a_schema import frame, make_pool
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    pool, hub = make_pool(), StatusHub()
    core = Core(hub, cargo_table={})
    core.on_link("live")

    def fly(state, calibration=0, gm=None, eta=None):
        travel = {"state": "QUANTUM_TRAVEL_STATE_" + state, "calibration_ratio": calibration}
        if gm:
            travel.update(remaining_distance_m=gm * 1e9, eta_seconds=eta)
        core.on_frame(frame(pool, {"vehicle": {"state": {"class_name": SHIP, "quantum_travel": travel}}}))
        q = hub.snapshot()["quantum"]
        return q["jump_seconds"], q["jump_time"]

    class Log:
        line = staticmethod(core.replay_gamelog)
    select(Log, 17.85)
    assert fly("IDLE", 1) == (None, None)                           # this ship never jumped
    fly("TRAVELING", 1, 17.85, 83.3)
    fly("COOLDOWN")
    select(Log, 17.85)
    assert fly("IDLE", .5) == (None, None)
    assert fly("IDLE", 1) == (84, "01:24")          # rounded up, as the live time is
    assert fly("TRAVELING", 1, 17.85, 83.3) == (None, None)         # the live countdown takes over


def test_a_route_around_an_obstacle_is_told_until_the_target_goes():
    eta = JumpEta()
    around = "<Found Obstruction while Routing - Routing Around> CSCItemNavigation::ProcessNextNodeForRoute|"
    selected = "<Player Selected Quantum Target - Local> Player has selected point 9 as"
    for over in ("<CMapDisplayStarMap::CancelQuantumRoute> x", "<Quantum Drive Arrived - x> y", selected):
        eta.line(selected)
        eta.line(around)
        eta.line("CalculateRoute|Successfully calculated route to 9 fuel estimate 100.0")
        assert eta.detour
        eta.line(over)
        assert not eta.detour
    eta.line("CalculateRoute|Successfully calculated route to 9 fuel estimate 100.0")
    eta.line(around)                                    # no route being asked for
    assert not eta.detour
    eta.line(selected, live=False)
    eta.line(around, live=False)
    assert not eta.detour
