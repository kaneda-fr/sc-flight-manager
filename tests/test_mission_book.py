"""Every mission seen, kept until its end or the CLEAR button, over game and app restarts."""
import asyncio

import pytest
from gamelog_fixtures import *  # noqa: F403
from test_core_missions import make, poll

from scfm.gamelog import Tracker, parse_line
from scfm.mission_book import KEEP, MissionBook, load_missions, save_missions

M3 = "33333333-aaaa-4bbb-8ccc-000000000003"


def note(sec, mid, oid, text):
    return leg_note(sec, mid, oid, 0, 10, "X", "Y").replace("Deliver 0/10 SCU of X to Y", text)


def log(*lines):
    tr = Tracker()
    for line in lines:
        tr.apply(parse_line(line))
    return tr


def see(book, tr, tracked=None):
    return book.observe(tr.open_missions(), tr.ended_missions(), tracked)


def titles(book):
    return [r["title"] for r in book.status()]


HAUL_A = (accepted(1, M1, "Haul A"), marker(2, M1, O1), leg_note(3, M1, O1, 0, 10, "Waste", "Port One"))


def test_a_mission_stays_after_the_game_restarts_until_its_end_is_written():
    book = MissionBook()
    assert see(book, log(*HAUL_A, accepted(4, M2, "Bounty")))
    assert titles(book) == ["Haul A", "Bounty"] and all(r["current"] for r in book.status())
    see(book, Tracker())                                    # a new Game.log
    assert titles(book) == ["Haul A", "Bounty"] and not any(r["current"] for r in book.status())
    assert see(book, log(end_mission(9, M1)))               # its acceptance is not in this log
    assert titles(book) == ["Bounty"]
    see(book, log(accepted(1, M2, "Bounty"), end_mission(9, M2, "Abandon")))
    assert titles(book) == []


def test_a_row_says_what_is_next():
    book = MissionBook()
    see(book, log(*HAUL_A))
    row, = book.status()
    assert row["next"] == "Deliver Waste to Port One" and (row["done"], row["total"]) == (0, 1)
    assert row["accepted_at"] and not row["tracked"]


def test_the_same_contract_listed_under_another_id_is_not_doubled():
    book = MissionBook()
    twice = [line.replace(M1, M2).replace(O1, O2) for line in HAUL_A]
    see(book, log(*HAUL_A, *twice))
    assert len(titles(book)) == 2                           # two contracts alike
    see(book, Tracker())
    again = log(*[line.replace(M1, M3) for line in HAUL_A])
    see(book, again), see(book, again)
    assert [r["current"] for r in book.status()].count(True) == 1 and len(titles(book)) == 2
    see(book, log(*[line.replace(M1, M3) for line in HAUL_A], end_mission(9, M3)))
    assert len(titles(book)) == 1


def test_clear_one_or_all_but_the_tracked_one():
    book, tr = MissionBook(), log(*HAUL_A, accepted(4, M2, "Bounty"), accepted(5, M3, "Courier"))
    tracked = {"contract_id": None, "title": "Courier", "giver": None, "objective": "Go", "completed": 0, "total": 2}
    see(book, tr, tracked)
    assert [r["title"] for r in book.status() if r["tracked"]] == ["Courier"]
    assert book.clear(M1) and not book.clear("unknown")
    see(book, tr, tracked)
    assert titles(book) == ["Bounty", "Courier"]            # still in the log, but cleared
    assert book.clear(None)
    see(book, tr, tracked)
    assert titles(book) == ["Courier"]


def test_a_cleared_mission_comes_back_when_the_game_tracks_it():
    book, tr = MissionBook(), log(*HAUL_A)
    see(book, tr)
    assert book.clear(M1)
    see(book, tr)
    assert titles(book) == []
    see(book, tr, {"contract_id": None, "title": "Haul A", "objective": "Go"})
    assert titles(book) == ["Haul A"] and not book.clear(M1)      # tracked: it would only come back


def test_the_objectives_of_a_twin_may_come_after_its_acceptance():
    book = MissionBook()
    see(book, log(*HAUL_A))
    see(book, Tracker())
    lines = [line.replace(M1, M3) for line in HAUL_A]
    see(book, log(lines[0]))
    see(book, log(*lines))
    assert [r["id"] for r in book.status()] == [M3]


