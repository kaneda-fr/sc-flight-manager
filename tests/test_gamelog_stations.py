"""WP10: missions.stations / missions.pickups_unplaced."""
from gamelog_fixtures import *  # noqa: F403
from scfm.gamelog import Tracker, parse_line

P2 = "pickup_f0f0f0f0-0000-4000-8000-000000000001_1"


def feed(tracker, *lines, where=None):
    for line in lines:
        e = parse_line(line)
        assert e is not None, line
        tracker.apply(e, where=where)


def haul(*extra, pickups=(P1,)):
    tr = Tracker()
    feed(tr, accepted(1, M1, "Haul A"),
         *[marker(2 + i / 10, M1, p) for i, p in enumerate(pickups)],
         leg_note(3, M1, O1, 0, 10, "Waste", "Port One"),
         leg_note(3.1, M1, O2, 0, 5, "Ice", "Port Two"), *extra)
    return tr


def collect(text="Collect 0/15 SCU of Waste from Area18", **kw):
    return {"contract_id": DEF1, "title": "Haul A", "giver": "Acme", "objective": text, **kw}


def pick(commodity, scu, mission=M1, color=0):
    return {"mission_id": mission, "color": color, "commodity": commodity, "scu": scu}


def stations(snap):
    return {s["place"]: s for s in snap["stations"]}


def test_unload_stations_from_undelivered_dropoffs():
    tr = haul(leg_note(4, M1, O1, 4, 10, "Waste", "Port One"), pickups=())
    snap = tr.snapshot(None)
    assert snap["stations"] == [
        {"place": "Port One", "load": None, "unload": 6, "pickups": [],
         "deliveries": [pick("Waste", 6)]},
        {"place": "Port Two", "load": None, "unload": 5, "pickups": [],
         "deliveries": [pick("Ice", 5)]}]
    assert snap["pickups_unplaced"] == []
    feed(tr, upserted(8, M1, O1), upserted(9, M1, O2))
    assert tr.snapshot(None)["stations"] == []


def test_single_pickup_loads_what_each_dropoff_commodity_still_needs():
    tr = haul(leg_note(4, M1, O1, 4, 10, "Waste", "Port One"))
    snap = tr.snapshot(None)
    assert snap["pickups_unplaced"] == [pick("Waste", 6), pick("Ice", 5)]
    assert all(s["pickups"] == [] for s in snap["stations"])


def test_several_pickups_give_unknown_amounts():
    snap = haul(pickups=(P1, P2)).snapshot(None)
    assert snap["pickups_unplaced"] == [pick(None, None)]
    tr = haul(upserted(5, M1, P2), pickups=(P1, P2))      # one left: the amount is known again
    assert tr.snapshot(None)["pickups_unplaced"] == [pick("Waste", 10), pick("Ice", 5)]


def test_unknown_dropoff_tonnage_is_not_summed_and_completed_pickup_is_gone():
    tr = Tracker()
    feed(tr, accepted(1, M1, "Haul A"), marker(2, M1, P1), marker(2.1, M1, O1))
    assert tr.snapshot(None)["pickups_unplaced"] == [pick(None, None)]
    feed(tr, leg_note(3, M1, O2, 0, 5, "Ice", "Port Two"))     # O1 still has no tonnage
    assert tr.snapshot(None)["pickups_unplaced"] == [pick(None, None)]
    feed(tr, upserted(5, M1, P1))
    assert tr.snapshot(None)["pickups_unplaced"] == []


def test_non_cargo_pickup_without_tonnage_is_ignored():
    tr = Tracker()
    feed(tr, accepted(1, M1, "Hunt"), marker(2, M1, P1, gen="Foo_Bar", contract="Bounty_X"))
    snap = tr.snapshot(None)
    assert snap["stations"] == [] and snap["pickups_unplaced"] == []


def test_station_from_tracked_collect_objective():
    snap = haul().snapshot(None, tracked=collect())
    area = stations(snap)["Area18"]
    assert area == {"place": "Area18", "load": 15, "unload": 0,
                    "pickups": [pick("Waste", 10), pick("Ice", 5)], "deliveries": []}
    assert snap["pickups_unplaced"] == [] and snap["stations"][0]["place"] == "Area18"


def test_collect_objective_with_several_pickups_places_one_with_unknown_amount():
    snap = haul(pickups=(P1, P2)).snapshot(None, tracked=collect())
    area = stations(snap)["Area18"]
    assert area["pickups"] == [pick(None, None)] and area["load"] is None
    assert snap["pickups_unplaced"] == [pick(None, None)]
    assert snap["stations"][-1]["place"] == "Area18"      # nothing known to move


def test_telemetry_only_collect_contract_uses_the_objective():
    snap = Tracker().snapshot(None, tracked=collect())
    (s,) = snap["stations"]
    assert s["place"] == "Area18" and s["load"] == 15
    assert s["pickups"] == [pick("Waste", 15, mission=f"telemetry:{DEF1}")]


def test_completed_pickup_records_the_players_place_once():
    tr = haul()
    feed(tr, upserted(5, M1, P1), where="Port Nine")
    feed(tr, upserted(6, M1, P1, tag="ObjectiveComplete"), where="Elsewhere")
    legs = {leg["id"]: leg for leg in tr.snapshot(None)["active"][0]["legs"]}
    assert legs[P1]["place"] == "Port Nine"
    assert legs[O1]["place"] == "Port One"


def test_stations_group_by_normalised_name_and_sort_by_amount_to_move():
    tr = haul()
    feed(tr, accepted(4, M2, "Haul B"), marker(5, M2, "dropoff_other_0", definition="def-2"),
         leg_note(6, M2, "dropoff_other_0", 0, 7, "Waste", "PORT-ONE"))
    snap = tr.snapshot(None, tracked=collect("Collect 0/15 SCU of Waste from port two"))
    assert [s["place"] for s in snap["stations"]] == ["Port Two", "Port One"]
    two, one = snap["stations"]
    assert (two["load"], two["unload"]) == (15, 5)        # 20 to move against 17
    assert one["unload"] == 17
    assert one["deliveries"] == [pick("Waste", 10), pick("Waste", 7, mission=M2, color=1)]
