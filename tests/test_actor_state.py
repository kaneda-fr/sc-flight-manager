"""WP5: on-foot state (ACTOR group), contract details and the stop log."""
import pytest

from phase_a_schema import PKG, frame, make_files, make_pool
from scfm.schema.pool import load_pool
from scfm.schema.requirements import ACTOR, COCKPIT, PHASE_A
from scfm.schema.verify import FieldReq, unsupported, verify
from scfm.state import COCKPIT_READS, StateStore, translate, translate_cockpit
from scfm.state.cockpit import ContractDetails, Gauge, Stop
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known

POOL = make_pool()
ACTOR_VALUES = ("locomotion", "crew_role", "seat_name", "uec_balance", "vital_health",
                "vital_oxygen", "vital_hunger", "vital_thirst", "vital_body_temperature",
                "heart_rate", "gravity", "pressure", "intoxication_level",
                "external_temperature", "ambient_radiation_rate", "breathable_atmosphere")


def cockpit(data, bad=frozenset()):
    return translate_cockpit(frame(POOL, data), set(bad))


# ---- requirements ----

def test_actor_group_is_green_on_the_5_0_schema_and_covers_every_actor_read():
    assert [(c.req, c.reason) for c in verify(POOL, PHASE_A + COCKPIT + ACTOR) if not c.ok] == []
    required = {(r.message, r.field) for r in PHASE_A + COCKPIT + ACTOR if isinstance(r, FieldReq)}
    read = {pair for pairs in COCKPIT_READS.values() for pair in pairs}
    assert read - required == set()
    in_actor = {(r.message, r.field) for r in ACTOR if isinstance(r, FieldReq)}
    assert (f"{PKG}.ActorState", "locomotion") in in_actor
    assert (f"{PKG}.ActorVitals", "heart_rate") in in_actor
    assert (f"{PKG}.ActorEnvironment", "breathable_atmosphere") in in_actor


def test_schema_without_the_actor_group_only_marks_actor_values_unsupported():
    pool = load_pool(make_files(cockpit=False))
    bad = unsupported(verify(pool, PHASE_A + COCKPIT + ACTOR))
    c = translate_cockpit(frame(pool, {}), bad)
    for name in ACTOR_VALUES:
        assert getattr(c, name) is UNSUPPORTED, name


def test_losing_one_vitals_field_degrades_only_that_value():
    bad = {(f"{PKG}.ActorVitals", "heart_rate")}
    c = cockpit({"actor": {"vitals": {"heart_rate": 70, "gravity": 1}}}, bad)
    assert c.heart_rate is UNSUPPORTED and c.gravity == Known(1.0)


# ---- values ----

def test_state_fields():
    c = cockpit({"actor": {"state": {
        "locomotion": "ACTOR_LOCOMOTION_STATE_SEATED", "crew_role": "ACTOR_CREW_ROLE_PILOT",
        "seat_name": " Pilot Seat ", "uec_balance": "1234567"}}})
    assert c.locomotion == Known("SEATED") and c.crew_role == Known("PILOT")
    assert c.seat_name == Known("Pilot Seat") and c.uec_balance == Known(1234567)
    c = cockpit({"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_EVA"}}})
    assert c.locomotion == Known("EVA") and c.crew_role is UNKNOWN and c.seat_name is UNKNOWN


def test_vitals_and_environment():
    c = cockpit({"actor": {
        "vitals": {"health": {"current": 80, "max": 100}, "oxygen": {"current": 1, "max": 1},
                   "hunger": {"current": 50, "max": 100}, "thirst": {"current": 40, "max": 100},
                   "body_temperature": {"current": 36.6, "max": 40},
                   "heart_rate": 72, "gravity": 0.5, "pressure": 1.2, "intoxication_level": 2},
        "environment": {"external_temperature": -12.5, "ambient_radiation_rate": 0.25,
                        "breathable_atmosphere": True}}})
    assert c.vital_health == Known(Gauge(80.0, 100.0))
    assert c.vital_body_temperature.value.current == pytest.approx(36.6)
    assert c.heart_rate == Known(72.0) and c.gravity == Known(0.5) and c.pressure.value == pytest.approx(1.2)
    assert c.intoxication_level == Known(2)
    assert c.external_temperature == Known(-12.5) and c.ambient_radiation_rate == Known(0.25)
    assert c.breathable_atmosphere == Known(True)


