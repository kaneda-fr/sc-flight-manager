"""WP7: Core reads <channel>/Game.log and publishes the `missions` hub key."""
import asyncio
from types import SimpleNamespace

from gamelog_fixtures import *  # noqa: F403
from phase_a_schema import frame, make_pool
from scfm.core import Core
from scfm.ui.server import StatusHub

POOL = make_pool()
TABLE = {"DRAK_Cutlass_Black": 46}
HAUL = [accepted(1, M1, "Haul A"), marker(2, M1, O1), leg_note(3, M1, O1, 0, 10, "Waste", "Port One")]


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def make(tmp_path):
    exe = tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"
    exe.parent.mkdir(parents=True)
    hub, clock = StatusHub(), Clock()
    core = Core(hub, cargo_table=TABLE, clock=clock)
    core.on_link("live")
    return hub, core, exe, tmp_path / "LIVE", clock


def report(exe):
    return SimpleNamespace(exe=exe, unsupported=set(), telemetry_ok=False, fingerprint=None)


def poll(core):
    asyncio.run(core.poll_missions())


def travel(state="TRAVELING", **fields):
    return frame(POOL, {"vehicle": {"state": {"quantum_travel": {
        "state": "QUANTUM_TRAVEL_STATE_" + state, **fields}}}})


def started(tmp_path, lines=HAUL):
    hub, core, exe, root, clock = make(tmp_path)
    asyncio.run(core.on_report(report(exe)))
    core.on_link("live")
    (root / "Game.log").write_text("\n".join(lines) + "\n")
    poll(core)
    return hub, core, root, clock


def test_no_game_then_not_found_then_ok(tmp_path):
    hub, core, exe, root, _ = make(tmp_path)
    assert hub.snapshot()["missions"]["status"] == "no_game"
    asyncio.run(core.on_report(report(exe)))
    poll(core)
    assert hub.snapshot()["missions"]["status"] == "not_found"
    (root / "GAME.LOG").write_text("\n".join(HAUL) + "\n")
    poll(core)
    m = hub.snapshot()["missions"]
    assert m["status"] == "ok" and m["totals"]["scu_remaining"] == 10 and m["capacity"] is None


def test_publishes_only_on_change(tmp_path):
    hub, core, root, _ = started(tmp_path)
    q = hub.subscribe()
    q.get_nowait()
    poll(core)
    assert q.empty()
    with open(root / "Game.log", "a") as f:
        f.write(accepted(2, M2, "B") + "\n")
    poll(core)
    assert not q.empty() and len(hub.snapshot()["missions"]["active"]) == 2


def test_capacity_follows_the_ship_and_cargo(tmp_path):
    hub, core, root, _ = started(tmp_path)
    assert hub.snapshot()["missions"]["capacity"] is None
    core.on_frame(frame(POOL, {"vehicle": {"state": {"class_name": "DRAK_Cutlass_Black",
                                                     "name": "Cutlass"}}}))
    cap = hub.snapshot()["missions"]["capacity"]
    assert cap["capacity_scu"] == 46 and cap["free_scu"] == 36 and cap["over"] is False
    assert hub.snapshot()["missions"]["active"][0]["legs"][0]["share"] == round(10 / 46, 4)
    asyncio.run(core.cargo_op("set_capacity", 8))
    cap = hub.snapshot()["missions"]["capacity"]
    assert cap["capacity_scu"] == 8 and cap["free_scu"] == -2 and cap["over"] is True


def test_truncated_log_resets_the_tracker(tmp_path):
    hub, core, root, _ = started(tmp_path, [accepted(1, M1, "Old"), accepted(2, M2, "Other")])
    assert len(hub.snapshot()["missions"]["active"]) == 2
    (root / "Game.log").write_text(accepted(1, M1, "New") + "\n")
    poll(core)
    assert [m["title"] for m in hub.snapshot()["missions"]["active"]] == ["New"]


def test_log_disappearing_gives_not_found(tmp_path):
    hub, core, root, _ = started(tmp_path)
    (root / "Game.log").unlink()
    poll(core)
    m = hub.snapshot()["missions"]
    assert m["status"] == "not_found" and m["active"] == []


