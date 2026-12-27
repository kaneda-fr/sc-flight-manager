"""WP1: 5.0 cockpit state - presence, Unknown vs Unsupported, gating, contract cache."""
import pytest

from phase_a_schema import PKG, frame, make_files, make_pool
from scfm.schema.pool import load_pool
from scfm.schema.requirements import ACTOR, COCKPIT, PHASE_A
from scfm.schema.verify import FieldReq, unsupported, verify
from scfm.state import COCKPIT_READS, READS, StateStore, translate, translate_cockpit
from scfm.state.cockpit import Availability, ContractDetails, ContractFrame, Gauge
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known

POOL = make_pool()


def veh(**state):
    return frame(POOL, {"vehicle": {"state": state}})


def flight(**kw):
    return veh(flight=kw)


def actor(**state):
    return frame(POOL, {"actor": {"state": state}})


def cockpit(msg, bad=frozenset()):
    return translate_cockpit(msg, set(bad))


# ---- requirements and gating ----

def test_every_pair_the_cockpit_reads_is_a_requirement_somewhere():
    required = {(r.message, r.field) for r in PHASE_A + COCKPIT + ACTOR if isinstance(r, FieldReq)}
    read = {pair for pairs in COCKPIT_READS.values() for pair in pairs}
    assert read - required == set()


def test_cockpit_requirements_are_green_on_the_5_0_shaped_schema():
    checks = verify(POOL, PHASE_A + COCKPIT)
    assert [(c.req, c.reason) for c in checks if not c.ok] == []


def test_cockpit_requirements_are_not_in_phase_a():
    a = {(r.message, r.field) for r in PHASE_A if isinstance(r, FieldReq)}
    assert (f"{PKG}.VehicleShields", "level") not in a
    assert (f"{PKG}.ActorState", "player_name") not in a


def test_schema_lacking_cockpit_groups_keeps_phase_a_green_and_marks_only_cockpit_unsupported():
    pool = load_pool(make_files(cockpit=False))
    assert unsupported(verify(pool, PHASE_A)) == set()
    bad = unsupported(verify(pool, PHASE_A + COCKPIT))
    assert bad and not bad & {(m, f) for pairs in READS.values() for m, f in pairs}
    msg = frame(pool, {"vehicle": {"state": {"flight": {"state": {"is_landed": True}}}}})
    ship = translate(msg, bad)
    assert ship.is_landed == Known(True) and ship.quantum_state is not UNSUPPORTED
    c = translate_cockpit(msg, bad)
    for name in ("shield_level", "master_mode", "vehicle_name", "player_name", "crime_stat",
                 "tracked_contract", "ifcs_coupled", "altitude", "heading", "g_meter",
                 "boost_engaged", "health", "lights_enabled", "operator_mode"):
        assert getattr(c, name) is UNSUPPORTED, name


def test_altitude_losing_presence_degrades_only_altitude():
    # cockpit=False keeps altitude implicit-presence: that single requirement fails
    pool = load_pool(make_files(cockpit=False))
    bad = {k for k in unsupported(verify(pool, COCKPIT)) if k[1] == "altitude"}
    assert bad == {(f"{PKG}.VehicleFlightInstruments", "altitude")}


# ---- vehicle ----

def test_identity_status_and_lights():
    c = cockpit(veh(name="RSI Aurora Mk I MR", class_name="RSI_Aurora_MR",
                    manufacturer="Roberts Space Industries", type="VEHICLE_TYPE_SPACESHIP",
                    lights_enabled=True, health=0.75))
    assert c.vehicle_name == Known("RSI Aurora Mk I MR")
    assert c.vehicle_class_name == Known("RSI_Aurora_MR")
    assert c.vehicle_manufacturer == Known("Roberts Space Industries")
    assert c.vehicle_type == Known("SPACESHIP")
    assert c.lights_enabled == Known(True)
    assert c.health == Known(0.75)


def test_empty_identity_strings_and_absent_health_are_unknown():
    c = cockpit(veh(lights_enabled=False))
    assert c.vehicle_name is UNKNOWN and c.vehicle_manufacturer is UNKNOWN
    assert c.vehicle_type is UNKNOWN
    assert c.health is UNKNOWN
    assert c.lights_enabled == Known(False)


def test_no_vehicle_makes_everything_unknown():
    c = cockpit(frame(POOL, {}))
    assert c.vehicle_name is UNKNOWN and c.lights_enabled is UNKNOWN
    assert c.speed is UNKNOWN and c.shield_level is UNKNOWN and c.ifcs_coupled is UNKNOWN
    assert c.player_name is UNKNOWN and c.tracked_contract is UNKNOWN


