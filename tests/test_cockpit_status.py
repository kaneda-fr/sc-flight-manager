"""cockpit_status presenter and its publication from Core.refresh."""
import json

import pytest
from phase_a_schema import PKG, frame, make_pool
from scfm.core import Core
from scfm.state import CockpitState, ShipState, StateStore, translate, translate_cockpit
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known
from scfm.ui.cockpit import SlowAlarms, cockpit_status
from scfm.ui.server import StatusHub

POOL = make_pool()

FULL = {
    "vehicle": {"state": {
        "name": "RSI Aurora Mk I MR", "class_name": "RSI_Aurora_MR",
        "manufacturer": "Roberts Space Industries", "type": "VEHICLE_TYPE_SPACESHIP",
        "lights_enabled": True, "health": 0.9,
        "shields": {"level": 0.5, "faces": [1, 0.5]},
        "master_mode": {"mode": "VEHICLE_MASTER_MODE_SCM", "spooled": True},
        "flight": {"state": {"is_landed": False, "gear": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED",
                             "vtol": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED"},
                   "settings": {"ifcs_coupled": {"enabled": True, "active": True}},
                   "instruments": {"speed": 210.5, "altitude": 3000, "radar_altitude": 120,
                                   "vertical_speed_indicator": -2, "heading": 90,
                                   "hydrogen_fuel": 0.5, "quantum_fuel": 0.25,
                                   "g_meter": {"current": 1.5, "max": 3},
                                   "boost": {"engaged": True, "reserves": 0.5}}},
        "power": {"engines": True},
        "annunciators": {"pwr": "ANNUNCIATOR_STATE_NOMINAL", "shld": "ANNUNCIATOR_STATE_MINOR_ON"},
    }},
    "actor": {"state": {"player_name": "Kaneda", "crime_stat": 1,
                        "operator_mode": "ACTOR_OPERATOR_MODE_FLIGHT",
                        "location": {"hierarchy": [{"display_name": "Stanton"}],
                                     "armistice_zone": False,
                                     "jurisdiction": {"display_name": "UEE"}},
                        "tracked_contract": {"revision": 1, "details": {
                            "title": "Haul", "objectives_completed": 1, "objectives_total": 3,
                            "current_objective": {"text": "Go"}}}}},
}


def snapshot(data, bad=frozenset()):
    store = StateStore()
    msg = frame(POOL, data)
    store.update(translate(msg, set(bad)), 0.0, translate_cockpit(msg, set(bad)))
    return store.snapshot(0.0), store.cockpit_snapshot()


def test_live_status_carries_every_value_json_safe():
    ship, cockpit = snapshot(FULL)
    out = cockpit_status(ship, cockpit, "live", 12.5)
    json.dumps(out, allow_nan=False)
    assert out["status"] == "live" and out["received_at"] == 12.5
    v = out["values"]
    assert v["vehicle_name"] == "RSI Aurora Mk I MR" and v["vehicle_type"] == "SPACESHIP"
    assert v["shield_level"] == 0.5 and v["shield_faces"] == [1.0, 0.5]
    assert v["master_mode"] == "SCM" and v["master_mode_spooled"] is True
    assert v["ifcs_coupled"] == {"enabled": True, "active": True}
    assert v["g_meter"] == {"current": 1.5, "max": 3.0}
    assert v["speed"] == 210.5 and v["altitude"] == 3000
    assert v["gear"] == "RETRACTED" and v["vtol"] == "DEPLOYED"
    assert v["radar_altitude"] == 120 and v["quantum_fuel"] == 0.25
    assert v["power_engines"] is True and v["power_weapons"] is False
    assert v["annunciators"]["pwr"] == "NOMINAL" and v["annunciators"]["shld"] == "MINOR_ON"
    assert set(v["annunciators"]) == {"pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr",
                                      "prox", "hit", "misl"}
    assert v["player_name"] == "Kaneda" and v["operator_mode"] == "FLIGHT"
    assert v["location_hierarchy"] == ["Stanton"] and v["jurisdiction"] == "UEE"
    assert v["armistice_zone"] is False and v["crime_stat"] == 1
    assert v["tracked_contract"] == {
        "title": "Haul", "objective": "Go", "completed": 1, "total": 3, "contract_id": None,
        "giver": None, "ends_at_unix_ms": None,
        "stops": [{"text": "Go", "done": False, "scu": None}],
        "type": "cargo", "type_source": "title", "scu": None}
    assert out["availability"]["speed"] == "known"


def test_unknown_is_null_and_unsupported_is_marked_per_field():
    ship, cockpit = snapshot({"vehicle": {"state": {"health": 0.5}}},
                             {(PKG + ".VehicleState", "name")})
    out = cockpit_status(ship, cockpit, "live", 1.0)
    assert out["values"]["vehicle_name"] is None
    assert out["availability"]["vehicle_name"] == "unsupported"
    assert out["availability"]["health"] == "known"
    assert out["availability"]["heading"] == "unknown" and out["values"]["heading"] is None
    assert out["availability"]["annunciators"]["pwr"] == "unknown"


def test_not_live_null_fills_every_value():
    ship, cockpit = snapshot(FULL)
    for link in ("waiting", "down", "auth_required"):
        out = cockpit_status(ship, cockpit, link, 5.0)
        assert out["received_at"] is None
        assert out["status"] == {"waiting": "stale", "down": "disconnected",
                                 "auth_required": "auth_required"}[link]
        assert all(v is None for k, v in out["values"].items() if k != "annunciators")
        assert all(v is None for v in out["values"]["annunciators"].values())
        json.dumps(out, allow_nan=False)


def test_no_state_at_all():
    out = cockpit_status(None, None, "live", None)
    assert out["status"] == "unavailable"
    assert all(v is None for k, v in out["values"].items() if k != "annunciators")
    assert out["availability"]["speed"] == "unknown"


def test_unsupported_state_when_vehicle_fields_are_unsupported():
    ship, cockpit = snapshot({}, {(PKG + ".VehicleFlightInstruments", "speed")})
    out = cockpit_status(ship, cockpit, "live", 1.0)
    assert out["availability"]["speed"] == "unsupported" and out["values"]["speed"] is None


def test_core_publishes_cockpit_only_on_change():
    hub = StatusHub()
    seen = []
    original = hub.publish
    hub.publish = lambda **kw: (seen.append(kw), original(**kw))[1]
    core = Core(hub)
    core.on_link("live")
    core.on_frame(frame(POOL, FULL))
    published = [kw["cockpit"] for kw in seen if "cockpit" in kw]
    assert published[-1]["values"]["speed"] == 210.5
    core.on_frame(frame(POOL, FULL))                       # identical frame: nothing new
    count_before = len([kw for kw in seen if "cockpit" in kw])
    core.refresh()
    assert len([kw for kw in seen if "cockpit" in kw]) == count_before
    core.on_link("down")
    assert hub.snapshot()["cockpit"]["status"] == "disconnected"
    assert hub.snapshot()["cockpit"]["values"]["speed"] is None


def test_core_marks_cockpit_unsupported_from_the_preflight_report():
    hub = StatusHub()
    core = Core(hub)
    core._unsupported = {(PKG + ".ActorState", "player_name")}
    core.on_link("live")
    core.on_frame(frame(POOL, FULL))
    snap = hub.snapshot()["cockpit"]
    assert snap["availability"]["player_name"] == "unsupported"
    assert snap["values"]["speed"] == 210.5


# ---- WP5: view and mission type ----

def view_of(actor_state=None, vehicle_state=None):
    data = {}
    if actor_state is not None:
        data["actor"] = {"state": actor_state}
    if vehicle_state is not None:
        data["vehicle"] = {"state": vehicle_state}
    ship, cockpit = snapshot(data)
    return cockpit_status(ship, cockpit, "live", 1.0)["values"]["view"]


def test_view_follows_locomotion():
    assert view_of({"locomotion": "ACTOR_LOCOMOTION_STATE_SEATED"}) == "ship"
    assert view_of({"locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT"}, {"name": "Aurora"}) == "on_foot"
    assert view_of({"locomotion": "ACTOR_LOCOMOTION_STATE_EVA"}) == "on_foot"


def test_view_without_locomotion_falls_back_to_the_vehicle_name():
    assert view_of({"crime_stat": 0}, {"name": "Aurora"}) == "ship"
    assert view_of({"crime_stat": 0}) == "on_foot"


def test_view_is_null_unless_live():
    ship, cockpit = snapshot(FULL)
    assert cockpit_status(ship, cockpit, "down", 1.0)["values"]["view"] is None
    assert cockpit_status(None, None, "live", None)["values"]["view"] is None


def test_actor_values_are_published_with_json_safe_gauges():
    ship, cockpit = snapshot({"actor": {
        "vitals": {"health": {"current": 80, "max": 100}, "heart_rate": 70},
        "environment": {"breathable_atmosphere": True},
        "state": {"locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT", "uec_balance": "500"}}})
    v = cockpit_status(ship, cockpit, "live", 1.0)["values"]
    json.dumps(v, allow_nan=False)
    assert v["vital_health"] == {"current": 80.0, "max": 100.0} and v["heart_rate"] == 70.0
    assert v["locomotion"] == "ON_FOOT" and v["uec_balance"] == 500
    assert v["breathable_atmosphere"] is True and v["seat_name"] is None


def test_mission_type_comes_from_the_text_unless_overridden():
    ship, cockpit = snapshot(FULL)
    tc = cockpit_status(ship, cockpit, "live", 1.0)["values"]["tracked_contract"]
    assert (tc["type"], tc["type_source"]) == ("cargo", "title")
    tc = cockpit_status(ship, cockpit, "live", 1.0, mission_override="mining")["values"]["tracked_contract"]
    assert (tc["type"], tc["type_source"]) == ("mining", "override")
    other = {**FULL, "actor": {"state": {"tracked_contract": {"revision": 1, "details": {
        "title": "Mission X", "current_objective": {"text": "Go"}}}}}}
    ship, cockpit = snapshot(other)
    tc = cockpit_status(ship, cockpit, "live", 1.0)["values"]["tracked_contract"]
    assert (tc["type"], tc["type_source"]) == ("other", "default")
    assert cockpit_status(ship, cockpit, "live", 1.0)["values"]["locomotion"] is None


def test_contract_without_objective_has_a_null_objective_and_stays_json_safe():
    ship, cockpit = snapshot({"actor": {"state": {"tracked_contract": {
        "revision": 1, "details": {"title": "Salvage the wreck"}}}}})
    tc = cockpit_status(ship, cockpit, "live", 1.0)["values"]["tracked_contract"]
    json.dumps(tc, allow_nan=False)
    assert tc["objective"] is None and tc["type"] == "salvage" and tc["stops"] == []


def test_scu_progress_is_read_from_the_objective_text_per_stop_and_summed():
    ship, cockpit = snapshot({"actor": {"state": {"tracked_contract": {
        "revision": 1, "details": {"title": "Haul Supplies",
                                   "current_objective": {"text": "Deliver 12/46 SCU of Waste to Area18"}}}}}})
    tc = cockpit_status(ship, cockpit, "live", 1.0)["values"]["tracked_contract"]
    assert tc["stops"][-1]["scu"] == {"done": 12, "total": 46, "action": "deliver",
                                      "commodity": "Waste", "place": "Area18"}
    assert tc["scu"] == {"deliver": {"done": 12, "total": 46}, "collect": None}


def test_contract_scu_sums_every_stop_that_names_scu():
    from scfm.ui.cockpit import _typed
    tc = _typed({"title": "Haul", "objective": "Deliver 4/10 SCU to B",
                 "stops": [{"text": "Collect 30/30 SCU of Ore from X", "done": True},
                           {"text": "Deliver 20/20 SCU to A", "done": True},
                           {"text": "Talk to Bob", "done": True},
                           {"text": "Deliver 4/10 SCU to B", "done": False}]}, None)
    assert [s["scu"] and s["scu"]["done"] for s in tc["stops"]] == [30, 20, None, 4]
    assert tc["scu"] == {"deliver": {"done": 24, "total": 30}, "collect": {"done": 30, "total": 30}}


def test_a_stop_without_scu_counts_adds_no_scu():
    from scfm.ui.cockpit import _typed

    typed = _typed({"title": "Haul", "objective": "Collect Quartz from Area18.",
                    "stops": [{"text": "Collect Quartz from Area18.", "done": False}]}, None)
    assert typed["stops"][0]["scu"] is None and typed["scu"] is None


def test_the_doors_are_published():
    def status(doors, bad=frozenset()):
        ship, cockpit = snapshot({"vehicle": {"state": {"name": "x", **doors}}}, bad)
        out = cockpit_status(ship, cockpit, "live", 0.0)
        return out["values"]["door_open"], out["availability"]["door_open"]

    assert status({"doors": {"open_state": "DOOR_OPEN_STATE_OPENED"}}) == (True, "known")
    assert status({"doors": {"open_state": "DOOR_OPEN_STATE_CLOSED"}}) == (False, "known")
    assert status({}) == (None, "unknown")                       # a vehicle without doors
    assert status({}, {(PKG + ".VehicleDoorState", "open_state")})[1] == "unsupported"


def test_countermeasure_stock_is_published_for_the_maintenance_screen():
    ship = ShipState(decoys=Known(24), noise=Known(0))
    values = cockpit_status(ship, None, "live")["values"]
    assert values["decoys"] == 24 and values["noise"] == 0
    assert cockpit_status(ShipState(), None, "live")["values"]["decoys"] is None
    unsupported = cockpit_status(ShipState(decoys=UNSUPPORTED), None, "live")
    assert unsupported["availability"]["decoys"] == "unsupported"


def _critical(ann, link="live", **state):
    ship, cockpit = snapshot({"vehicle": {"state": {
        "annunciators": {k: "ANNUNCIATOR_STATE_" + v for k, v in ann.items()}, **state}}})
    return cockpit_status(ship, cockpit, link, 1.0)["critical"]


def test_a_missile_warning_is_always_critical():
    for level in ("MINOR_ON", "MINOR_FLASHING", "MAJOR_ON", "MAJOR_FLASHING"):
        assert _critical({"misl": level}) == ["misl"]
    assert _critical({"misl": "NOMINAL"}) == [] and _critical({"misl": "OFF"}) == []


def test_a_hit_is_critical_once_a_shield_is_under_half():
    hit = {"hit": "MINOR_FLASHING"}
    assert _critical(hit, shields={"level": 0.9, "faces": [0.9, 0.9, 0.5, 0.9]}) == []
    assert _critical(hit, shields={"level": 0.8, "faces": [0.49, 0.9, 0.9, 0.9]}) == ["hit"]
    assert _critical(hit, shields={"level": 0.4}) == ["hit"]
    assert _critical({"hit": "NOMINAL"}, shields={"level": 0.1}) == []


def test_a_hit_with_the_shields_switched_off_is_critical():
    assert _critical({"hit": "MINOR_ON"}, power={"shield_generators": False}) == ["hit"]


def test_a_hit_with_no_shield_reading_keeps_the_games_own_level():
    assert _critical({"hit": "MINOR_ON"}) == []


def test_nothing_is_critical_without_a_live_link():
    assert _critical({"misl": "MAJOR_ON", "hit": "MAJOR_ON"}, link="waiting") == []


FLYING = {"state": {"is_landed": False}}
SCM, NAV = ({"mode": "VEHICLE_MASTER_MODE_" + mode} for mode in ("SCM", "NAVIGATION"))


def _slow(*steps):
    """The red lamps after each step (time, lamps, vehicle state), with one memory for all of them."""
    slow, out = SlowAlarms(), []
    for now, ann, state in steps:
        ship, cockpit = snapshot({"vehicle": {"state": {
            "annunciators": {k: "ANNUNCIATOR_STATE_" + v for k, v in ann.items()}, **state}}})
        out.append(cockpit_status(ship, cockpit, "live", 1.0, slow=slow, now=now)["critical"])
    return out


@pytest.mark.parametrize("lamp", ["pwr", "thr"])
def test_a_power_or_thruster_fault_in_flight_is_critical_after_three_seconds(lamp):
    fault, state = {lamp: "MINOR_ON"}, {"flight": FLYING}
    assert _slow((10, fault, state), (12.9, fault, state), (13, fault, state)) == [[], [], [lamp]]
    # over, then back: the time starts again
    assert _slow((0, fault, state), (2, {lamp: "NOMINAL"}, state), (4, fault, state), (6, fault, state))[-1] == []


def test_a_power_or_thruster_fault_is_not_critical_on_the_ground_or_when_switched_off():
    fault, landed = {"pwr": "MINOR_ON", "thr": "MINOR_ON"}, {"flight": {"state": {"is_landed": True}}}
    assert _slow((0, fault, landed), (9, fault, landed))[-1] == []
    assert _slow((0, fault, {}), (9, fault, {}))[-1] == []                      # not known to be flying
    off, state = {"pwr": "OFF", "thr": "OFF"}, {"flight": FLYING}
    assert _slow((0, off, state), (9, off, state))[-1] == []
    # the time on the ground does not count
    flying = {"flight": FLYING}
    assert _slow((0, fault, landed), (9, fault, flying), (12, fault, flying))[1:] == [[], ["pwr", "thr"]]


def test_empty_shields_are_critical_after_three_seconds_outside_nav():
    lit = {"shld": "MINOR_ON"}
    def after(shields, mode):
        state = {"shields": shields, "master_mode": mode}
        return _slow((0, lit, state), (2.9, lit, state), (3, lit, state))
    assert after({"level": 0}, SCM) == [[], [], ["shld"]]
    assert after({"faces": [0, 0, 0, 0]}, SCM)[-1] == ["shld"]
    assert after({"level": 0.2, "faces": [0, 0.3, 0.3, 0.2]}, SCM)[-1] == []       # one face down is not all of them
    assert after({"level": 0}, NAV)[-1] == []                                   # NAV takes the shields down
    # the time spent empty in NAV does not count
    empty = [{"shields": {"level": 0}, "master_mode": mode} for mode in (NAV, SCM)]
    assert _slow((0, lit, empty[0]), (9, lit, empty[1]), (11, lit, empty[1]))[-1] == []


def test_a_proximity_warning_is_critical_at_once_above_50_m_s():
    def prox(speed, level="MINOR_ON"):
        return _critical({"prox": level}, flight={"instruments": {"speed": speed}})
    assert prox(51) == ["prox"] and prox(50) == [] and prox(200, "NOMINAL") == []
    assert _critical({"prox": "MINOR_ON"}) == []                                # speed unknown


def test_the_other_systems_keep_the_games_own_level():
    lit = {k: "MINOR_ON" for k in ("cool", "wpn", "radr", "qdrv")}
    assert _slow((0, lit, {"flight": FLYING}), (9, lit, {"flight": FLYING}))[-1] == []


def test_a_fault_turns_red_without_a_new_frame_and_starts_over_when_the_link_drops():
    hub, now = StatusHub(), [0.0]
    core = Core(hub, clock=lambda: now[0])
    fault = frame(POOL, {"vehicle": {"state": {
        "flight": FLYING, "annunciators": {"thr": "ANNUNCIATOR_STATE_MINOR_ON"}}}})
    red = lambda: hub.snapshot()["cockpit"]["critical"]
    core.on_link("live")
    core.on_frame(fault)
    assert red() == []
    now[0] = 3.0
    core.refresh()
    assert red() == ["thr"]
    core.on_link("waiting")
    assert red() == []
    core.on_link("live")
    core.on_frame(fault)
    assert red() == []


def test_in_atmosphere_near_a_planet_only_and_without_flicker():
    from scfm.ui.cockpit import AirWatch
    air = AirWatch()

    def seen(density, altitude=3000.0, link="live"):
        view = CockpitState(atmospheric_density=density, altitude=altitude if altitude is UNKNOWN else Known(altitude))
        out = cockpit_status(ShipState(), view, link, air=air)
        return out["values"]["in_atmosphere"], out["availability"]["in_atmosphere"]

    assert seen(Known(7.5e-5)) == (False, "known")
    assert seen(Known(.007)) == (False, "known")
    assert seen(Known(.02)) == (True, "known")
    assert seen(Known(.007)) == (True, "known")                     # between the two limits: as before
    assert seen(Known(.004)) == (False, "known")
    assert seen(Known(1.2), UNKNOWN) == (False, "known")            # the air of a hangar in space
    assert seen(UNKNOWN) == (None, "unknown")
    assert seen(UNSUPPORTED) == (None, "unsupported")
    assert seen(Known(1.2), link="down")[0] is None


def test_the_air_density_is_read_from_the_flight_instruments():
    data = json.loads(json.dumps(FULL))
    data["vehicle"]["state"]["flight"]["instruments"]["atmospheric_density"] = 1.19
    ship, cockpit = snapshot(data)
    assert cockpit.atmospheric_density == Known(pytest.approx(1.19))
    assert cockpit_status(ship, cockpit, "live")["values"]["in_atmosphere"] is True