def test_destination_follows_quantum_and_is_kept_15_minutes(tmp_path):
    hub, core, root, clock = started(tmp_path)
    assert hub.snapshot()["missions"]["destination"] is None
    core.on_frame(travel(destination={"display_name": "Port One"}))
    d = hub.snapshot()["missions"]["destination"]
    assert d["name"] == "Port One" and d["scu"] == 10 and d["items"][0]["color"] == 0
    core.on_frame(travel("COOLDOWN"))                    # arrived: the quantum block clears
    clock.now = 800
    core.refresh()
    assert hub.snapshot()["missions"]["destination"]["scu"] == 10
    clock.now = 1000                                     # > 15 min after the last sighting
    core.refresh()
    assert hub.snapshot()["missions"]["destination"] is None
    core.on_frame(travel(destination={"display_name": "Port One"}))
    core.on_frame(travel(destination={"display_name": "Elsewhere"}))   # another one replaces it
    assert hub.snapshot()["missions"]["destination"] is None


def test_reset_clears_and_does_not_replay_the_log(tmp_path):
    hub, core, root, _ = started(tmp_path)
    core.on_frame(travel(destination={"display_name": "Port One"}))
    result = asyncio.run(core.reset_missions())
    assert result["active"] == [] and result["destination"] is None
    assert hub.snapshot()["missions"] == result
    poll(core)
    assert hub.snapshot()["missions"]["active"] == []          # old lines are not replayed
    with open(root / "Game.log", "a") as f:
        f.write(leg_note(9, M1, O1, 4, 10, "Waste", "Port One") + "\n")
    poll(core)
    (c,) = hub.snapshot()["missions"]["active"]                # re-tracked by a later line
    assert c["id"] == M1 and c["scu_remaining"] == 6


def test_tracked_contract_from_telemetry_fills_in_after_reset(tmp_path):
    hub, core, root, _ = started(tmp_path)
    asyncio.run(core.reset_missions())
    core.on_frame(frame(POOL, {"actor": {"state": {"tracked_contract": {"revision": 1, "details": {
        "title": "Haul A", "contract_id": DEF1,
        "current_objective": {"text": "Deliver 1/9 SCU of Waste to Port Two"}}}}}}))
    (c,) = hub.snapshot()["missions"]["active"]
    assert c["source"] == "telemetry" and c["scu_remaining"] == 8 and c["legs"][0]["place"] == "Port Two"
    with open(root / "Game.log", "a") as f:                    # the log then gives the same contract
        f.write("\n".join([marker(9, M1, O1), leg_note(9.1, M1, O1, 1, 9, "Waste", "Port Two")]) + "\n")
    poll(core)
    (c,) = hub.snapshot()["missions"]["active"]
    assert c["source"] == "log" and c["id"] == M1


# ---- WP10: where a pickup was done ----

def at(place):
    return frame(POOL, {"actor": {"state": {"location": {"hierarchy": [
        {"display_name": "Stanton"}, {"display_name": place}]}}}})


PICKUP = [accepted(1, M1, "Haul A"), marker(2, M1, P1),
          leg_note(3, M1, O1, 0, 10, "Waste", "Port One")]


def pickup_place(hub):
    legs = hub.snapshot()["missions"]["active"][0]["legs"]
    return next(leg["place"] for leg in legs if leg["id"] == P1)


def append(root, *lines):
    with open(root / "Game.log", "a") as f:
        f.write("\n".join(lines) + "\n")


def test_pickup_completed_live_records_the_innermost_location(tmp_path):
    hub, core, root, _ = started(tmp_path, PICKUP)
    core.on_frame(at("Port Nine"))
    append(root, upserted(5, M1, P1))
    poll(core)
    assert pickup_place(hub) == "Port Nine"


def test_pickup_completed_in_the_backlog_gets_no_location(tmp_path):
    hub, core, exe, root, _ = make(tmp_path)
    asyncio.run(core.on_report(report(exe)))
    core.on_link("live")
    core.on_frame(at("Port Nine"))
    (root / "Game.log").write_text("\n".join(PICKUP + [upserted(5, M1, P1)]) + "\n")
    poll(core)
    assert pickup_place(hub) is None


def test_replayed_pickup_records_the_location(tmp_path):
    hub, core, _, _, _ = make(tmp_path)
    core.on_frame(at("Port Nine"))
    for line in PICKUP + [upserted(5, M1, P1)]:
        core.replay_gamelog(line)
    assert pickup_place(hub) == "Port Nine"
