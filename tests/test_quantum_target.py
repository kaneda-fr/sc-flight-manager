"""The target before the jump: the telemetry names it only as the jump starts (scfm/jump_eta.py)."""
import asyncio

import pytest
from test_jump_eta import NAV, SHIP, UNITS, q, seconds

from scfm.jump_eta import JumpEta, load_jumps, save_jumps


def select(eta, point, gm=17.85, start="Levski", legs=1, live=True, surface=False):
    say = lambda tag, text: eta.line(NAV.format(tag, text), live)
    say("Player Selected Quantum Target - Local", f"OnPlayerSelectedQuantumTarget|Player has selected point {point} as their destination, routing locally")
    say("Calculate Route!", f"CalculateRoute|Adding {'surface ' if surface else ''}location {point} to end of route. New final index {legs}")
    if start:
        say("Calculate Route", f"CalculateRoute|Projected Start Location is {start} for route to destination {point}")
    say("Calculate Route", f"CalculateRoute|Successfully calculated route to {point} fuel estimate {gm * UNITS:.6f}")


def jump(eta, name, gm=17.85, ship=SHIP):
    eta.observe(q(), ship)
    eta.observe({**q("TRAVELING", gm, seconds(gm)), "destination": name}, ship)
    return eta.observe(q("COOLDOWN"), ship)


def base(eta, point, name, live=True):
    eta.line("<2026-12-27T08:55:31.503Z> [Notice] <InitializeSlotMetadata_Success> Harvestable Slot Host [location_ht_a_habitation_xl_hub_001 "
             f"({name})][{point}] has sucessfully found metadata for [138] slots. [Team_CGP2][Harvestable]", live)


def known():
    eta = JumpEta()
    select(eta, 11)
    assert eta.target == (True, None)               # chosen, its name is not known yet
    assert jump(eta, "Nyx I")
    assert eta.target == (False, None)              # arrived
    return eta


def test_a_target_flown_to_before_has_its_name_from_the_selection():
    eta = known()
    select(eta, 11, start="Nyx I", gm=3)
    assert eta.target == (True, "Nyx I")            # the same point, whatever the start
    select(eta, 12)
    assert eta.target == (True, "Nyx I")            # another session's number: same start, same cost
    select(eta, 12, gm=17.85 * 1.003)
    assert eta.target == (True, None)
    select(eta, 12, start="Hurston")
    assert eta.target == (True, None)
    select(eta, 12, start=None)
    assert eta.target == (True, None)


def test_two_places_at_the_same_cost_are_not_told_apart():
    eta = known()
    select(eta, 13)
    jump(eta, "Keeger Belt")
    select(eta, 14)
    assert eta.target == (True, None)
    select(eta, 13)
    assert eta.target == (True, "Keeger Belt")


def test_the_target_is_gone_when_the_route_is_cancelled_or_the_ship_arrived():
    eta = known()
    for line in ("[Notice] <CMapDisplayStarMap::CancelQuantumRoute> We are requesting a cancellation of the quantum route",
                 NAV.format("Quantum Drive Arrived - Arrived at Final Destination", "OnQuantumDriveArrived|Quantum Drive has arrived")):
        select(eta, 11)
        eta.line(line)
        assert eta.target == (False, None)
    select(eta, 11)
    eta.reset()
    assert eta.target == (False, None)


def test_what_an_old_line_chose_may_have_been_flown_since():
    eta = known()
    select(eta, 11, live=False)
    assert eta.target == (False, None)


def test_a_jump_elsewhere_than_the_chosen_route_teaches_no_name():
    eta = known()
    select(eta, 20, gm=30)
    jump(eta, "Hurston", gm=12)                     # targeted in the HUD since: the log says nothing of it
    select(eta, 20, gm=30)
    assert eta.target == (True, None)


def test_a_route_of_several_jumps():
    eta = known()
    select(eta, 11, legs=2)
    assert eta.target == (True, "Nyx I")
    select(eta, 15, legs=2)
    jump(eta, "Halfway")
    select(eta, 15)
    assert eta.target == (True, "Nyx I")            # by its cost: "Halfway" was not taken for it


def test_a_base_on_the_ground_has_its_own_name_not_the_planet_s():
    eta = JumpEta()
    select(eta, 21, surface=True)
    assert (eta.target, eta.surface) == ((True, None), True)
    eta.observe(q(), SHIP)
    travel = {**q("TRAVELING", 17.85, seconds(17.85)), "destination": "Nyx I"}      # all the telemetry says
    eta.observe(travel, SHIP)
    assert eta.target == (True, None)
    base(eta, 22, "Hugo's Mining Facility")
    base(eta, 21, "Devera's Square")                # written as the ship comes near the planet
    assert eta.target == (True, "Devera's Square")
    assert eta.observe(q("COOLDOWN"), SHIP)
    select(eta, 22, gm=5, surface=True)
    assert eta.target == (True, "Hugo's Mining Facility")       # never flown to, but named


