"""WP5 addendum: mission type guessed from the contract text, with a per-contract override."""
import asyncio
import json

import pytest

from scfm.mission import (MISSION_TYPES, MissionOverrides, classify, contract_key, resolve,
                          scu_progress)


@pytest.mark.parametrize("title,expected", [
    ("Bounty: Eliminate Kareah raiders", "bounty"),
    ("Assassination of a smuggler", "bounty"),
    ("Neutralize the target", "bounty"),
    ("Haul cargo to Port Olisar", "cargo"),
    ("Freight run", "cargo"),
    ("Supply Run to Hurston", "cargo"),
    ("Courier service", "delivery"),
    ("Package for Area18", "delivery"),
    ("Mining contract: quantanium", "mining"),
    ("Extract the ore", "mining"),
    ("Salvage the wreck", "salvage"),
    ("Derelict scrap job", "salvage"),
    ("Rescue the stranded pilot", "rescue"),
    ("Recover the black box", "rescue"),
    ("Search and rescue", "rescue"),
])
def test_title_keywords(title, expected):
    assert classify(title, None) == expected


def test_no_match_and_other_languages_are_none():
    assert classify("Mission de livraison", None) is None
    assert classify("", "") is None and classify(None, None) is None
    assert classify("Determine the answer", None) is None      # "mine" inside a word


def test_title_wins_over_objective_and_objective_is_the_fallback():
    assert classify("Bounty hunt", "Deliver 3 packages") == "bounty"
    assert classify("Work for Covalex", "Deliver 3/5 packages to Area18") == "delivery"


def test_resolve_prefers_override_then_title_then_default():
    assert resolve("Haul it", None, "mining") == ("mining", "override")
    assert resolve("Haul it", None, None) == ("cargo", "title")
    assert resolve("Mystère", None, None) == ("other", "default")
    assert resolve("Haul it", None, "bogus") == ("cargo", "title")


def test_contract_key_is_id_else_title():
    assert contract_key("c1", "T") == "c1" and contract_key(None, "T") == "T"
    assert contract_key(None, "") is None


def test_types_list():
    assert MISSION_TYPES == ("bounty", "cargo", "delivery", "mining", "salvage", "rescue", "other")


def test_overrides_set_clear_and_persist(tmp_path):
    path = tmp_path / "missions.json"
    book = MissionOverrides()
    book.set("c1", "mining")
    book.set("c2", "bounty")
    book.set("c2", None)
    assert book.get("c1") == "mining" and book.get("c2") is None
    asyncio.run(book.save(path))
    again = MissionOverrides()
    asyncio.run(again.load(path))
    assert again.get("c1") == "mining" and again.get("c2") is None


def test_set_rejects_unknown_type():
    with pytest.raises(ValueError):
        MissionOverrides().set("c1", "bogus")


def test_load_tolerates_missing_and_corrupt_files(tmp_path):
    book = MissionOverrides()
    asyncio.run(book.load(tmp_path / "nope.json"))
    bad = tmp_path / "m.json"
    bad.write_text("{not json")
    asyncio.run(book.load(bad))
    bad.write_text(json.dumps({"overrides": {"a": "mining", "b": "zzz", "c": 5}, "x": 1}))
    asyncio.run(book.load(bad))
    assert book.get("a") == "mining" and book.get("b") is None and book.get("c") is None


def test_overrides_are_capped(tmp_path):
    book = MissionOverrides()
    for i in range(300):
        book.set(f"c{i}", "cargo")
    assert book.get("c0") is None and book.get("c299") == "cargo"


def _p(done, total, action=None, commodity=None, place=None):
    return {"done": done, "total": total, "action": action, "commodity": commodity, "place": place}


@pytest.mark.parametrize("text, expected", [
    ("Deliver 0/46 SCU of Agricultural Supplies to Area18",
     _p(0, 46, "deliver", "Agricultural Supplies", "Area18")),
    ("Collect 12/46 SCU of Waste from Port Tressler", _p(12, 46, "collect", "Waste", "Port Tressler")),
    ("Deliver 1,200/2,400 SCU of Titanium to HUR-L1", _p(1200, 2400, "deliver", "Titanium", "HUR-L1")),
    ("Deliver 4/6 SCU to Area18", _p(4, 6, "deliver", None, "Area18")),
    ("deliver 12 / 46 scu of Gold to Lorville", _p(12, 46, "deliver", "Gold", "Lorville")),
    # 4.x/5.0 contracts: the collect line has no count, lines end with a full stop
    ("Collect Quartz from MIC-L1 Shallow Frontier Station.",
     _p(None, None, "collect", "Quartz", "MIC-L1 Shallow Frontier Station")),
    ("Deliver 0/127 SCU to Everus Harbor.", _p(0, 127, "deliver", None, "Everus Harbor")),
    ("Deliver 0/9 SCU of Waste to Area18.", _p(0, 9, "deliver", "Waste", "Area18")),
    ("Collect 3/5 boxes from Area18", None),
    ("Go and collect the data from the wreck", None),
    ("Load 3/8 SCU", _p(3, 8)),                       # SCU without a known verb
    ("Deliver 3/5 boxes to Area18", None),            # boxes are not SCU
    ("Scan the beacon at OM-3", None),
    ("Deliver 5/0 SCU", None),                        # a zero total is not progress
    ("", None), (None, None),
])
def test_scu_progress(text, expected):
    assert scu_progress(text) == expected