def test_a_tracked_contract_the_log_does_not_give():
    book = MissionBook()
    tracked = {"contract_id": "d1", "title": "Story", "giver": "Someone", "objective": "Talk", "completed": 1, "total": 3}
    see(book, Tracker(), tracked)
    row, = book.status()
    assert (row["next"], row["done"], row["total"], row["tracked"]) == ("Talk", 1, 3, True)
    see(book, Tracker())
    assert titles(book) == ["Story"]                        # not tracked any more: kept
    see(book, log(accepted(1, M1, "Story")), tracked)
    assert [r["id"] for r in book.status()] == [M1]
    see(book, log(accepted(1, M1, "Story"), end_mission(2, M1)), tracked)       # the telemetry is late
    assert titles(book) == []


def test_it_is_saved_and_bad_files_are_ignored(tmp_path):
    path, book = tmp_path / "x" / "open.json", MissionBook()
    see(book, log(*HAUL_A, accepted(4, M2, "Bounty")))
    book.clear(M2)
    asyncio.run(save_missions(book, path))
    again = MissionBook()
    asyncio.run(load_missions(again, path))
    see(again, log(accepted(4, M2, "Bounty")))
    assert titles(again) == ["Haul A"]
    for bad in ("{", "[]", '{"missions": [3, {"id": 1}], "gone": 4}'):
        path.write_text(bad)
        fresh = MissionBook()
        asyncio.run(load_missions(fresh, path))
        assert fresh.status() == []


def test_the_oldest_make_room():
    book = MissionBook()
    see(book, log(*[accepted(n % 60, f"{n:08d}-aaaa-4bbb-8ccc-000000000001", f"T{n}") for n in range(KEEP + 3)]))
    assert len(titles(book)) == KEEP and titles(book)[0] == "T3"


def test_the_core_keeps_them_over_a_restart(tmp_path):
    hub, core, exe, channel, _ = make(tmp_path)
    core._book_path = tmp_path / "open.json"
    core._exe = exe
    (channel / "Game.log").write_text("\n".join(HAUL_A) + "\n")
    poll(core), poll(core)
    assert [r["title"] for r in hub.snapshot()["open_missions"]] == ["Haul A"]
    (channel / "Game.log").write_text("<2026-12-27T20:00:00.000Z> Log started\n")
    poll(core), poll(core)
    assert hub.snapshot()["missions"]["active"] == []
    assert [r["title"] for r in hub.snapshot()["open_missions"]] == ["Haul A"]
    assert asyncio.run(core.clear_missions(M1)) == {"cleared": True}
    assert hub.snapshot()["open_missions"] == []


@pytest.mark.parametrize("body, code", [({"id": "a"}, 200), ({"id": None}, 200), ({}, 400), ({"id": 3}, 400)])
def test_the_clear_endpoint(body, code):
    from test_ui_server import post_json, post_to
    seen = []

    async def clear(mission_id):
        seen.append(mission_id)
        return {"cleared": True}
    assert post_json("/api/missions/clear", body, on_missions_clear=clear)[0] == code
    assert seen == ([body["id"]] if code == 200 else [])
    assert post_to("/api/missions/clear", {"id": None}, headers={"Origin": "http://evil.example"}, on_missions_clear=clear) == 403


def talk(sec, mid, oid, text):
    return t(sec) + NOTE.format(text=f"New Objective: {text}: ", mid=mid, oid=oid)


def test_the_objective_the_game_writes_is_what_comes_next():
    book = MissionBook()
    lines = [accepted(1, M1, "Welcome"), talk(2, M1, "436d0251", "Talk To Battaglia In Levski")]
    see(book, log(*lines))
    row, = book.status()
    assert (row["next"], row["done"], row["total"]) == ("Talk To Battaglia In Levski", 0, 0)
    # the real log ends a hidden phase, not this objective: no count, and the last one said counts
    lines += [upserted(3, M1, "phase_1"), talk(4, M1, "fde10e56", "Go to Glaciem Ring")]
    see(book, log(*lines))
    row, = book.status()
    assert (row["next"], row["done"], row["total"]) == ("Go to Glaciem Ring", 0, 0)
    see(book, Tracker())
    assert book.status()[0]["next"] == "Go to Glaciem Ring"


