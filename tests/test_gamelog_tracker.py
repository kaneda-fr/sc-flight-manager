from gamelog_fixtures import *  # noqa: F403
from scfm.gamelog import Tracker, parse_line


def feed(tracker, *lines):
    for line in lines:
        e = parse_line(line)
        assert e is not None, line
        tracker.apply(e)


def two_contracts():
    tr = Tracker()
    feed(tr, accepted(1, M1, "Haul A"), marker(2, M1, O1), marker(2.1, M1, P1),
         leg_note(3, M1, O1, 0, 10, "Waste", "Port One"),
         leg_note(3.1, M1, O2, 0, 5, "Ice", "Port Two"),
         accepted(4, M2, "Haul B"), marker(5, M2, "dropoff_other_0", gen="Zed_Hauling", definition="def-2"),
         leg_note(6, M2, "dropoff_other_0", 0, 7, "Waste", "Port One"))
    return tr


def test_multi_contract_totals_and_by_dropoff():
    snap = two_contracts().snapshot(None)
    assert snap["status"] == "ok"
    assert snap["totals"] == {"contracts": 2, "scu_total": 22, "scu_done": 0,
                              "scu_remaining": 22, "earned_auec": 0}
    a, b = snap["active"]
    assert (a["title"], a["giver"], a["kind"], a["scu_total"], a["source"]) == (
        "Haul A", "Acme", "cargo", 15, "log")
    assert b["giver"] == "Zed" and a["accepted_at"] == "2026-01-01T10:00:01.000Z"
    assert [leg["action"] for leg in a["legs"]] == ["dropoff", "pickup", "dropoff"]
    one, two = snap["by_dropoff"]
    assert one == {"place": "Port One", "scu": 17,
                   "items": [{"commodity": "Waste", "scu": 17, "missions": 2}]}
    assert two["place"] == "Port Two"
    assert snap["capacity"] is None and snap["destination"] is None


def test_capacity_free_over_and_null():
    tr = two_contracts()
    cap = {"class_name": "X", "ship_name": "Ex", "capacity_scu": 46}
    assert tr.snapshot(cap)["capacity"] == {"class_name": "X", "ship_name": "Ex",
                                            "capacity_scu": 46, "free_scu": 24, "over": False}
    small = tr.snapshot({**cap, "capacity_scu": 10})["capacity"]
    assert small["free_scu"] == -12 and small["over"] is True
    assert tr.snapshot({**cap, "capacity_scu": None})["capacity"] is None


def test_leg_color_is_the_contract_index_and_share_is_remaining_over_capacity():
    tr = two_contracts()
    feed(tr, leg_note(7, M1, O1, 5, 10, "Waste", "Port One"))
    snap = tr.snapshot({"class_name": "X", "ship_name": "E", "capacity_scu": 50})
    a, b = snap["active"]
    assert {leg["color"] for leg in a["legs"]} == {0} and {leg["color"] for leg in b["legs"]} == {1}
    shares = {leg["id"]: leg["share"] for leg in a["legs"]}
    assert shares[O1] == 0.1 and shares[O2] == 0.1 and shares[P1] is None
    assert b["legs"][0]["share"] == 0.14
    assert all(leg["share"] is None for leg in tr.snapshot(None)["active"][0]["legs"])


def test_partial_delivery_updates_by_objective_id():
    tr = two_contracts()
    feed(tr, leg_note(7, M1, O1, 4, 10, "Waste", "Port One"))
    snap = tr.snapshot(None)
    leg = snap["active"][0]["legs"][0]
    assert (leg["scu_done"], leg["scu_total"], leg["done"]) == (4, 10, False)
    assert snap["active"][0]["scu_remaining"] == 11 and snap["totals"]["scu_done"] == 4
    assert len(snap["active"][0]["legs"]) == 3


def test_update_active_objective_finds_its_mission():
    tr = two_contracts()
    feed(tr, update_objective(9, O1, "Deliver 6/10 SCU of Waste to Port One"))
    assert tr.snapshot(None)["active"][0]["legs"][0]["scu_done"] == 6


def test_completed_objective_marks_leg_done():
    tr = two_contracts()
    feed(tr, upserted(8, M1, O1), upserted(8.1, M1, P1, tag="ObjectiveComplete"))
    snap = tr.snapshot(None)
    legs = {leg["id"]: leg for leg in snap["active"][0]["legs"]}
    assert legs[O1]["done"] and legs[O1]["scu_done"] == 10 and legs[P1]["done"]
    assert snap["totals"]["scu_remaining"] == 12


def test_abandon_complete_and_reward():
    tr = two_contracts()
    feed(tr, end_mission(10, M1, "Abandon"), end_mission(20, M2, "Complete"),
         mission_ended(20.0, M2), award(21))
    snap = tr.snapshot(None)
    assert snap["active"] == [] and snap["by_dropoff"] == []
    first, second = snap["ended"]
    assert (first["id"], first["status"], first["reward_auec"]) == (M2, "complete", 1000)
    assert (second["status"], second["reward_auec"], second["giver"]) == ("abandoned", None, "Acme")
    assert snap["totals"]["earned_auec"] == 1000