def test_missing_parents_and_non_finite_values_are_unknown():
    c = cockpit({"actor": {}})
    for name in ACTOR_VALUES:
        assert getattr(c, name) is UNKNOWN, name
    c = cockpit({"actor": {"state": {"seat_name": ""}}})       # blank text is no seat
    assert c.seat_name is UNKNOWN and c.locomotion is UNKNOWN and c.crew_role is UNKNOWN
    c = cockpit({"actor": {"vitals": {"heart_rate": "NaN", "gravity": "Infinity"},
                           "environment": {"external_temperature": "NaN"}}})
    assert c.heart_rate is UNKNOWN and c.gravity is UNKNOWN and c.external_temperature is UNKNOWN
    assert c.vital_health is UNKNOWN


# ---- contract details ----

def details(**d):
    return cockpit({"actor": {"state": {"tracked_contract": {"revision": 1, "details": d}}}})


def test_contract_details_carry_id_giver_and_deadline():
    c = details(contract_id="haul_01", title="Haul", giver_name="Covalex", ends_at_unix_ms="1700000000000")
    d = c.tracked_contract.value.details
    assert (d.contract_id, d.giver, d.ends_at_unix_ms) == ("haul_01", "Covalex", 1700000000000)


def test_contract_optional_details_are_none_when_absent():
    d = details(title="Haul").tracked_contract.value.details
    assert d.contract_id is None and d.giver is None and d.ends_at_unix_ms is None
    assert d.stops == ()


# ---- stops in the store ----

class Feed:
    def __init__(self):
        self.store, self.rev, self.t = StateStore(), 0, 0.0

    def see(self, objective=None, *, title="Haul", contract_id="c1", completed=0, total=3):
        self.rev += 1
        d = {"contract_id": contract_id, "title": title, "objectives_completed": completed,
             "objectives_total": total}
        if objective is not None:
            d["current_objective"] = {"text": objective}
        c = cockpit({"actor": {"state": {"tracked_contract": {"revision": self.rev, "details": d}}}})
        self.store.update(translate(frame(POOL, {}), set()), self.t, c)
        self.t += 1
        return self

    def nothing(self):
        c = cockpit({"actor": {"state": {"crime_stat": 0}}})
        self.store.update(translate(frame(POOL, {}), set()), self.t, c)
        return self

    @property
    def stops(self):
        t = self.store.cockpit_snapshot().tracked_contract
        return t.value.stops if isinstance(t, Known) else None


def test_changed_objective_marks_the_previous_one_done():
    f = Feed().see("Pick up cargo at Lorville")
    assert f.stops == (Stop("Pick up cargo at Lorville", False),)
    f.see("Deliver 0/5 boxes to Area18")
    assert f.stops == (Stop("Pick up cargo at Lorville", True), Stop("Deliver 0/5 boxes to Area18", False))


def test_texts_differing_only_in_digits_are_one_stop_with_the_latest_text():
    f = Feed().see("Deliver 0/5 boxes to Area18").see("Deliver 3/5 boxes to Area18")
    assert f.stops == (Stop("Deliver 3/5 boxes to Area18", False),)


def test_an_earlier_stop_coming_back_is_the_same_stop_and_current_again():
    f = Feed().see("Go to A").see("Go to B").see("Go to A")
    assert f.stops == (Stop("Go to A", False), Stop("Go to B", True))


def test_no_visible_objective_with_everything_completed_marks_the_last_stop_done():
    f = Feed().see("Deliver 5/5 boxes", total=1).see(None, completed=1, total=1)
    assert f.stops == (Stop("Deliver 5/5 boxes", True),)
    f = Feed().see("Go to A").see(None, completed=0, total=3)    # hidden, not finished
    assert f.stops == (Stop("Go to A", False),)


def test_stops_are_capped_at_twenty_keeping_the_latest():
    f = Feed()
    for i in range(25):
        f.see(f"Go to place{chr(97 + i)}")
    assert len(f.stops) == 20 and f.stops[0].text == "Go to placef" and f.stops[-1].done is False


def test_stops_reset_on_another_contract_untrack_and_clear():
    f = Feed().see("Go to A")
    f.see("Go to X", contract_id="c2", title="Other")
    assert f.stops == (Stop("Go to X", False),)
    f.nothing()
    assert f.store.cockpit_snapshot().tracked_contract is UNKNOWN
    f.see("Go to Y", contract_id="c2")
    assert f.stops == (Stop("Go to Y", False),)
    f.store.clear()
    f.see("Go to Z", contract_id="c2")
    assert f.stops == (Stop("Go to Z", False),)


def test_contract_without_id_is_keyed_by_title():
    f = Feed().see("Go to A", contract_id="", title="T1").see("Go to B", contract_id="", title="T2")
    assert f.stops == (Stop("Go to B", False),)


def test_the_same_revision_arriving_twice_is_not_logged_twice():
    f = Feed().see("Go to A")
    f.rev -= 1
    f.see("Go to B")                     # same revision number again
    assert f.stops == (Stop("Go to A", False),)
