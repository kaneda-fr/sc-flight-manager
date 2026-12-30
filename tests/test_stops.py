"""The station or city at a mission marker, from the player's own game files. Shaped like the user's bulk haul of
2026-12-30 (no word for the pickup, only the star system for the delivery), with made-up positions."""
import asyncio
import json
import zipfile
from types import SimpleNamespace

import pytest
from gamelog_fixtures import DEF1, M1, M2, O1, O2, P1, accepted, leg_note, marker
from test_gamedata import binary, child, el, socpak, v1

from scfm.core import Core
from scfm.gamedata import archive, stops
from scfm.gamelog import Tracker, parse_line
from scfm.ui.server import StatusHub

SYSTEM = "Data\\ObjectContainers\\PU\\system\\"
RUIN, TOWN = (1000.0, 0.0, 500.0), (0.0, 900_000.0, 0.0)
BULK = "HaulCargo_AToB_Interstellar_Test"


def planet(code, *kids, enc=0):
    xml = binary("ObjectContainer", {}, el("ChildObjectContainers", None, *kids))
    folder = "pyro" if code.startswith("pyro") else "stanton"
    return f"{SYSTEM}{folder}\\{code}.socpak", socpak(xml, f"{code}.xml"), zipfile.ZIP_DEFLATED, enc


def at(file, pos):
    return child("any", f"Data/objectcontainers/pu/loc/{file}.socpak", ",".join(map(str, pos)))


def game(tmp_path, *planets):
    exe = tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "LIVE" / "Data.p4k").write_bytes(v1(list(planets)))
    return exe


def both(tmp_path, **more):
    return game(tmp_path, planet("pyro6", at("rs_ext_pyro6_leo", RUIN), at("cave", TOWN), **more),
                planet("stanton1", at("lorville", TOWN)))


def test_stations_and_cities_by_planet(tmp_path):
    got = stops.load(both(tmp_path), tmp_path / "stops.json")
    assert got.stops == {"Terminus": [["Ruin Station", 1000, 0, 500, 500]], "Hurston": [["Lorville", 0, 900000, 0, 12000]]}
    assert got.seconds is not None


def test_read_once_per_patch(tmp_path, monkeypatch):
    exe = both(tmp_path)
    first = stops.load(exe, tmp_path / "stops.json")
    monkeypatch.setattr(archive, "read", lambda *a: pytest.fail("read again"))
    again = stops.load(exe, tmp_path / "stops.json")
    assert again.stops == first.stops and again.seconds is None


def test_one_planet_that_cannot_be_read_does_not_hide_the_others(tmp_path):
    got = stops.load(both(tmp_path, enc=1), tmp_path / "stops.json")
    assert list(got.stops) == ["Hurston"] and got.error == "encrypted"


def test_no_game(tmp_path):
    assert stops.load(tmp_path / "LIVE" / "Bin64" / "x.exe", tmp_path / "stops.json") == ({}, "missing", None)


def test_only_what_is_near_has_the_name():
    known = {"Hurston": [["Harbor", 0, 0, 0, 500], ["Town", 0, 100_000, 0, 12000]]}
    assert stops.name(known, "Hurston", (400, 0, 0)) == "Harbor"
    assert stops.name(known, "Hurston", (0, 91_000, 0)) == "Town"
    assert stops.name(known, "Hurston", (600, 0, 0)) is None
    assert stops.name(known, "Terminus", (0, 0, 0)) is None and stops.name(known, None, (0, 0, 0)) is None


# ---- the missions

def spot(mid, oid, zone, pos, contract=BULK):
    x, y, z = pos
    return marker(1, mid, oid, contract=contract, definition=DEF1) + \
        f", zoneHostId [{zone}], position [x: {x:.6f}, y: {y:.6f}, z: {z:.6f}] [Team_MissionFeatures]"


def haul(contract=BULK):
    """Only the first delivery has a marker, as in the game."""
    return [spot(M1, P1, 6, RUIN, contract), spot(M1, O1, 1, (0, 891_000, 0), contract), accepted(1, M1, "Bulk"),
            leg_note(1, M1, O1, 0, 32, "Gold", "Stanton System"), leg_note(1, M1, O2, 0, 8, "Diamond", "Stanton System")]


