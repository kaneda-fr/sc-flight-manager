"""Learned quantum fuel per Gm: sampled from the player's own jumps (scfm/qt_fuel.py)."""
import asyncio
import json

import pytest

from phase_a_schema import frame, make_pool
from scfm.core import Core
from scfm.qt_fuel import QtFuelMeter, load_rates, save_rates
from scfm.state.model import ShipState
from scfm.state.tri import UNKNOWN, Known
from scfm.ui.server import StatusHub

POOL = make_pool()
SHIP = "DRAK_Cutlass_Black"


def known(v):
    return UNKNOWN if v is None else Known(v)


def feed(meter, phase, fuel, gm=None, ship=SHIP, to="Area18"):
    meter.observe(ShipState(quantum_state=known(phase), quantum_fuel=known(fuel),
                            quantum_destination=known(to),
                            quantum_remaining_distance_m=known(None if gm is None else gm * 1e9)),
                  ship)


def jump(meter, before, after, gm=10, end_gm=0.01, ship=SHIP):
    feed(meter, "TRAVELING", before, gm, ship)
    feed(meter, "TRAVELING", (before + after) / 2, end_gm, ship)
    feed(meter, "COOLDOWN", after, None, ship)


def test_a_normal_jump_gives_the_rate_over_the_whole_distance():
    m = QtFuelMeter()
    jump(m, 0.8, 0.7)
    assert m.rate() == (pytest.approx(0.01), 1)


def test_the_distance_missing_in_the_last_frames_of_an_arrival_does_not_lose_the_jump():
    m = QtFuelMeter()
    for args in [("TRAVELING", .8, 10), ("TRAVELING", .71, 1e-9), ("TRAVELING", .7, None), ("IDLE", .7, None)]:
        feed(m, *args)
    assert m.rate() == (pytest.approx(0.01), 1)


def test_an_aborted_jump_counts_only_the_distance_travelled():
    m = QtFuelMeter()
    jump(m, 0.8, 0.77, gm=10, end_gm=7)
    assert m.rate() == (pytest.approx(0.01), 1)


@pytest.mark.parametrize("frames", [
    # no reading of the distance after the start: the end is unknown
    [("TRAVELING", .8, 10), ("COOLDOWN", .7, None)],
    [("TRAVELING", .8, 10), ("TRAVELING", .75, None), ("COOLDOWN", .7, None)],
    # refuelled during the jump, even if the total still dropped
    [("TRAVELING", .8, 10), ("TRAVELING", .9, 5), ("TRAVELING", .75, .01), ("COOLDOWN", .7, None)],
    # fuel up or unchanged
    [("TRAVELING", .5, 10), ("TRAVELING", .5, .01), ("COOLDOWN", .5, None)],
    # too short
    [("TRAVELING", .8, .4), ("TRAVELING", .79, .001), ("COOLDOWN", .79, None)],
    # implausibly high and low rates
    [("TRAVELING", .9, 1), ("TRAVELING", .5, .001), ("COOLDOWN", .5, None)],
    [("TRAVELING", .8, 100), ("TRAVELING", .7999, .01), ("COOLDOWN", .7999, None)],
    # fuel or state unreadable at the end
    [("TRAVELING", .8, 10), ("TRAVELING", .75, .01), ("COOLDOWN", None, None)],
    [("TRAVELING", .8, 10), ("TRAVELING", .75, .01), (None, .7, None)],
    # no starting fuel or distance
    [("TRAVELING", None, 10), ("TRAVELING", .75, .01), ("COOLDOWN", .7, None)],
    [("TRAVELING", .8, None), ("TRAVELING", .75, .01), ("COOLDOWN", .7, None)],
])
def test_unusable_jumps_are_discarded(frames):
    m = QtFuelMeter()
    for phase, fuel, gm in frames:
        feed(m, phase, fuel, gm)
    assert m.rate() == (None, 0)


