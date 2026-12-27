"""5.0 PU travel contract, including early exit and unavailable data."""
import json

import pytest

from phase_a_schema import PKG, frame, make_files, make_pool, vehicle
from scfm.core import Core
from scfm.schema.pool import load_pool
from scfm.schema.requirements import PHASE_A
from scfm.schema.verify import unsupported, verify
from scfm.state.translate import translate
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known
from scfm.ui.server import StatusHub

POOL = make_pool()


def travel(state="TRAVELING", **fields):
    return frame(POOL, {"vehicle": {"state": {"quantum_travel": {
        "state": "QUANTUM_TRAVEL_STATE_" + state, **fields}}}})


def test_travel_fields_follow_official_types_and_localized_destination():
    s = translate(travel(destination={"id": "stanton2", "display_name": "Crusader"},
                         eta_seconds=125.5, remaining_distance_m=1234567890.125,
                         spool_ratio=1, calibration_ratio=0.5), set())
    assert s.quantum_state == Known("TRAVELING")
    assert s.quantum_destination == Known("Crusader")
    assert s.quantum_eta_seconds == Known(125.5)
    assert s.quantum_remaining_distance_m == Known(1234567890.125)
    assert s.quantum_spool_ratio == Known(1)
    assert s.quantum_calibration_ratio == Known(0.5)


def test_optional_zero_differs_from_absence():
    absent = translate(travel(), set())
    zero = translate(travel(eta_seconds=0, remaining_distance_m=0), set())
    assert absent.quantum_eta_seconds is UNKNOWN
    assert absent.quantum_remaining_distance_m is UNKNOWN
    assert zero.quantum_eta_seconds == Known(0)
    assert zero.quantum_remaining_distance_m == Known(0)
    assert translate(frame(POOL, vehicle(instruments={"quantum_fuel": 0})), set()).quantum_fuel == Known(0)
    assert translate(frame(POOL, vehicle(instruments={})), set()).quantum_fuel is UNKNOWN


@pytest.mark.parametrize("value", [-1, "NaN", "Infinity", "-Infinity"])
def test_invalid_travel_numbers_are_unknown(value):
    s = translate(travel(eta_seconds=value, remaining_distance_m=value), set())
    assert s.quantum_eta_seconds is UNKNOWN
    assert s.quantum_remaining_distance_m is UNKNOWN


@pytest.mark.parametrize("value", [-0.1, 1.1, "NaN", "Infinity"])
def test_invalid_progress_is_unknown(value):
    s = translate(travel(spool_ratio=value, calibration_ratio=value), set())
    assert s.quantum_spool_ratio is UNKNOWN
    assert s.quantum_calibration_ratio is UNKNOWN


def test_legacy_schema_degrades_quantum_without_disabling_gear():
    pool = load_pool(make_files(legacy=True))
    bad = unsupported(verify(pool, PHASE_A))
    s = translate(frame(pool, vehicle(flight_state={"is_landed": True})), bad)
    assert s.quantum_state is UNSUPPORTED
    assert s.quantum_eta_seconds is UNSUPPORTED
    assert s.quantum_fuel is UNSUPPORTED
    assert s.is_landed == Known(True)


def test_missing_eta_only_degrades_eta():
    s = translate(travel(remaining_distance_m=10), {(PKG + ".VehicleQuantumTravel", "eta_seconds")})
    assert s.quantum_eta_seconds is UNSUPPORTED
    assert s.quantum_remaining_distance_m == Known(10)


def test_destination_fallback_and_empty_destination():
    assert translate(travel(destination={"id": "unnamed-record"}), set()).quantum_destination == Known("unnamed-record")
    assert translate(travel(destination={}), set()).quantum_destination is UNKNOWN


