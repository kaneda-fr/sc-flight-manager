"""What each finished mission paid (from the wallet: the real Game.log never says it), by type."""
from gamelog_fixtures import *  # noqa: F403
from scfm.gamelog import Tracker, parse_line
from scfm.gamelog.payments import EARLY_S, LATE_S

M3 = "33333333-aaaa-4bbb-8ccc-000000000003"


def tracker(*titles):
    tr = Tracker()
    for mission, title in zip((M1, M2, M3), titles):
        tr.apply(parse_line(accepted(1, mission, title)))
    tr.balance(1000, 0)
    return tr


def end(tr, mission, now, how="Complete"):
    tr.apply(parse_line(end_mission(10, mission, how)), now=now)


def one(kind, count, earned, unknown=0):
    return {"type": kind, "count": count, "earned_auec": earned, "unknown": unknown}


def test_a_finished_mission_is_paid_by_the_next_rise_of_the_wallet():
    tr = tracker("COURIER NEEDED: SUPPLY", "Bounty: someone")
    end(tr, M1, 10)
    assert tr.earnings() == {"earned_auec": 0, "types": [one("delivery", 1, 0, 1)]}
    tr.balance(1000, 11), tr.balance(13_500, 12)
    assert tr.earnings() == {"earned_auec": 12_500, "types": [one("delivery", 1, 12_500)]}
    tr.balance(20_000, 13)                                  # a sale: no mission is waiting for it
    assert tr.earnings()["earned_auec"] == 12_500
    assert tr.snapshot()["totals"]["earned_auec"] == 12_500


def test_the_wallet_may_move_just_before_the_line_is_read():
    tr = tracker("COURIER NEEDED")
    tr.balance(1500, 10)
    end(tr, M1, 10 + EARLY_S)
    assert tr.earnings()["earned_auec"] == 500
    tr = tracker("COURIER NEEDED")
    tr.balance(1500, 10)
    end(tr, M1, 10.1 + EARLY_S)
    assert tr.earnings()["types"] == [one("delivery", 1, 0, 1)]


def test_what_is_not_a_payment():
    tr = tracker("COURIER NEEDED")
    end(tr, M1, 10)
    tr.balance(400, 11)                                     # bought something
    tr.balance(None, 12), tr.balance(90_000, 13)            # the link was cut: anything may have happened
    tr.balance(90_100, 10.1 + LATE_S)                       # too late
    assert tr.earnings()["types"] == [one("delivery", 1, 0, 1)]
    tr = tracker("COURIER NEEDED")
    end(tr, M1, 10, "Abandon")
    tr.balance(9000, 11)
    assert tr.earnings() == {"earned_auec": 0, "types": []}


def test_missions_ended_before_the_app_started_count_without_an_amount():
    tr = tracker("COURIER NEEDED")
    end(tr, M1, None)
    tr.balance(9000, 1)
    assert tr.earnings()["types"] == [one("delivery", 1, 0, 1)]


def test_how_the_missions_ended_is_counted():
    tr = tracker("COURIER NEEDED", "Bounty: someone", "Parcel for Levski")
    assert tr.outcomes() == {"complete": 0, "failed": 0, "abandoned": 0}
    end(tr, M1, 10), end(tr, M2, 11, "Fail"), end(tr, M3, None, "Abandon")
    end(tr, M1, 12)                                         # said twice
    end(tr, "99999999-aaaa-4bbb-8ccc-000000000009", 13)     # never accepted here
    assert tr.outcomes() == {"complete": 1, "failed": 1, "abandoned": 1}


def test_a_mission_said_failed_then_abandoned_was_abandoned():
    tr = tracker("COURIER NEEDED")
    tr.apply(parse_line("<2026-12-27T10:00:10.000Z> [Notice] <MissionEnded> Received MissionEnded push message for: "
                        f"mission_id {M1} - mission_state MISSION_STATE_FAILED [Team_GameServices][Missions]"), now=10)
    end(tr, M1, 10, "Abandon")
    assert tr.outcomes() == {"complete": 0, "failed": 0, "abandoned": 1}
    end(tr, M1, 11, "Fail")
    assert tr.outcomes()["abandoned"] == 1


def test_two_endings_two_payments_and_the_best_type_first():
    tr = tracker("COURIER NEEDED", "Bounty: someone", "Parcel for Levski")
    end(tr, M1, 10), end(tr, M2, 10.5)
    tr.balance(1100, 11), tr.balance(6100, 11.5)
    end(tr, M3, 20), tr.balance(6300, 21)
    assert tr.earnings() == {"earned_auec": 5300, "types": [one("bounty", 1, 5000), one("delivery", 2, 300)]}


def test_an_amount_the_log_gives_is_not_counted_twice():
    tr = tracker("COURIER NEEDED", "Bounty: someone")
    end(tr, M1, 10)
    tr.apply(parse_line(award(11, 700)), now=10.2)
    end(tr, M2, 10.3)
    tr.balance(1700, 11)
    assert tr.earnings()["types"] == [one("delivery", 1, 700), one("bounty", 1, 0, 1)]


def test_the_type_comes_from_the_pilot_then_the_title_then_the_contract():
    tr = tracker("Opportunity", "Opportunity", "Welcome to the System")
    tr.apply(parse_line(marker(2, M1, O1, gen="X_CareerBoard", contract="CB_FTL_Courier_1Box", definition="d1")))
    tr.apply(parse_line(marker(2, M2, O2, gen="Covalex_Hauling", contract="ITG_S_HaulCargo__Nyx", definition="d2")))
    for m in (M1, M2, M3):
        end(tr, m, None)
    assert {t["type"] for t in tr.earnings()["types"]} == {"delivery", "cargo", "other"}
    assert {t["type"] for t in tr.earnings({"d1": "rescue"}.get)["types"]} == {"rescue", "cargo", "other"}


def test_the_core_publishes_them():
    from phase_a_schema import frame, make_pool
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    hub, now, none = StatusHub(), [100.0], {"complete": 0, "failed": 0, "abandoned": 0}
    pool = make_pool()
    wallet = lambda uec: frame(pool, {"actor": {"state": {"uec_balance": str(uec)}}})
    core = Core(hub, cargo_table={}, clock=lambda: now[0])
    core.on_link("live")
    assert hub.snapshot()["earnings"] == {"earned_auec": 0, "types": [], "outcomes": none, "reputation": []}
    core.on_frame(wallet(1000))
    core.replay_gamelog(accepted(1, M1, "COURIER NEEDED"))
    core.replay_gamelog(end_mission(10, M1, "Complete"))
    now[0] += 1
    core.on_frame(wallet(4000))
    assert hub.snapshot()["earnings"] == {"earned_auec": 3000, "types": [one("delivery", 1, 3000)],
                                          "outcomes": {**none, "complete": 1}, "reputation": []}
    assert hub.snapshot()["flight_log"]["earned_auec"] == 3000
    core.replay_loop()
    assert hub.snapshot()["earnings"] == {"earned_auec": 0, "types": [], "outcomes": none, "reputation": []}