def test_health_zero_is_known_and_out_of_range_is_unknown():
    assert cockpit(veh(health=0)).health == Known(0)
    assert cockpit(veh(health=1.5)).health is UNKNOWN
    assert cockpit(veh(health="NaN")).health is UNKNOWN


def test_shields_level_and_faces():
    c = cockpit(veh(shields={"level": 0.5, "faces": [1, 0.25, 0, 0.5]}))
    assert c.shield_level == Known(0.5)
    assert c.shield_faces == Known((1, 0.25, 0, 0.5))
    none = cockpit(veh())
    assert none.shield_level is UNKNOWN and none.shield_faces is UNKNOWN
    assert cockpit(veh(shields={"level": 1})).shield_faces is UNKNOWN
    assert cockpit(veh(shields={"level": 1, "faces": [2]})).shield_faces is UNKNOWN


def test_master_mode_and_spooled():
    c = cockpit(veh(master_mode={"mode": "VEHICLE_MASTER_MODE_SCM", "spooled": False}))
    assert c.master_mode == Known("SCM") and c.master_mode_spooled == Known(False)
    c = cockpit(veh(master_mode={"spooled": True}))
    assert c.master_mode is UNKNOWN and c.master_mode_spooled == Known(True)
    assert cockpit(veh()).master_mode_spooled is UNKNOWN