def test_ui_snapshot_clears_on_early_exit_on_foot_and_stale_link():
    hub = StatusHub()
    core = Core(hub)
    core.on_link("live")
    core.on_frame(travel(destination={"display_name": "Crusader"}, eta_seconds=125,
                         remaining_distance_m=12000000))
    q = hub.snapshot()["quantum"]
    assert q["state"] == "TRAVELING" and q["destination"] == "Crusader"
    assert q["eta_seconds"] == 125 and q["remaining_distance_m"] == 12000000
    assert q["time_remaining"] == "02:05" and q["distance_remaining"] == "12,000 km"
    json.dumps(q, allow_nan=False)
    core.on_frame(travel("COOLDOWN"))
    q = hub.snapshot()["quantum"]
    assert q["state"] == "COOLDOWN" and q["eta_seconds"] is None
    assert q["remaining_distance_m"] is None and q["destination"] is None
    core.on_frame(frame(POOL))
    assert hub.snapshot()["quantum"]["state"] is None
    core.on_frame(travel(eta_seconds=100, remaining_distance_m=1000))
    core.on_link("waiting")
    assert hub.snapshot()["quantum"]["status"] == "stale"
    assert hub.snapshot()["quantum"]["eta_seconds"] is None
    core.on_link("down")
    assert hub.snapshot()["quantum"]["status"] == "disconnected"


def test_eta_not_displayed_outside_travel_even_if_field_is_present():
    hub = StatusHub()
    core = Core(hub)
    core.on_link("live")
    core.on_frame(travel("ALIGNING", eta_seconds=120, remaining_distance_m=1000,
                         spool_ratio=0.5, calibration_ratio=0))
    q = hub.snapshot()["quantum"]
    assert q["eta_seconds"] is None and q["remaining_distance_m"] is None
    assert q["spool_percent"] == 50 and q["calibration_percent"] == 0


def test_progress_is_published_for_the_current_leg_and_null_when_not_live():
    hub = StatusHub()
    core = Core(hub)
    core.on_link("live")
    core.on_frame(travel(destination={"display_name": "Crusader"}, remaining_distance_m=1000))
    q = hub.snapshot()["quantum"]
    assert q["progress"] == 0 and q["progress_percent"] == 0
    core.on_frame(travel(destination={"display_name": "Crusader"}, remaining_distance_m=250))
    q = hub.snapshot()["quantum"]
    assert q["progress"] == 0.75 and q["progress_percent"] == 75
    assert q["availability"]["progress"] == "known"
    core.on_frame(travel("COOLDOWN"))
    q = hub.snapshot()["quantum"]
    assert q["progress"] is None and q["progress_percent"] is None
    core.on_frame(travel(remaining_distance_m=100))
    core.on_link("waiting")
    assert hub.snapshot()["quantum"]["progress"] is None
    json.dumps(hub.snapshot()["quantum"], allow_nan=False)


def quantum_of(core_hub, *args, **fields):
    core, hub = core_hub
    core.on_frame(travel(*args, **fields))
    return hub.snapshot()["quantum"]


def test_locked_is_a_full_calibration_even_while_the_game_still_says_idle():
    """Seen on a real jump: IDLE during the calibration and the lock, ALIGNING for the last 0.1 s only."""
    hub = StatusHub()
    core = Core(hub)
    core.on_link("live")
    both = core, hub
    assert quantum_of(both, "IDLE", spool_ratio=1)["locked"] is False
    assert quantum_of(both, "IDLE", spool_ratio=1, calibration_ratio=.6)["locked"] is False
    assert quantum_of(both, "IDLE", spool_ratio=1, calibration_ratio=1)["locked"] is True
    assert quantum_of(both, "ALIGNING", spool_ratio=1, calibration_ratio=1)["locked"] is True
    assert quantum_of(both, "TRAVELING", spool_ratio=1, calibration_ratio=1)["locked"] is False
    # just out of the jump the old calibration is still there for a moment
    assert quantum_of(both, "IDLE", spool_ratio=1, calibration_ratio=1)["locked"] is False
    assert quantum_of(both, "COOLDOWN")["locked"] is False
    assert quantum_of(both, "IDLE", spool_ratio=1, calibration_ratio=1)["locked"] is True
    core.on_link("down")
    assert hub.snapshot()["quantum"]["locked"] is False