def test_reward_window():
    tr = two_contracts()
    feed(tr, end_mission(10, M1), award(15), award(16))
    assert tr.snapshot(None)["ended"][0]["reward_auec"] == 1000
    tr = two_contracts()
    feed(tr, end_mission(10, M1), award(17))
    assert tr.snapshot(None)["ended"][0]["reward_auec"] is None


def test_marker_before_or_after_accept():
    tr = Tracker()
    feed(tr, marker(1, M1, O1), accepted(2, M1, "Late accept"))
    one = tr.snapshot(None)["active"][0]
    assert one["kind"] == "cargo" and one["title"] == "Late accept"
    tr = Tracker()
    feed(tr, accepted(1, M1, "Early"), marker(2, M1, O1))
    assert tr.snapshot(None)["active"][0]["contract"] == "HaulCargo_SingleToMulti_Test"


def test_duplicates_are_idempotent():
    tr = two_contracts()
    before = tr.snapshot(None)
    feed(tr, accepted(1, M1, "Haul A"), marker(2, M1, O1), leg_note(3, M1, O1, 0, 10, "Waste", "Port One"))
    assert tr.snapshot(None) == before
    feed(tr, end_mission(9, M1), mission_ended(9.1, M1), end_mission(9.2, M1, "Fail"))
    snap = tr.snapshot(None)
    assert len(snap["ended"]) == 1 and snap["ended"][0]["status"] == "complete"


def test_kind_from_tag_then_contract_then_other():
    tr = Tracker()
    feed(tr, accepted(1, M1, "A"), comms(2, M1, "Delivery"), marker(3, M1, O1))
    assert tr.snapshot(None)["active"][0]["kind"] == "delivery"
    tr = Tracker()
    feed(tr, accepted(1, M1, "A"), marker(2, M1, O1, gen="Foo_Bar", contract="Mining_X"))
    assert tr.snapshot(None)["active"][0]["kind"] == "other"
    tr = Tracker()
    feed(tr, accepted(1, M1, "A"), marker(2, M1, O1, gen="Foo_Hauling", contract="Weird"))
    assert tr.snapshot(None)["active"][0]["kind"] == "cargo"
    tr = Tracker()
    feed(tr, accepted(1, M1, "A"), comms(2, M1, "HaulCargo"))
    assert tr.snapshot(None)["active"][0]["kind"] == "cargo"


def test_the_generic_tag_says_nothing_of_the_kind():
    # every real Covalex haul of 5.0 is tagged so (2026-12-27 and 28)
    tr = Tracker()
    feed(tr, comms(1, M1, "Generic"), accepted(1, M1, "Large Mining Supplies Delivery Off-World"))
    assert tr.snapshot()["active"][0]["kind"] == "other"
    feed(tr, marker(2, M1, O1, "Covalex_Hauling", "ITG_Covalex_S_HaulCargo_AToB_Nyx_MassResource_Bulk"))
    assert tr.snapshot()["active"][0]["kind"] == "cargo"


def test_ended_capped_at_ten_newest_first_and_reset_clears():
    tr = Tracker()
    for i in range(12):
        mid = f"{i:08d}-aaaa-4bbb-8ccc-000000000000"
        feed(tr, accepted(1, mid, f"M{i}"), end_mission(10 + i, mid))
    ended = tr.snapshot(None)["ended"]
    assert len(ended) == 10 and ended[0]["title"] == "M11"
    tr.reset()
    assert tr.snapshot(None)["ended"] == [] and tr.snapshot(None)["totals"]["contracts"] == 0


# ---- destination ----

def test_destination_matches_by_name_ignoring_case_and_punctuation():
    tr = two_contracts()
    d = tr.snapshot(None, destination="PORT one")["destination"]
    assert d["name"] == "PORT one" and d["scu"] == 17
    assert d["items"] == [
        {"mission_id": M1, "title": "Haul A", "color": 0, "commodity": "Waste", "scu": 10},
        {"mission_id": M2, "title": "Haul B", "color": 1, "commodity": "Waste", "scu": 7}]
    assert tr.snapshot(None, destination="Port-Two Station")["destination"]["scu"] == 5  # contains
    assert tr.snapshot(None, destination="Elsewhere")["destination"] is None
    assert tr.snapshot(None, destination="Po")["destination"] is None      # too short to match
    feed(tr, upserted(8, M1, O1))                                          # delivered: not listed
    assert tr.snapshot(None, destination="Port One")["destination"]["scu"] == 7


# ---- reset and re-track ----

def tracked(**kw):
    return {"contract_id": DEF1, "title": "Haul A", "giver": "Acme",
            "objective": "Deliver 2/12 SCU of Waste to Port Nine", **kw}