def test_objectives_without_words_are_not_counted_nor_shown():
    book = MissionBook()
    see(book, log(accepted(1, M1, "Courier"), marker(2, M1, "dropoff_9_0")))
    row, = book.status()
    assert (row["next"], row["total"]) == (None, 0)


FOOD = "Carryable_2H_FL_05x05x05_Commodity_food_nonperishable_a_1034701506272"
CHIPS = "Carryable_2H_FL_05x05x05_Commodity_consumer_goods_HLX99Processors_1034701506273"


def item(sec, mid, thing, pickup, dropoff):
    return (t(sec) + f"[Notice] <SMarkerHandler_Hauling::OnItemRegistered> Mission Item {thing} "
            f"({thing.rsplit('_', 1)[1]}) registered with mission id {mid}, phase id {M3}, "
            f"pickup objective id {pickup}, drop off objective id {dropoff} [Team_MissionFeatures][Missions]")


def two_parcels(mid, title="Courier"):
    return [accepted(1, mid, title), item(2, mid, CHIPS, "", "dropoff_1_1"), item(2, mid, CHIPS, "pickup_1_1", "dropoff_1_1"),
            item(2, mid, FOOD, "pickup_1_0", "dropoff_1_0"), item(3, mid, FOOD, "pickup_1_0", "dropoff_1_0")]


def tracked_as(title, objective=None, total=None):
    return {"contract_id": None, "title": title, "objective": objective, "completed": 0, "total": total}


def test_each_parcel_has_its_pickup_and_its_drop_off():
    book, lines = MissionBook(), two_parcels(M1)
    see(book, log(*lines))
    row, = book.status()
    assert [p["name"] for p in row["parcels"]] == ["HLX99 Processors", "Food nonperishable"]
    assert (row["next"], row["done"], row["total"]) == ("Collect HLX99 Processors", 0, 4)
    lines += [upserted(4, M1, "pickup_1_1"), upserted(5, M1, "pickup_1_0"), upserted(6, M1, "dropoff_1_0")]
    see(book, log(*lines))
    row, = book.status()
    assert [(p["picked"], p["dropped"], p["count"]) for p in row["parcels"]] == [(True, False, 1), (True, True, 1)]
    assert (row["next"], row["done"], row["total"]) == ("Deliver HLX99 Processors", 3, 4)


def test_a_parcel_takes_the_words_and_places_the_game_wrote():
    book = MissionBook()
    see(book, log(accepted(1, M1, "Courier"), talk(1, M1, "pickup_1_0", "Collect Food Supplies From Levski"),
                  talk(1, M1, "dropoff_1_0", "Deliver Food Supplies To Devera's Square"),
                  item(2, M1, FOOD, "pickup_1_0", "dropoff_1_0")))
    assert book.status()[0]["parcels"] == [{"name": "Food Supplies", "count": 1, "from": "Levski", "to": "Devera's Square",
                                            "picked": False, "dropped": False}]


def test_like_parcels_of_one_stop_are_counted_together():
    book = MissionBook()
    see(book, log(accepted(1, M1, "Courier"), *[item(2, M1, FOOD[:-1] + n, "pickup_1_0", "dropoff_1_0") for n in "123"]))
    row, = book.status()
    assert [p["count"] for p in row["parcels"]] == [3] and row["total"] == 2


def test_the_parcels_of_a_look_alike_are_never_shown_as_the_tracked_ones():
    book = MissionBook()
    tr = log(*two_parcels(M1), accepted(7, M2, "Courier"), item(8, M2, FOOD[:-1] + "9", "pickup_1_0", "dropoff_1_0"))
    def shown():
        return [(r["id"], r["parcels"]) for r in book.status() if r["tracked"]][0]
    see(book, tr, tracked_as("Courier", "Go", 2))
    assert shown()[0] == M2 and len(shown()[1]) == 1         # two objectives: the one with one parcel
    see(book, tr, tracked_as("Courier", "Deliver HLX99 Processors To Levski", None))
    assert shown()[0] == M1
    see(book, tr, tracked_as("Courier", "Go", None))
    assert shown()[1] == []                                  # either of the two


