"""WP5 addendum: mission type guessed from the contract text, with a per-contract override."""
import asyncio
import json

import pytest

from scfm.mission import MISSION_TYPES, MissionOverrides, classify, contract_key, resolve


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