def test_telemetry_contract_is_listed_when_the_log_has_no_match():
    snap = Tracker().snapshot({"class_name": "X", "ship_name": "E", "capacity_scu": 24},
                              tracked=tracked())
    (c,) = snap["active"]
    assert (c["source"], c["title"], c["giver"], c["scu_remaining"]) == ("telemetry", "Haul A", "Acme", 10)
    (leg,) = c["legs"]
    assert (leg["action"], leg["place"], leg["commodity"], leg["color"]) == ("dropoff", "Port Nine", "Waste", 0)
    assert leg["scu_done"] == 2 and leg["share"] == round(10 / 24, 4)
    assert snap["by_dropoff"][0]["place"] == "Port Nine"
    plain = Tracker().snapshot(None, tracked=tracked(objective="Fly somewhere"))["active"][0]
    assert plain["legs"] == [] and plain["kind"] == "other"


def test_log_mission_with_same_definition_id_replaces_the_telemetry_entry():
    tr = Tracker()
    feed(tr, accepted(1, M1, "Haul A"), marker(2, M1, O1), leg_note(3, M1, O1, 0, 12, "Waste", "Port Nine"))
    (c,) = tr.snapshot(None, tracked=tracked())["active"]
    assert c["source"] == "log" and c["scu_total"] == 12
    tr2 = Tracker()                                                  # different definition id
    feed(tr2, accepted(1, M1, "Other"), marker(2, M1, O1, definition="zzz"))
    assert [c["source"] for c in tr2.snapshot(None, tracked=tracked())["active"]] == ["log", "telemetry"]


def test_the_telemetry_counts_what_is_delivered_of_a_contract_from_the_log():
    # 5.0 never writes the count again in the log: 0/400 stayed while 192 were delivered (2026-12-28)
    tr = Tracker()
    feed(tr, accepted(1, M1, "Haul A"), marker(2, M1, O1), leg_note(3, M1, O1, 0, 12, "Waste", "Port Nine"),
         leg_note(4, M1, O2, 0, 12, "Waste", "Port Ten"))
    (c,) = tr.snapshot(None, tracked=tracked())["active"]
    assert [leg["scu_done"] for leg in c["legs"]] == [2, 0] and c["scu_remaining"] == 22
    (c,) = tr.snapshot(None)["active"]                               # another contract is tracked now
    assert c["scu_done"] == 2


def test_a_count_that_fits_two_contracts_goes_to_neither():
    tr = Tracker()
    for i, mission in enumerate((M1, M2)):
        feed(tr, accepted(1 + i, mission, "Haul A"), marker(3 + i, mission, f"dropoff_{i}_0"),
             leg_note(5 + i, mission, f"dropoff_{i}_0", 0, 12, "Waste", "Port Nine"))
    assert [c["scu_done"] for c in tr.snapshot(None, tracked=tracked())["active"]] == [0, 0]


def test_later_log_lines_recreate_a_contract_after_reset():
    tr = two_contracts()
    tr.reset()
    assert tr.snapshot(None)["active"] == []
    feed(tr, leg_note(9, M1, O1, 3, 10, "Waste", "Port One"))        # no accept line any more
    (c,) = tr.snapshot(None, tracked=tracked(
        objective="Deliver 3/10 SCU of Waste to Port One"))["active"]
    assert c["id"] == M1 and c["scu_remaining"] == 7 and c["source"] == "log"
    assert c["title"] == "Haul A"                                    # title borrowed from telemetry
    tr.reset()
    feed(tr, upserted(9, M2, "dropoff_x_0", "ACTIVE"))
    assert tr.snapshot(None)["active"][0]["id"] == M2
    tr.reset()
    feed(tr, end_mission(9, M1))                                      # unknown contract ending
    assert tr.snapshot(None)["ended"] == []


def pickups(snap):
    return [leg for c in snap["active"] for leg in c["legs"] if leg["action"] == "pickup"]


def test_pickup_loads_the_remaining_drop_off_amounts_by_commodity():
    tr = two_contracts()
    feed(tr, leg_note(7, M1, O1, 4, 10, "Waste", "Port One"))
    snap = tr.snapshot(None)
    assert pickups(snap)[0]["loads"] == [{"commodity": "Waste", "scu": 6},
                                         {"commodity": "Ice", "scu": 5}]
    assert all("loads" not in leg for leg in snap["active"][0]["legs"] if leg["action"] == "dropoff")


def test_collect_pickup_loads_its_own_numbers_with_progress():
    tr = two_contracts()
    feed(tr, update_objective(9, P1, "Collect 4/15 SCU of Waste from Port Two"))
    assert pickups(tr.snapshot(None))[0]["loads"] == [{"commodity": "Waste", "scu": 11, "scu_done": 4}]
    feed(tr, upserted(10, M1, P1))
    assert pickups(tr.snapshot(None))[0]["loads"] == [{"commodity": "Waste", "scu": 15, "scu_done": 15}]


def test_two_open_pickups_without_totals_have_unknown_loads():
    tr = two_contracts()
    feed(tr, marker(7, M1, P1[:-1] + "1"))
    assert [leg["loads"] for leg in pickups(tr.snapshot(None))] == [
        [{"commodity": None, "scu": None}]] * 2


def test_done_pickup_without_numbers_loads_nothing():
    tr = two_contracts()
    feed(tr, upserted(10, M1, P1))
    assert pickups(tr.snapshot(None))[0]["loads"] == []
