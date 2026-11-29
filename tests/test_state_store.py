import pytest

from scfm.state.model import ShipState
from scfm.state.store import StateStore
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known


def state(**fields):
    return ShipState(**{k: Known(v) if not hasattr(v, "text") else v for k, v in fields.items()})


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_no_snapshot_before_the_first_frame():
    assert StateStore().snapshot(0.0) is None


def test_snapshot_without_alerts_is_the_last_frame():
    store = StateStore()
    s = state(gear="DEPLOYED", hit="NOMINAL")
    store.update(s, 1.0)
    assert store.snapshot(5.0) == s


def test_the_latest_frame_replaces_the_previous_one():
    store = StateStore()
    store.update(state(gear="DEPLOYED"), 1.0)
    store.update(state(gear="RETRACTED"), 2.0)
    assert store.snapshot(2.0).gear == Known("RETRACTED")


@pytest.mark.parametrize("field", ["hit", "misl"])
@pytest.mark.parametrize("alert", ["MINOR_ON", "MINOR_FLASHING", "MAJOR_ON", "MAJOR_FLASHING"])
def test_an_alert_holds_for_800_ms_after_it_clears(field, alert):
    store = StateStore()
    store.update(state(**{field: alert}), 10.0)
    store.update(state(**{field: "NOMINAL"}), 10.07)
    assert getattr(store.snapshot(10.07), field) == Known(alert)
    assert getattr(store.snapshot(10.79), field) == Known(alert)


@pytest.mark.parametrize("field", ["hit", "misl"])
def test_the_latch_expires_at_the_hold(field):
    store = StateStore()
    store.update(state(**{field: "MAJOR_ON"}), 10.0)
    store.update(state(**{field: "NOMINAL"}), 10.07)
    assert getattr(store.snapshot(10.8), field) == Known("NOMINAL")
    assert getattr(store.snapshot(12.0), field) == Known("NOMINAL")


def test_hold_is_configurable():
    store = StateStore(hold=0.1)
    store.update(state(hit="MINOR_ON"), 0.0)
    store.update(state(hit="NOMINAL"), 0.05)
    assert store.snapshot(0.09).hit == Known("MINOR_ON")
    assert store.snapshot(0.11).hit == Known("NOMINAL")


def test_a_live_alert_is_reported_as_is():
    store = StateStore()
    store.update(state(hit="MINOR_ON"), 1.0)
    assert store.snapshot(1.0).hit == Known("MINOR_ON")


def test_the_worst_value_is_kept_not_the_latest():
    store = StateStore()
    store.update(state(hit="MAJOR_FLASHING"), 10.0)
    store.update(state(hit="MINOR_ON"), 10.2)
    store.update(state(hit="NOMINAL"), 10.3)
    assert store.snapshot(10.5).hit == Known("MAJOR_FLASHING")


def test_a_worse_live_value_beats_a_milder_latch():
    store = StateStore()
    store.update(state(hit="MINOR_ON"), 10.0)
    store.update(state(hit="MAJOR_ON"), 10.1)
    assert store.snapshot(10.1).hit == Known("MAJOR_ON")


def test_when_the_worst_expires_a_younger_milder_alert_still_holds():
    store = StateStore()
    store.update(state(hit="MAJOR_ON"), 10.0)
    store.update(state(hit="MINOR_ON"), 10.6)
    store.update(state(hit="NOMINAL"), 10.7)
    assert store.snapshot(10.75).hit == Known("MAJOR_ON")
    assert store.snapshot(10.9).hit == Known("MINOR_ON")
    assert store.snapshot(11.5).hit == Known("NOMINAL")


def test_a_continuing_alert_extends_the_hold():
    store = StateStore()
    for t in (10.0, 10.5, 11.0, 11.5):
        store.update(state(misl="MINOR_FLASHING"), t)
    store.update(state(misl="NOMINAL"), 11.57)
    assert store.snapshot(12.2).misl == Known("MINOR_FLASHING")
    assert store.snapshot(12.4).misl == Known("NOMINAL")


@pytest.mark.parametrize("quiet", ["NOMINAL", "OFF"])
def test_nominal_and_off_are_not_latched(quiet):
    store = StateStore()
    store.update(state(hit=quiet), 10.0)
    store.update(state(hit="NOMINAL"), 10.1)
    assert store.snapshot(10.1).hit == Known("NOMINAL")


def test_hit_and_misl_latch_independently():
    store = StateStore()
    store.update(state(hit="MINOR_ON", misl="NOMINAL"), 10.0)
    store.update(state(hit="NOMINAL", misl="MAJOR_ON"), 10.5)
    store.update(state(hit="NOMINAL", misl="NOMINAL"), 10.6)
    snap = store.snapshot(10.9)
    assert (snap.hit, snap.misl) == (Known("NOMINAL"), Known("MAJOR_ON"))


def test_other_annunciators_are_never_latched():
    store = StateStore()
    store.update(state(prox="MAJOR_ON", shld="MINOR_ON"), 10.0)
    store.update(state(prox="NOMINAL", shld="NOMINAL"), 10.1)
    snap = store.snapshot(10.2)
    assert (snap.prox, snap.shld) == (Known("NOMINAL"), Known("NOMINAL"))


def test_an_alert_survives_the_vehicle_vanishing_for_a_frame():
    store = StateStore()
    store.update(state(hit="MAJOR_ON"), 10.0)
    store.update(ShipState(), 10.07)          # hit now UNKNOWN
    assert store.snapshot(10.2).hit == Known("MAJOR_ON")
    assert store.snapshot(10.9).hit is UNKNOWN


def test_unsupported_stays_unsupported():
    store = StateStore()
    store.update(ShipState(hit=UNSUPPORTED), 10.0)
    assert store.snapshot(10.1).hit is UNSUPPORTED


def test_the_snapshot_is_not_mutated_and_non_latched_fields_pass_through():
    store = StateStore()
    s = state(hit="MINOR_ON", gear="DEPLOYED")
    store.update(s, 10.0)
    store.update(state(hit="NOMINAL", gear="RETRACTED"), 10.1)
    snap = store.snapshot(10.2)
    assert snap.gear == Known("RETRACTED") and s.hit == Known("MINOR_ON")


def test_clear_drops_the_state_and_the_latches():
    store = StateStore()
    store.update(state(hit="MAJOR_ON"), 10.0)
    store.clear()
    assert store.snapshot(10.1) is None
    store.update(state(hit="NOMINAL"), 10.2)
    assert store.snapshot(10.3).hit == Known("NOMINAL")


def test_the_latch_lives_in_the_store_so_it_survives_a_page_change():
    """evaluate() takes the snapshot; the page is not part of the store."""
    from scfm.policy import evaluate
    clock = Clock()
    store = StateStore()
    store.update(state(hit="MAJOR_FLASHING"), clock())
    clock.now += 0.1
    store.update(state(hit="NOMINAL"), clock())
    clock.now += 0.1
    combat = evaluate(store.snapshot(clock()), "combat")
    hauling = evaluate(store.snapshot(clock()), "hauling")
    assert combat["B3"].color == "red" and "hit" in combat["B3"].reason
    assert hauling["B3"].color == "off"          # hauling B3 is prox, unaffected
    clock.now += 0.2                              # knob back to combat, still inside the hold
    assert evaluate(store.snapshot(clock()), "combat")["B3"].color == "red"
    clock.now += 1.0
    assert evaluate(store.snapshot(clock()), "combat")["B3"].color == "off"
