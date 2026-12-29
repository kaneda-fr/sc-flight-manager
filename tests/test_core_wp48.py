"""WP48 in the core: published blocks, resets, and the LEDs spared."""
from pathlib import Path

from scfm.core import Core
from scfm.mock.schema import frame, make_pool
from scfm.ui.server import StatusHub

POOL = make_pool()
SHIP = "CRUS_Starlifter_C2"


def note(text):
    return f'<2026-12-27T09:21:37.662Z> [Notice] <SHUDEvent_OnNotification> Added notification "{text}: " [7] to queue.'


def a_frame(uec=1000, fps=None, events=(), state="IDLE", calibration=0, landed=True):
    data = {"vehicle": {"state": {"class_name": SHIP, "flight": {"state": {"is_landed": landed}},
                                  "quantum_travel": {"state": "QUANTUM_TRAVEL_STATE_" + state,
                                                     "calibration_ratio": calibration}}},
            "actor": {"state": {"uec_balance": uec}},
            "events": {"events": [{"type": "GAME_EVENT_TYPE_" + e} for e in events]}}
    if fps:
        data["game"] = {"debug": {"server": {"fps": fps}}}
    return frame(POOL, data)


def make():
    hub, now = StatusHub(), [100.0]
    core = Core(hub, cargo_table={}, clock=lambda: now[0], replay_file=Path("x.jsonl"))
    core.on_link("live")
    return hub, core, now


def test_the_blocks_are_there_from_the_start():
    hub, _, _ = make()
    snap = hub.snapshot()
    assert snap["session"] == {"deaths": 0, "blueprints": [], "spent_auec": 0} and snap["server_health"] is None
    q = snap["quantum"]
    assert (q["blocked"], q["detour"], q["fuel_need"]) == (None, False, None)


def test_session_and_server_health_follow_frames_and_lines_and_reset_with_the_replay():
    hub, core, now = make()
    core.replay_gamelog(note("Received Blueprint: Demo"))
    core.on_frame(a_frame(uec=1000, fps=2))
    for i in range(16):
        now[0] += 1
        core.on_frame(a_frame(uec=900, fps=2, events=("ACTOR_DEAD",) if i == 0 else ()))
    snap = hub.snapshot()
    assert snap["session"] == {"deaths": 1, "blueprints": ["Demo"], "spent_auec": 100}
    assert snap["server_health"] == "bad"
    core.on_link("waiting")
    core.refresh()
    assert hub.snapshot()["server_health"] is None
    core.replay_loop()
    core.refresh()
    assert hub.snapshot()["session"] == {"deaths": 0, "blueprints": [], "spent_auec": 0}


def test_an_unknown_balance_is_no_fall():
    hub, core, _ = make()
    core.on_frame(a_frame(uec=1000))
    core.on_link("waiting")
    core.on_link("live")
    core.on_frame(a_frame(uec=10))
    assert hub.snapshot()["session"]["spent_auec"] == 0


def test_blocked_detour_and_fuel_need_reach_the_quantum_block():
    hub, core, now = make()
    nav = "<2026-12-27T09:00:00Z> [Notice] <{}> CSCItemNavigation::{}"
    core.jump_eta.merge_json({"ships": {SHIP: {"units": 1000, "speed": None, "jumps": [[20, 30]]}}})
    core.qt_fuel.merge_json({"ships": {SHIP: {"fuel_per_gm": .004, "samples": 3}}})
    core.replay_gamelog(nav.format("Player Selected Quantum Target - Local", "OnPlayerSelectedQuantumTarget|Player has selected point 9 as"))
    core.replay_gamelog(nav.format("Found Obstruction while Routing - Routing Around", "ProcessNextNodeForRoute|"))
    core.replay_gamelog(nav.format("Calculate Route", "CalculateRoute|Successfully calculated route to 9 fuel estimate 22750.0"))
    core.on_frame(a_frame(calibration=.5))
    q = hub.snapshot()["quantum"]
    assert q["detour"] is True and q["target_set"] is True
    assert abs(q["fuel_need"] - .091) < 1e-9
    core.replay_gamelog(note("Quantum Travel: Your destination is obstructed"))
    core.refresh()
    assert hub.snapshot()["quantum"]["blocked"] == "obstructed"
    core.on_frame(a_frame(state="ALIGNING", calibration=1))
    assert hub.snapshot()["quantum"]["blocked"] is None
    core.replay_gamelog("<2026-12-27T09:00:00Z> [Notice] <CMapDisplayStarMap::CancelQuantumRoute> cancel")
    core.on_frame(a_frame())
    q = hub.snapshot()["quantum"]
    assert (q["detour"], q["fuel_need"]) == (False, None)


def test_the_queue_ends_on_landing():
    hub, core, now = make()
    core.on_frame(a_frame(landed=False))
    core.replay_gamelog('<2026-12-27T09:00:00Z> [Notice] <SHUDEvent_OnNotification> Added notification "Joined hangar queue.')
    core.replay_gamelog('Your place: 1. Max. estimated wait: 100.000000 s.: " [32] to queue.')
    core.refresh()
    assert hub.snapshot()["notices"]["queue"] == {"place": 1, "wait_s": 100}
    core.on_frame(a_frame(landed=True))
    assert hub.snapshot()["notices"]["queue"] is None


def test_a_failure_in_a_new_part_does_not_cost_the_leds():
    hub, core, now = make()

    def broken(*_args):
        raise RuntimeError("boom")

    core.session.frame = core.session.line = core.session.balance = broken
    core.server_health.observe = core.server_health.status = broken
    core.qt_blocked.line = core.qt_blocked.observe = broken
    core.notices.observe = broken
    core.replay_gamelog(note("Received Blueprint: Demo"))
    core.on_frame(a_frame(state="TRAVELING"))
    assert hub.snapshot()["quantum"]["state"] == "TRAVELING"
    assert hub.snapshot()["leds"] is not None and hub.snapshot()["notices"]


def test_nothing_fails_without_a_frame(caplog):
    hub, core, _ = make()
    core.refresh()
    core.on_link("down")
    core.refresh()
    assert "failed" not in caplog.text