def test_the_parcels_are_saved(tmp_path):
    book, again, path = MissionBook(), MissionBook(), tmp_path / "open.json"
    see(book, log(*two_parcels(M1), upserted(4, M1, "pickup_1_1")))
    asyncio.run(save_missions(book, path))
    assert "1034701506272" not in path.read_text()
    asyncio.run(load_missions(again, path))
    see(again, Tracker())
    assert again.status()[0]["parcels"] == book.status()[0]["parcels"]


def test_a_kept_mission_tracked_after_a_relaunch_is_not_listed_twice():
    book = MissionBook()
    see(book, log(*two_parcels(M1), accepted(7, M2, "Bounty")))
    see(book, Tracker(), tracked_as("Courier", "Deliver HLX99 Processors To Levski", 4))
    assert [(r["id"], r["tracked"], r["current"], len(r["parcels"])) for r in book.status()] == [(M1, True, True, 2), (M2, False, False, 0)]
    assert book.clear(None) and titles(book) == ["Courier"]


def courier(mid, title, thing, src, dst, sec=1):
    n = mid[0]
    return [accepted(sec, mid, title), talk(sec, mid, f"pickup_{n}_0", f"Collect Food Supplies From {src}"),
            talk(sec, mid, f"dropoff_{n}_0", f"Deliver Food Supplies To {dst}"),
            item(sec, mid, FOOD[:-1] + thing, f"pickup_{n}_0", f"dropoff_{n}_0")]


def shared(book):
    return {r["title"]: r["shared"] for r in book.status()}


def test_other_missions_with_a_pickup_or_drop_off_of_the_tracked_one_are_flagged():
    book = MissionBook()
    lines = [*courier(M1, "Now", "1", "Levski", "Devera's Square"), *courier(M2, "Same start", "2", "levski", "Elsewhere"),
             *courier(M3, "Same end", "3", "Nowhere", "Devera's Square")]
    see(book, log(*lines), tracked_as("Now"))
    none = {"pickup": [], "dropoff": []}
    assert shared(book) == {"Now": none, "Same start": {"pickup": ["Levski"], "dropoff": []},
                            "Same end": {"pickup": [], "dropoff": ["Devera's Square"]}}
    see(book, log(*lines, upserted(5, M2, "pickup_2_0")), tracked_as("Now"))
    assert shared(book)["Same start"] == none                # nothing left to do there
    # the tracked parcel is on board: that place is done with, for the others too
    lines += [upserted(5, M1, "pickup_1_0")]
    see(book, log(*lines), tracked_as("Now"))
    assert shared(book)["Same start"] == none and shared(book)["Same end"]["dropoff"] == ["Devera's Square"]
    see(book, log(*lines, upserted(6, M1, "dropoff_1_0")), tracked_as("Now"))
    assert shared(book)["Same start"] == shared(book)["Same end"] == none
    see(book, log(*lines))
    assert shared(book)["Same end"] == none                  # nothing tracked


def test_a_place_the_game_did_not_write_flags_nothing():
    book = MissionBook()
    see(book, log(*two_parcels(M1, "Now"), *two_parcels(M2, "Other")), tracked_as("Now"))
    assert shared(book)["Other"] == {"pickup": [], "dropoff": []}


def test_two_parts_of_one_hub_are_the_same_place():
    book = MissionBook()
    see(book, log(accepted(1, M1, "A"), marker(2, M1, O1), leg_note(3, M1, O1, 0, 10, "Waste", "Site Core"),
                  accepted(4, M2, "B"), marker(5, M2, O2), leg_note(6, M2, O2, 0, 10, "Iron", "Site Store")),
        {"contract_id": M1, "title": "A", "giver": None, "objective": None, "completed": 0, "total": 1})
    shared = lambda: next(r["shared"]["dropoff"] for r in book.status() if r["title"] == "B")
    assert shared() == []
    book.hubs = {"Site Store": "Site Core"}
    assert shared() == ["Site Core"]
