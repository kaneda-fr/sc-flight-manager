"""WP13: the 4.x/5.0 hauling objectives, deliveries listed under their "Collect" line."""
import pytest
from gamelog_fixtures import *  # noqa: F403
from scfm.gamelog import Tracker, parse_line

HUB = "MIC-L1 Shallow Frontier Station"
PQ, PC = "pickup_q", "pickup_c"
TITLE = "Master Rank - Solar Medium Cargo Haul"
OBJECTIVES = [(PQ, f"Collect Quartz from {HUB}."),
              ("dropoff_q_0", "Deliver 0/127 SCU to Everus Harbor."),
              ("dropoff_q_1", "Deliver 0/162 SCU to Baijini Point."),
              (PC, f"Collect Corundum from {HUB}."),
              ("dropoff_c_0", "Deliver 0/15 SCU to Port Tressler."),
              ("dropoff_c_1", "Deliver 0/9 SCU to Seraphim Station.")]


def objective(sec, oid, text):
    return t(sec) + NOTE.format(text=f"New Objective: {text}: ", mid=M1, oid=oid)


def feed(tracker, *lines):
    for line in lines:
        event = parse_line(line)
        assert event is not None, line
        tracker.apply(event)


def nested(title=TITLE, markers=False):
    tr = Tracker()
    feed(tr, accepted(1, M1, title))
    if markers:     # pickups first: the announcement order decides, not the marker order
        feed(tr, *[marker(2, M1, oid) for oid, _ in sorted(OBJECTIVES, reverse=True)])
    else:
        feed(tr, marker(2, M1, PQ))
    feed(tr, *[objective(3 + i / 10, oid, text) for i, (oid, text) in enumerate(OBJECTIVES)])
    return tr


def legs(snap):
    return {leg["id"]: leg for leg in snap["active"][0]["legs"]}


@pytest.mark.parametrize("markers", [False, True])
def test_deliveries_take_the_commodity_of_the_collect_above_them(markers):
    found = legs(nested(markers=markers).snapshot(None))
    assert [(found[o]["commodity"], found[o]["from_pickup"], found[o]["commodity_inferred"])
            for o in ("dropoff_q_0", "dropoff_q_1", "dropoff_c_0", "dropoff_c_1")] == [
        ("Quartz", PQ, True)] * 2 + [("Corundum", PC, True)] * 2
    assert (found[PQ]["place"], found[PQ]["scu_total"], found[PQ]["done"]) == (HUB, None, False)
    assert found[PQ]["loads"] == [{"commodity": "Quartz", "scu": 289, "scu_total": 289}]
    assert found[PC]["loads"] == [{"commodity": "Corundum", "scu": 24, "scu_total": 24}]


def test_pickup_is_done_only_when_the_log_completes_it():
    tr = nested()
    feed(tr, update_objective(8, "dropoff_q_0", "Deliver 27/127 SCU to Everus Harbor."))
    pickup = legs(tr.snapshot(None))[PQ]
    assert pickup["loads"] == [{"commodity": "Quartz", "scu": 262, "scu_total": 289}]
    feed(tr, upserted(9, M1, PQ))
    pickup = legs(tr.snapshot(None))[PQ]
    assert pickup["done"] and pickup["loads"] == [
        {"commodity": "Quartz", "scu": 289, "scu_total": 289}]


def test_station_view_and_drop_off_totals_use_the_attached_commodities():
    snap = nested().snapshot(None)
    hub = next(s for s in snap["stations"] if s["place"] == HUB)
    assert [(p["commodity"], p["scu"]) for p in hub["pickups"]] == [("Quartz", 289), ("Corundum", 24)]
    assert hub["load"] == 313 and snap["pickups_unplaced"] == []
    everus = next(s for s in snap["stations"] if s["place"] == "Everus Harbor")
    assert [(d["commodity"], d["scu"]) for d in everus["deliveries"]] == [("Quartz", 127)]
    assert {i["commodity"] for p in snap["by_dropoff"] for i in p["items"]} == {"Quartz", "Corundum"}


def test_a_collect_line_updated_again_keeps_nothing_it_does_not_say():
    tr = nested()
    feed(tr, update_objective(8, PQ, f"Collect Quartz from {HUB}."))
    assert legs(tr.snapshot(None))[PQ]["scu_done"] is None


@pytest.mark.parametrize("title, size, rank", [
    (TITLE, "Medium", "Master"),
    ("Junior Rank - Direct Solar Medium Cargo Haul", "Medium", "Junior"),
    ("experienced rank - direct solar LARGE cargo haul", "Large", "Experienced"),
    ("Extra Large Cargo Haul", "Extra Large", None),
    ("Small Cargo Haul", "Small", None),
    ("Small Package Delivery", None, None),
    ("Haul A", None, None),
])
def test_contract_size_and_rank_come_from_the_title(title, size, rank):
    tr = Tracker()
    feed(tr, accepted(1, M1, title))
    contract = tr.snapshot(None)["active"][0]
    assert (contract["size"], contract["rank"]) == (size, rank)


def test_tracked_collect_objective_without_a_count():
    tracked = {"contract_id": "x", "title": TITLE, "giver": "Covalex",
               "objective": f"Collect Quartz from {HUB}."}
    contract = Tracker().snapshot(None, tracked=tracked)["active"][0]
    leg = contract["legs"][0]
    assert contract["kind"] == "cargo" and (leg["action"], leg["place"], leg["scu_total"]) == (
        "pickup", HUB, None)
    other = Tracker().snapshot(None, tracked={**tracked, "title": "Courier"})["active"][0]
    assert other["kind"] == "other"