def tracker(lines, known=True):
    tr = Tracker()
    for line in lines:
        tr.apply(parse_line(line))
    if known:
        tr.name_spots(lambda zone, pos: stops.name({"Terminus": [["Ruin Station", *RUIN, 500]], "Hurston": [["Lorville", *TOWN, 12000]]},
                                                   {"6": "Terminus", "1": "Hurston"}.get(zone), pos))
    return tr


def places(snap):
    return [(leg["action"], leg["place"]) for leg in snap["active"][0]["legs"]]


def test_the_pickup_and_the_delivery_have_their_station():
    snap = tracker(haul()).snapshot()
    assert places(snap) == [("pickup", "Ruin Station"), ("dropoff", "Lorville"), ("dropoff", "Lorville")]
    assert sorted((s["place"], s["load"], s["unload"]) for s in snap["stations"]) == [("Lorville", None, 40), ("Ruin Station", 40, 0)]
    assert snap["pickups_unplaced"] == []


def test_deliveries_to_several_places_do_not_share_one_marker():
    snap = tracker(haul("HaulCargo_SingleToMulti_Test")).snapshot()
    assert places(snap) == [("pickup", "Ruin Station"), ("dropoff", "Lorville"), ("dropoff", "Stanton System")]


def test_without_the_files_nothing_is_guessed():
    assert places(tracker(haul(), known=False).snapshot()) == [("pickup", None), ("dropoff", "Stanton System"), ("dropoff", "Stanton System")]


def test_a_place_the_game_names_is_kept():
    lines = [spot(M2, O1, 1, (0, 891_000, 0)), accepted(1, M2, "Bulk"), leg_note(1, M2, O1, 0, 32, "Gold", "Teasa Spaceport")]
    assert places(tracker(lines).snapshot()) == [("dropoff", "Teasa Spaceport")]


def test_the_telemetrys_progress_still_counts():
    """It says "Stanton System" too."""
    said = {"contract_id": DEF1, "title": "Bulk", "giver": None, "objective": "Deliver 32/32 SCU of Gold to Stanton System"}
    legs = tracker(haul()).snapshot(tracked=said)["active"][0]["legs"]
    assert [leg["scu_done"] for leg in legs if leg["action"] == "dropoff"] == [32, 0]


def test_the_same_words_again_do_not_take_the_name_away():
    tr = tracker(haul())
    tr.snapshot()
    tr.apply(parse_line(leg_note(9, M1, O1, 16, 32, "Gold", "Stanton System")))
    assert places(tr.snapshot())[1] == ("dropoff", "Lorville")
    tr.apply(parse_line(leg_note(9, M1, O1, 16, 32, "Gold", "Teasa Spaceport")))
    assert places(tr.snapshot())[1] == ("dropoff", "Teasa Spaceport")


def test_the_list_of_missions_has_the_names_too():
    (row,) = tracker(haul()).open_missions()
    assert [leg["place"] for leg in row["legs"]] == ["Ruin Station", "Lorville", "Lorville"] or \
        sorted(leg["place"] for leg in row["legs"]) == ["Lorville", "Lorville", "Ruin Station"]


# ---- in the app

def test_the_app_names_them_when_the_files_are_read(tmp_path):
    hub = StatusHub()
    core = Core(hub, client_factory=None, cargo_table={}, stops_path=tmp_path / "stops.json")
    head = "<2026-01-01T10:00:00.000Z> [Notice] "
    for line in (head + "<Join PU> address[1.1.1.1] port[1] shard[pub_test_1] locationId[1]",
                 head + "<Planet CPU Maps Loaded> Planet 'pyro6' (entity 6) CPU maps: x",
                 head + "<Planet CPU Maps Loaded> Planet 'OOC_Stanton_1_Hurston' (entity 1) CPU maps: x", *haul()):
        core.replay_gamelog(line)
    assert [s["place"] for s in hub.snapshot()["missions"]["stations"]] == ["Stanton System"]

    async def go():
        await core.on_report(SimpleNamespace(unsupported=(), pool=None, exe=both(tmp_path), telemetry_ok=False))
        await asyncio.gather(*core._learned_saves)
        assert sorted(s["place"] for s in hub.snapshot()["missions"]["stations"]) == ["Lorville", "Ruin Station"]
        await core.aclose()
    asyncio.run(go())
    assert json.loads((tmp_path / "stops.json").read_text())["stops"]