@pytest.mark.parametrize("other", ["MISC_Freelancer", None])
def test_a_ship_change_during_the_jump_discards_it(other):
    m = QtFuelMeter()
    feed(m, "TRAVELING", .8, 10)
    feed(m, "TRAVELING", .75, .01)
    feed(m, "COOLDOWN", .7, ship=other)
    assert m.rate() == (None, 0)


def test_a_new_destination_starts_the_measurement_again():
    m = QtFuelMeter()
    feed(m, "TRAVELING", .8, 10, to="A")
    feed(m, "TRAVELING", .75, 30, to="B")
    feed(m, "TRAVELING", .7, .01, to="B")
    feed(m, "COOLDOWN", .6, to="B")
    assert m.rate() == (pytest.approx(0.005), 1)


def test_an_abandoned_jump_is_not_sampled():
    m = QtFuelMeter()
    feed(m, "TRAVELING", .8, 10)
    feed(m, "TRAVELING", .75, .01)
    m.abandon()
    feed(m, "COOLDOWN", .7)
    assert m.rate() == (None, 0)


def test_later_samples_are_smoothed_and_kept_per_ship_class():
    m = QtFuelMeter()
    jump(m, 0.8, 0.7)                    # 0.010
    jump(m, 0.7, 0.5)                    # 0.020
    assert m.rate() == (pytest.approx(0.3 * 0.02 + 0.7 * 0.01), 2)
    feed(m, "IDLE", .9, ship="MISC_Freelancer")
    assert m.rate() == (None, 0)
    feed(m, "IDLE", .9, ship=None)       # a frame without a ship keeps the last one
    assert m.rate() == (None, 0)


def test_rates_survive_a_round_trip_and_bad_files_are_ignored(tmp_path):
    m, path = QtFuelMeter(), tmp_path / "sub" / "qt_fuel.json"
    jump(m, 0.8, 0.7)
    asyncio.run(save_rates(m, path))
    assert set(json.loads(path.read_text())["ships"]) == {SHIP}
    back = QtFuelMeter()
    asyncio.run(load_rates(back, path))
    feed(back, "IDLE", .5)
    assert back.rate() == (pytest.approx(0.01), 1)
    path.write_text(json.dumps({"ships": {"a": {"fuel_per_gm": 5, "samples": 1}, "b": 3,
                                          "c": {"fuel_per_gm": .01, "samples": 0}}}))
    junk = QtFuelMeter()
    asyncio.run(load_rates(junk, path))
    assert junk.to_json() == {"ships": {}}


def telemetry(state, fuel, gm=None):
    travel = {"state": "QUANTUM_TRAVEL_STATE_" + state}
    if gm is not None:
        travel["remaining_distance_m"] = gm * 1e9
    return frame(POOL, {"vehicle": {"state": {
        "class_name": SHIP, "name": "Cutlass", "quantum_travel": travel,
        "flight": {"instruments": {"quantum_fuel": fuel}}}}})


def fly(core):
    core.on_frame(telemetry("TRAVELING", .8, 10))
    core.on_frame(telemetry("TRAVELING", .75, .01))
    core.on_frame(telemetry("COOLDOWN", .7))


def test_the_snapshot_has_no_rate_without_a_sample():
    hub = StatusHub()
    core = Core(hub, cargo_table={})
    core.on_link("live")
    core.on_frame(telemetry("IDLE", .8))
    q = hub.snapshot()["quantum"]
    assert q["fuel_per_gm"] is None and q["fuel_samples"] == 0


def test_a_flown_jump_is_published_saved_and_loaded(tmp_path):
    async def run():
        hub = StatusHub()
        core = Core(hub, cargo_table={}, qt_fuel_path=tmp_path / "qt_fuel.json")
        core.on_link("live")
        fly(core)
        q = hub.snapshot()["quantum"]
        assert q["fuel_per_gm"] == pytest.approx(0.01) and q["fuel_samples"] == 1
        await core.shutdown()
        hub = StatusHub()
        again = Core(hub, cargo_table={}, qt_fuel_path=tmp_path / "qt_fuel.json")
        await again.load_state()
        again.on_link("live")
        again.on_frame(telemetry("IDLE", .5))
        assert hub.snapshot()["quantum"]["fuel_samples"] == 1
        await again.shutdown()
    asyncio.run(run())


