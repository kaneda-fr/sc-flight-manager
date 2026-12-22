"""WP29: what FLIGHT DATA shows while landed (`flight_log` hub key)."""
import asyncio

from gamelog_fixtures import *  # noqa: F403
from phase_a_schema import frame
from test_core_missions import M1, M2, O1, POOL, poll, started

HAUL = [accepted(5, M1, "Haul A"), marker(5, M1, O1), leg_note(6, M1, O1, 4, 10, "Waste", "Port One")]


def fly(core, clock, at, landed):
    clock.now = at
    msg = {} if landed is None else {"vehicle": {"state": {"flight": {"state": {"is_landed": landed}}}}}
    core.on_frame(frame(POOL, msg))                  # no vehicle: unknown


def fl(hub):
    return hub.snapshot()["flight_log"]


def test_landing_starts_the_timer(tmp_path):
    hub, core, _, clock = started(tmp_path)
    fly(core, clock, 0, True)
    assert fl(hub)["landed"] is True and fl(hub)["landed_for_s"] is None   # no landing seen
    fly(core, clock, 1, False)
    assert fl(hub)["landed"] is False and fl(hub)["landed_for_s"] is None
    fly(core, clock, 3, True)
    fly(core, clock, 68, True)
    assert fl(hub)["landed_for_s"] == 65
    clock.now = 70
    core.refresh()
    assert fl(hub)["landed_for_s"] == 67


def test_airborne_accumulates_only_while_live_and_not_landed(tmp_path):
    hub, core, _, clock = started(tmp_path)
    for t, landed in ((0, True), (1, False), (2, False), (3, False), (4, True), (5, True),
                      (6, None), (7, None), (8, False), (9, False)):
        fly(core, clock, t, landed)
    assert fl(hub)["airborne_s"] == 4            # 1→4 and 8→9
    core.on_link("waiting")
    assert fl(hub)["landed"] is None
    clock.now = 100
    core.on_link("live")
    fly(core, clock, 101, False)
    assert fl(hub)["airborne_s"] == 4            # the outage is not flight time


def test_a_stall_between_frames_is_not_flight_time(tmp_path):
    hub, core, _, clock = started(tmp_path)
    fly(core, clock, 0, False)
    fly(core, clock, 600, False)
    assert fl(hub)["airborne_s"] == 0


def _flown(tmp_path):
    hub, core, root, clock = started(tmp_path)
    for t, landed in ((0, False), (4, False), (5, True), (6, True)):
        fly(core, clock, t, landed)
    assert fl(hub)["airborne_s"] == 5 and fl(hub)["landed_for_s"] == 1
    return hub, core, root, clock


def _is_reset(hub):
    assert fl(hub)["airborne_s"] == 0 and fl(hub)["landed_for_s"] is None


def test_a_replaced_game_log_resets(tmp_path):
    hub, core, root, _ = _flown(tmp_path)
    (root / "Game.log").write_text("x\n")        # truncated: the game restarted
    poll(core)
    _is_reset(hub)


def test_a_log_gone_and_back_resets(tmp_path):
    hub, core, root, _ = _flown(tmp_path)
    (root / "Game.log").unlink()
    poll(core)
    (root / "Game.log").write_text("x\n")
    poll(core)
    _is_reset(hub)


def test_resetting_the_missions_keeps_the_flight_time(tmp_path):
    hub, core, _, _ = _flown(tmp_path)
    asyncio.run(core.reset_missions())
    assert fl(hub)["airborne_s"] == 5


def test_replay_loop_resets(tmp_path):
    hub, core, _, _ = _flown(tmp_path)
    core.replay_loop()
    _is_reset(hub)


def test_run_start_is_the_oldest_active_contract(tmp_path):
    hub, *_ = started(tmp_path, HAUL + [accepted(2, M2, "Haul B"), marker(2, M2, "dropoff_b")])
    assert fl(hub)["run_started_at"].startswith("2026-")
    assert fl(hub)["run_started_at"] == min(
        m["accepted_at"] for m in hub.snapshot()["missions"]["active"])


def test_summary(tmp_path):
    done = "cccccccc-0000-0000-0000-000000000003"
    old = "dddddddd-0000-0000-0000-000000000004"
    lines = [accepted(0, old, "Before the run"), mission_ended(1, old), award(2, 100),
             *HAUL,
             accepted(7, done, "Haul C"), marker(7, done, "dropoff_c"),
             leg_note(8, done, "dropoff_c", 0, 7, "Iron", "Port Two"),
             mission_ended(9, done), award(10, 5000)]
    hub, *_ = started(tmp_path, lines)
    out = fl(hub)
    assert out["delivered_scu"] == 4 + 7         # active: 4 of 10; finished: all 7
    assert out["contracts_done"] == 1            # the one that ended before the run is not in it
    assert out["earned_auec"] == 5100            # every reward of the game session


def test_no_active_contract_is_no_run(tmp_path):
    hub, *_ = started(tmp_path, [])
    out = fl(hub)
    assert out["run_started_at"] is None
    assert out["delivered_scu"] == 0 and out["contracts_done"] == 0 and out["earned_auec"] == 0


def test_the_last_run_stays_until_a_new_contract(tmp_path):
    ended = "eeeeeeee-0000-0000-0000-000000000005"
    lines = [accepted(3, ended, "Haul E"), marker(3, ended, "dropoff_e"),
             leg_note(4, ended, "dropoff_e", 0, 9, "Gold", "Port Three"),
             mission_ended(8, ended), award(9, 700)]
    hub, *_ = started(tmp_path, lines)            # the run's only contract has ended: none active
    out = fl(hub)
    run_start = out["run_started_at"]
    assert run_start and run_start.startswith("2026-") and out["run_over"] is True
    assert out["run_ended_at"] and out["run_ended_at"] >= run_start
    assert out["delivered_scu"] == 9 and out["contracts_done"] == 1


def test_a_new_contract_starts_a_new_run(tmp_path):
    ended = "eeeeeeee-0000-0000-0000-000000000005"
    hub, *_ = started(tmp_path, [accepted(3, ended, "Haul E"), marker(3, ended, "dropoff_e"),
                                 mission_ended(8, ended), award(9, 700), *HAUL[:0],
                                 accepted(20, M1, "Haul A"), marker(20, M1, O1)])
    out = fl(hub)
    assert out["run_over"] is False and out["run_ended_at"] is None
    assert out["contracts_done"] == 0             # the earlier run is not in this one