def test_a_base_is_never_named_by_the_cost_of_its_route():
    eta = known()
    base(eta, 21, "Devera's Square")
    select(eta, 21, surface=True)
    jump(eta, "Nyx I")
    select(eta, 31, surface=True)                   # another base of the same planet costs the same fuel
    assert (eta.target, eta.surface) == ((True, None), True)
    select(eta, 32)
    assert eta.target == (True, "Nyx I")            # nor does the planet take the base's name


def test_a_station_near_a_planet_does_not_take_its_name():
    eta = known()
    select(eta, 12, gm=17.85 * 1.0005)              # 9,000 km further
    assert eta.target == (True, None)
    select(eta, 12, gm=17.85 * 1.00003)             # the same trip, hours later
    assert eta.target == (True, "Nyx I")


def test_routes_saved_before_bases_were_left_out_are_not_read(tmp_path):
    eta, path = known(), tmp_path / "jumps.json"
    asyncio.run(save_jumps(eta, path))
    path.write_text(path.read_text().replace('"stops"', '"routes"'))
    again = JumpEta()
    asyncio.run(load_jumps(again, path))
    again.observe(q(), SHIP)
    select(again, 99)
    assert again.target == (True, None)             # may be a base's: it says not which
    assert again.seconds()


def test_a_base_named_only_after_the_arrival():
    eta = JumpEta()
    select(eta, 21, surface=True)
    jump(eta, "Nyx I")
    select(eta, 21, surface=True)
    assert eta.target == (True, None)               # not "Nyx I"
    base(eta, 21, "Devera's Square")
    assert eta.target == (True, "Devera's Square")


def test_bases_named_before_the_app_started_are_known():
    eta = JumpEta()
    base(eta, 21, "Devera's Square", live=False)
    select(eta, 21, surface=True)
    assert eta.target == (True, "Devera's Square")


def test_another_target_taken_in_the_hud_is_not_called_the_base():
    eta = JumpEta()
    base(eta, 21, "Devera's Square")
    select(eta, 21, surface=True)
    jump(eta, "Nyx I")
    select(eta, 21, surface=True)
    eta.observe(q(), SHIP)
    eta.observe({**q("TRAVELING", 4, seconds(4)), "destination": "Keeger Belt"}, SHIP)
    assert (eta.target, eta.surface) == ((False, None), False)


def test_the_core_publishes_the_base_as_the_destination():
    from phase_a_schema import frame, make_pool
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    pool, hub = make_pool(), StatusHub()
    core = Core(hub, cargo_table={})
    core.on_link("live")

    class Log:
        line = staticmethod(lambda line, live: core.replay_gamelog(line))

    def fly(state, **more):
        travel = {"state": "QUANTUM_TRAVEL_STATE_" + state, "calibration_ratio": 1, **more}
        core.on_frame(frame(pool, {"vehicle": {"state": {"class_name": SHIP, "quantum_travel": travel}}}))
        out = hub.snapshot()["quantum"]
        return out["destination"], out["target"], out["surface"]
    there = {"destination": {"id": "Nyx1", "display_name": "Nyx I"}, "remaining_distance_m": 17.85e9, "eta_seconds": 83.3}
    select(Log, 21, surface=True)
    assert fly("IDLE") == (None, None, True)
    assert fly("TRAVELING", **there) == ("Nyx I", None, True)
    base(Log, 21, "Devera's Square")
    assert fly("TRAVELING", **there) == ("Devera's Square", "Devera's Square", True)
    assert fly("COOLDOWN") == (None, None, False)


def test_names_are_saved(tmp_path):
    path = tmp_path / "jumps.json"
    asyncio.run(save_jumps(known(), path))
    again = JumpEta()
    asyncio.run(load_jumps(again, path))
    again.observe(q(), SHIP)
    select(again, 99)
    assert again.target == (True, "Nyx I")
    path.write_text(path.read_text().replace('"Levski"', "3"))
    again = JumpEta()
    asyncio.run(load_jumps(again, path))
    again.observe(q(), SHIP)
    select(again, 99)
    assert again.target == (True, None)


@pytest.mark.parametrize("calibration, chosen, says", [
    (None, False, (False, None)), (None, True, (True, None)), (0, False, (False, None)), (.4, False, (True, None))])
def test_the_core_says_a_target_is_set_from_the_log_or_the_calibration(calibration, chosen, says):
    from phase_a_schema import frame, make_pool
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    pool, hub = make_pool(), StatusHub()
    core = Core(hub, cargo_table={})
    core.on_link("live")
    if chosen:
        class Log:
            line = staticmethod(lambda line, live: core.replay_gamelog(line))
        select(Log, 11)
    travel = {"state": "QUANTUM_TRAVEL_STATE_IDLE", **({} if calibration is None else {"calibration_ratio": calibration})}
    core.on_frame(frame(pool, {"vehicle": {"state": {"class_name": SHIP, "quantum_travel": travel}}}))
    out = hub.snapshot()["quantum"]
    assert (out["target_set"], out["target"]) == says
