"""Time left to finish the tracked delivery (scfm/mission_eta.py)."""
import asyncio

import pytest

from scfm.core import Core
from scfm.mission_eta import AFTER_S, LEG_S, MissionEta, load_eta, save_eta
from scfm.ui.server import StatusHub

TRACKED = {"title": "COURIER NEEDED", "completed": 1, "total": 2}


def missions(*done, title="COURIER NEEDED", mid="m1", actions=("pickup", "dropoff", "dropoff")):
    return {"active": [{"id": mid, "title": title,
                        "legs": [{"action": a, "done": d} for a, d in zip(actions, done)]}]}


def quantum(state="IDLE", eta=None):
    return {"status": "live", "state": state, "eta_seconds": eta}


def minutes(eta):
    status = eta.status()
    return None if status is None else (status["minutes"], status["source"])


def up(seconds):
    return -(-int(seconds) // 60)


def test_before_the_jump_it_is_a_usual_leg_less_the_time_already_spent():
    eta = MissionEta()
    eta.observe(missions(True, False), TRACKED, quantum(), 100, True)
    assert minutes(eta) == (up(LEG_S), "usual")
    eta.observe(missions(True, False), TRACKED, quantum(), 100 + 300, True)
    assert minutes(eta) == (up(LEG_S - 300), "usual")
    eta.observe(missions(True, False), TRACKED, quantum(), 100 + 9 * LEG_S, True)     # late: never less than what is left
    assert minutes(eta)[0] > up(AFTER_S)


def test_in_a_jump_it_is_the_games_own_time_then_the_way_down():
    eta = MissionEta()
    eta.observe(missions(True, False), TRACKED, quantum("TRAVELING", 83.3), 100, True)
    assert minutes(eta) == (up(83.3 + AFTER_S), "jump")
    eta.observe(missions(True, False), TRACKED, quantum("COOLDOWN"), 190, True)
    assert minutes(eta) == (up(AFTER_S), "approach")
    eta.observe(missions(True, False), TRACKED, quantum(), 190 + 60, True)
    assert minutes(eta) == (up(AFTER_S - 60), "approach")
    eta.observe(missions(True, False), TRACKED, quantum(), 190 + 9 * AFTER_S, True)
    assert minutes(eta) == (1, "approach")


def test_a_frame_of_the_jump_without_its_time_changes_nothing():
    eta = MissionEta()
    eta.observe(missions(True, False), TRACKED, quantum("TRAVELING", 60), 100, True)
    before = eta.status()
    eta.observe(missions(True, False), TRACKED, quantum("TRAVELING", None), 101, True)
    assert before and eta.status() == before


def test_each_further_objective_adds_a_usual_leg():
    eta = MissionEta()
    eta.observe(missions(True, False, False), TRACKED, quantum("TRAVELING", 60), 100, True)
    assert minutes(eta) == (up(60 + AFTER_S + LEG_S), "jump")


@pytest.mark.parametrize("block, tracked", [
    (missions(True, True), TRACKED), (missions(True, False), None), ({"active": []}, TRACKED), (None, TRACKED),
    (missions(True, False, title="BOUNTY"), TRACKED), (missions(), TRACKED),
    (missions(False, False, actions=("pickup", None)), TRACKED)])
def test_nothing_is_said_when_it_cannot_be_known(block, tracked):
    eta = MissionEta()
    eta.observe(block, tracked, quantum(), 100, True)
    assert eta.status() is None


def test_among_contracts_of_one_title_the_one_as_far_along_is_taken():
    block = {"active": missions(False, False, mid="other")["active"] + missions(True, False)["active"]}
    eta = MissionEta()
    eta.observe(block, TRACKED, quantum(), 100, True)
    assert eta.status()["mission_id"] == "m1"


def fly(eta, start, leg, after, live=True, end="complete", seen_accepted=True):
    """Accept, load after 90 s, deliver `leg` seconds later, `after` seconds from the end of the jump."""
    if seen_accepted:
        eta.observe({"active": []}, None, quantum(), start - 1, live)
    eta.observe(missions(False, False), {**TRACKED, "completed": 0}, quantum(), start, live)
    eta.observe(missions(True, False), TRACKED, quantum(), start + 90, live)
    eta.observe(missions(True, False), TRACKED, quantum("TRAVELING", 60), start + 100, live)
    eta.observe(missions(True, False), TRACKED, quantum(), start + 90 + leg - after, live)
    over = {"active": [], "ended": [{"id": "m1", "status": end}]}       # the last objective and the end come together
    return eta.observe(over, None, quantum(), start + 90 + leg, live)


def test_it_learns_from_the_players_own_deliveries(tmp_path):
    eta, path = MissionEta(), tmp_path / "sub" / "eta.json"
    assert fly(eta, 1000, leg=600, after=200)
    eta.reset()
    eta.observe(missions(True, False, mid="m2"), TRACKED, quantum("TRAVELING", 0), 5000, True)
    assert minutes(eta) == (up(200), "jump")
    asyncio.run(save_eta(eta, path))
    again = MissionEta()
    asyncio.run(load_eta(again, path))
    again.observe(missions(True, False), TRACKED, quantum(), 0, True)
    assert minutes(again) == (up(.3 * 600 + .7 * 90), "usual")          # loading, then the delivery
    path.write_text('{"leg": [-5, 1], "after": "x"}')
    bad = MissionEta()
    asyncio.run(load_eta(bad, path))
    bad.observe(missions(True, False), TRACKED, quantum(), 0, True)
    assert minutes(bad) == (up(LEG_S), "usual")


def test_what_is_not_a_clean_delivery_teaches_nothing():
    def after_learned(**kw):
        eta = MissionEta()
        fly(eta, 1000, **{"leg": 600, "after": 200, **kw})
        return "after" in eta.to_json()
    assert after_learned()
    assert not after_learned(end="abandoned")
    assert not after_learned(live=False)                    # read from an old log
    assert not after_learned(leg=20000, after=19000)        # left alone for hours


def test_an_objective_already_begun_when_the_app_starts_teaches_nothing():
    eta = MissionEta()
    eta.observe(missions(False, False), TRACKED, quantum(), 1000, True)
    assert not eta.observe(missions(True, False), TRACKED, quantum(), 1300, True)
    assert eta.to_json() == {}


def test_the_core_publishes_it_from_the_log_and_the_tracked_contract(tmp_path):
    async def run():
        hub, path = StatusHub(), tmp_path / "eta.json"
        core = Core(hub, cargo_table={}, eta_path=path)
        assert hub.snapshot().get("mission_eta") is None
        core._missions_published = missions(True, False)
        core._log_caught_up = True
        core._publish_eta({"title": "COURIER NEEDED", "completed": 1}, quantum("TRAVELING", 60), 10)
        assert hub.snapshot()["mission_eta"]["source"] == "jump"
        core._publish_eta(None, quantum(), 11)
        assert hub.snapshot()["mission_eta"] is None
        await core.shutdown()
    asyncio.run(run())


def test_an_objective_done_before_a_reconnection_is_not_counted_again():
    """The new log lists the contract afresh, nothing done; the game's own count still knows."""
    eta = MissionEta()
    eta.observe(missions(False, False), TRACKED, quantum("TRAVELING", 60), 100, True)
    assert minutes(eta) == (up(60 + AFTER_S), "jump")
    eta = MissionEta()                                              # two alike: which one is it?
    both = missions(False, False)
    both["active"] += missions(False, False, mid="m2")["active"]
    eta.observe(both, TRACKED, quantum("TRAVELING", 60), 100, True)
    assert minutes(eta) == (up(60 + AFTER_S + LEG_S), "jump")