def test_losing_the_link_drops_the_jump_in_progress():
    hub = StatusHub()
    core = Core(hub, cargo_table={})
    core.on_link("live")
    core.on_frame(telemetry("TRAVELING", .8, 10))
    core.on_frame(telemetry("TRAVELING", .75, .01))
    core.on_link("waiting")
    core.on_link("live")
    core.on_frame(telemetry("COOLDOWN", .7))
    assert hub.snapshot()["quantum"]["fuel_samples"] == 0


# ---- live estimate while traveling ----

def test_a_ship_without_a_rate_gets_a_live_one_during_its_first_jump():
    m = QtFuelMeter()
    feed(m, "TRAVELING", .8, 10)
    assert m.estimate() == (None, 0, False)          # nothing travelled yet
    feed(m, "TRAVELING", .796, 9.6)                  # 0.4 Gm: too little
    assert m.estimate() == (None, 0, False)
    feed(m, "TRAVELING", .76, 8)                     # 2 Gm, 0.04 used
    assert m.estimate() == (pytest.approx(0.02), 0, True)
    assert m.rate() == (None, 0)                     # provisional, not stored


def test_the_live_rate_weighs_more_the_further_the_jump_has_gone():
    m = QtFuelMeter()
    jump(m, .8, .7)                                  # stored 0.010
    feed(m, "TRAVELING", .9, 30)
    feed(m, "TRAVELING", .8, 25)                     # live 0.02 over 5 Gm: w = 0.25
    assert m.estimate() == (pytest.approx(.75 * .01 + .25 * .02), 1, True)
    feed(m, "TRAVELING", .4, 5)                      # 25 Gm: w = 1
    assert m.estimate() == (pytest.approx(.02), 1, True)


@pytest.mark.parametrize("frame_after", [
    ("TRAVELING", .76, None),       # distance unreadable now
    ("TRAVELING", None, 7),         # fuel unreadable now
    ("TRAVELING", .9, 7),           # refuelled: the jump is spoiled
    ("IDLE", .76, None),            # left travel
])
def test_the_live_part_is_dropped_when_it_cannot_be_trusted(frame_after):
    m = QtFuelMeter()
    jump(m, .8, .7)
    feed(m, "TRAVELING", .8, 10)
    feed(m, "TRAVELING", .76, 8)
    assert m.estimate()[2]
    feed(m, *frame_after)
    assert m.estimate()[2] is False


def test_an_aborted_or_interrupted_jump_falls_back_to_the_stored_rate():
    m = QtFuelMeter()
    jump(m, .8, .7)
    feed(m, "TRAVELING", .8, 10)
    feed(m, "TRAVELING", .76, 8)
    m.abandon()
    assert m.estimate() == (pytest.approx(.01), 1, False)


def test_the_snapshot_carries_the_live_rate_and_only_arrival_is_saved(tmp_path):
    async def run():
        hub, path = StatusHub(), tmp_path / "qt_fuel.json"
        core = Core(hub, cargo_table={}, qt_fuel_path=path)
        core.on_link("live")
        core.on_frame(telemetry("TRAVELING", .8, 10))
        core.on_frame(telemetry("TRAVELING", .76, 8))
        q = hub.snapshot()["quantum"]
        assert q["fuel_per_gm"] == pytest.approx(.02) and q["fuel_rate_live"] is True
        assert q["fuel_samples"] == 0 and not core._learned_saves and not path.exists()
        core.on_frame(telemetry("TRAVELING", .7, .01))
        core.on_frame(telemetry("COOLDOWN", .7))
        q = hub.snapshot()["quantum"]
        assert q["fuel_rate_live"] is False and q["fuel_samples"] == 1
        await core.shutdown()
        assert json.loads(path.read_text())["ships"][SHIP]["samples"] == 1
    asyncio.run(run())