def test_vtol_is_optional_enum():
    assert cockpit(flight(state={"vtol": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED"})).vtol == Known("DEPLOYED")
    assert cockpit(flight(state={"is_landed": True})).vtol is UNKNOWN


def test_flight_settings_availability():
    c = cockpit(flight(settings={"ifcs_coupled": {"enabled": True, "active": True},
                                 "ifcs_cruise_mode": {"enabled": True},
                                 "ifcs_g_safe": {}}))
    assert c.ifcs_coupled == Known(Availability(True, True))
    assert c.ifcs_cruise_mode == Known(Availability(True, False))
    assert c.ifcs_g_safe == Known(Availability(False, False))     # present, all false
    assert c.ifcs_esp is UNKNOWN and c.ifcs_speed_limiter is UNKNOWN
    assert c.ifcs_proximity_assist is UNKNOWN
    assert cockpit(flight(state={})).ifcs_coupled is UNKNOWN


def test_instruments():
    c = cockpit(flight(instruments={
        "speed": 0, "altitude": 1200.5, "vertical_speed_indicator": -3.5, "heading": 359.5,
        "g_meter": {"current": 1.5, "max": 4},
        "boost": {"engaged": True, "reserves": 0.5, "critical": True}}))
    assert c.speed == Known(0) and c.altitude == Known(1200.5)
    assert c.vertical_speed == Known(-3.5) and c.heading == Known(359.5)
    assert c.g_meter == Known(Gauge(1.5, 4))
    assert c.boost_engaged == Known(True) and c.boost_reserves == Known(0.5)
    assert c.boost_critical == Known(True)
    assert cockpit(flight(instruments={"boost": {"reserves": 0.5}})).boost_critical == Known(False)     # proto3: false is absent


def test_instruments_absent_optional_and_invalid_are_unknown():
    c = cockpit(flight(instruments={"speed": "NaN", "heading": 400, "boost": {"reserves": 3}}))
    assert c.altitude is UNKNOWN and c.g_meter is UNKNOWN
    assert c.speed is UNKNOWN and c.heading is UNKNOWN and c.boost_reserves is UNKNOWN
    assert cockpit(flight(instruments={"altitude": 0})).altitude == Known(0)


def test_power_and_extra_annunciators():
    c = cockpit(veh(power={"powerplants": True, "life_support": True},
                    annunciators={"pwr": "ANNUNCIATOR_STATE_NOMINAL",
                                  "radr": "ANNUNCIATOR_STATE_MINOR_ON"}))
    assert c.power_powerplants == Known(True) and c.power_engines == Known(False)
    assert c.power_life_support == Known(True) and c.power_shield_emitters == Known(False)
    assert c.ann_pwr == Known("NOMINAL") and c.ann_radr == Known("MINOR_ON")
    assert c.ann_thr is UNKNOWN and c.ann_cool is UNKNOWN
    assert cockpit(veh()).power_engines is UNKNOWN


def test_all_nine_power_bools_and_ten_annunciators_are_covered():
    c = cockpit(frame(POOL, {}))
    for n in ("powerplants", "engines", "weapons", "coolers", "life_support", "gravity_generators",
              "sensors", "shield_generators", "shield_emitters"):
        assert hasattr(c, "power_" + n)
    ship = translate(frame(POOL, {}), set())
    covered = {n for n in ("pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl")
               if hasattr(c, "ann_" + n) or hasattr(ship, n)}
    assert len(covered) == 10


# ---- actor ----

def test_actor_fields():
    c = cockpit(actor(player_name="Kaneda", crime_stat=2,
                      operator_mode="ACTOR_OPERATOR_MODE_QUANTUM_NAVIGATION",
                      location={"hierarchy": [{"display_name": "Stanton"}, {"id": "crusader"},
                                              {"display_name": "Port Olisar"}],
                                "armistice_zone": True,
                                "jurisdiction": {"display_name": "UEE"}}))
    assert c.player_name == Known("Kaneda") and c.crime_stat == Known(2)
    assert c.operator_mode == Known("QUANTUM_NAVIGATION")
    assert c.location_hierarchy == Known(("Stanton", "crusader", "Port Olisar"))
    assert c.armistice_zone == Known(True) and c.jurisdiction == Known("UEE")


def test_actor_absences_are_unknown_but_zero_crime_stat_is_known():
    c = cockpit(actor(crime_stat=0))
    assert c.crime_stat == Known(0)
    assert c.player_name is UNKNOWN and c.operator_mode is UNKNOWN
    assert c.location_hierarchy is UNKNOWN and c.armistice_zone is UNKNOWN
    assert c.jurisdiction is UNKNOWN
    c = cockpit(actor(location={"hierarchy": []}))
    assert c.location_hierarchy is UNKNOWN and c.armistice_zone == Known(False)
    assert c.jurisdiction is UNKNOWN


def test_contract_frame_carries_revision_and_optional_details():
    c = cockpit(actor(tracked_contract={"revision": 3}))
    assert c.tracked_contract == Known(ContractFrame(3, None))
    c = cockpit(actor(tracked_contract={"revision": 4, "details": {
        "title": "Haul cargo", "current_objective": {"text": "Deliver 3/5 boxes"},
        "objectives_completed": 1, "objectives_total": 5}}))
    assert c.tracked_contract == Known(ContractFrame(4, ContractDetails(
        "Haul cargo", Known("Deliver 3/5 boxes"), 1, 5)))
    c = cockpit(actor(tracked_contract={"revision": 5, "details": {"title": "X"}}))
    assert c.tracked_contract.value.details.objective is UNKNOWN
    assert cockpit(actor(crime_stat=1)).tracked_contract is UNKNOWN


# ---- contract cache in the store ----

def contract_frame(revision, **details):
    tc = {"revision": revision}
    if details:
        tc["details"] = details
    return cockpit(actor(tracked_contract=tc))


def snap(store, now=0.0):
    return store.cockpit_snapshot()


def test_contract_details_are_cached_by_revision():
    store = StateStore()
    ship = translate(frame(POOL, {}), set())
    store.update(ship, 0, contract_frame(1, title="A", objectives_completed=1, objectives_total=2))
    assert store.cockpit_snapshot().tracked_contract == Known(
        ContractDetails("A", UNKNOWN, 1, 2))
    # same revision, details not resent: cached copy stays
    store.update(ship, 1, contract_frame(1))
    assert store.cockpit_snapshot().tracked_contract.value.title == "A"
    # new revision without details yet: no stale details are shown as current
    store.update(ship, 2, contract_frame(2))
    assert store.cockpit_snapshot().tracked_contract is UNKNOWN
    store.update(ship, 3, contract_frame(2, title="B"))
    assert store.cockpit_snapshot().tracked_contract.value.title == "B"
    # back to a cached revision number: still resolves from cache
    store.update(ship, 4, contract_frame(1))
    assert store.cockpit_snapshot().tracked_contract.value.title == "A"


def test_contract_cache_clears_when_contract_disappears_and_on_clear():
    store = StateStore()
    ship = translate(frame(POOL, {}), set())
    store.update(ship, 0, contract_frame(1, title="A"))
    store.update(ship, 1, cockpit(actor(crime_stat=0)))             # no tracked contract
    assert store.cockpit_snapshot().tracked_contract is UNKNOWN
    store.update(ship, 2, contract_frame(1))                       # same revision, cache is gone
    assert store.cockpit_snapshot().tracked_contract is UNKNOWN
    store.update(ship, 3, contract_frame(1, title="A"))
    store.clear()
    assert store.cockpit_snapshot() is None
    store.update(ship, 4, contract_frame(1))
    assert store.cockpit_snapshot().tracked_contract is UNKNOWN


def test_unsupported_contract_stays_unsupported_through_the_store():
    store = StateStore()
    ship = translate(frame(POOL, {}), set())
    bad = {(f"{PKG}.ActorContract", "revision")}
    store.update(ship, 0, cockpit(actor(tracked_contract={"revision": 1}), bad))
    assert store.cockpit_snapshot().tracked_contract is UNSUPPORTED


def test_snapshot_without_cockpit_frame_is_none():
    store = StateStore()
    store.update(translate(frame(POOL, {}), set()), 0)
    assert store.cockpit_snapshot() is None
