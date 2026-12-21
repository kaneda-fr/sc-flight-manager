"""cockpit_status presenter and its publication from Core.refresh."""
import json

from phase_a_schema import PKG, frame, make_pool
from scfm.core import Core
from scfm.state import CockpitState, ShipState, StateStore, translate, translate_cockpit
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known
from scfm.ui.cockpit import cockpit_status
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
    assert v["tracked_contract"] == {"title": "Haul", "objective": "Go",
                                     "completed": 1, "total": 3}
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
