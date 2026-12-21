"""Quantum route progress: derived from the game's remaining distance, never guessed."""
import pytest

from phase_a_schema import PKG, S, frame, make_pool
from scfm.state import StateStore
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known


def ship(state="TRAVELING", remaining=None, destination="Crusader"):
    kw = {"quantum_state": state}
    if remaining is not None:
        kw["quantum_remaining_distance_m"] = remaining
    if destination is not None:
        kw["quantum_destination"] = destination
    return S(**kw)


def progress(store, now=0.0):
    return store.snapshot(now).quantum_progress


def feed(store, *frames):
    for i, s in enumerate(frames):
        store.update(s, float(i))
    return progress(store)


def test_progress_is_one_minus_remaining_over_first_traveling_remaining():
    store = StateStore()
    assert feed(store, ship(remaining=1000)) == Known(0)
    store.update(ship(remaining=750), 1)
    assert progress(store) == Known(0.25)
    store.update(ship(remaining=0), 2)
    assert progress(store) == Known(1)


def test_progress_is_unknown_before_traveling_and_when_distance_missing():
    store = StateStore()
    assert feed(store, ship("ALIGNING", remaining=1000)) is UNKNOWN
    store.update(ship(remaining=1000), 1)
    store.update(ship(remaining=None), 2)
    assert progress(store) is UNKNOWN


def test_first_traveling_frame_without_distance_means_unknown_for_that_jump():
    store = StateStore()
    store.update(ship(remaining=None), 0)
    store.update(ship(remaining=500), 1)
    assert progress(store) is UNKNOWN          # no baseline for this jump: nothing invented


def test_progress_is_clamped():
    store = StateStore()
    feed(store, ship(remaining=100))
    store.update(ship(remaining=150), 1)       # distance grew
    assert progress(store) == Known(0)


def test_zero_baseline_is_unknown():
    store = StateStore()
    assert feed(store, ship(remaining=0)) is UNKNOWN


def test_leaving_traveling_resets_the_baseline():
    store = StateStore()
    feed(store, ship(remaining=1000))
    store.update(ship(remaining=500), 1)
    store.update(ship("COOLDOWN", remaining=None, destination=None), 2)
    assert progress(store) is UNKNOWN
    store.update(ship(remaining=200), 3)       # a new jump starts at 200
    assert progress(store) == Known(0)
    store.update(ship(remaining=100), 4)
    assert progress(store) == Known(0.5)


def test_destination_change_resets_the_baseline():
    store = StateStore()
    feed(store, ship(remaining=1000, destination="Crusader"))
    store.update(ship(remaining=400, destination="Hurston"), 1)
    assert progress(store) == Known(0)
    store.update(ship(remaining=200, destination="Hurston"), 2)
    assert progress(store) == Known(0.5)


def test_missing_destination_midflight_does_not_reset():
    store = StateStore()
    feed(store, ship(remaining=1000))
    store.update(ship(remaining=500, destination=None), 1)
    assert progress(store) == Known(0.5)


def test_clear_resets():
    store = StateStore()
    feed(store, ship(remaining=1000))
    store.clear()
    store.update(ship(remaining=100), 5)
    assert progress(store) == Known(0)


def test_unsupported_inputs_make_progress_unsupported():
    store = StateStore()
    store.update(S(quantum_state="TRAVELING", quantum_remaining_distance_m=UNSUPPORTED), 0)
    assert progress(store) is UNSUPPORTED
    store.update(S(quantum_state=UNSUPPORTED), 1)
    assert progress(store) is UNSUPPORTED
