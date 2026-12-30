"""What each number is called, learned per game server and kept in one file per server (scfm/places.py)."""
import asyncio
import json

import pytest
from test_jump_eta import SHIP, q
from test_quantum_target import base, jump, select

from scfm.jump_eta import JumpEta
from scfm.places import KEEP_SERVERS, PlaceBook, load_places, save_places

ONE, TWO = "pub_euw1b_13459838_140", "pub_euw1b_13459838_200"


def join(to, server, live=True):
    to.line("<2026-12-27T08:03:12.184Z> [Notice] <Join PU> address[-] port[64298] "
            f"shard[{server}] locationId[1] [Team_GameServices][GIM][Matchmaking]", live)


def moved(to, server):
    to.line(f"<2026-12-27T08:03:12.438Z> [Notice] <Update Shard Id> New Shard Id: {server}. Old Shard Id [Team_OnlineTech]", True)


def planet(to, code, number):
    to.line(f"<2026-12-27T08:03:40.325Z> [Notice] <Planet CPU Maps Loaded> Planet '{code}' (entity {number}) CPU maps: x", True)


def save(book, folder):
    asyncio.run(save_places(book, folder))


def load(folder):
    book = PlaceBook()
    asyncio.run(load_places(book, folder))
    return book


def learned(folder):
    eta = JumpEta()
    join(eta, ONE)
    base(eta, 21, "Devera's Square")
    save(eta.places, folder)
    return eta


def test_a_base_is_named_from_its_selection_in_a_later_run_on_the_same_server(tmp_path):
    learned(tmp_path)
    eta = JumpEta(load(tmp_path))
    join(eta, ONE)
    select(eta, 21, surface=True)
    assert eta.target == (True, "Devera's Square")


def test_a_number_means_nothing_on_another_or_an_unknown_server(tmp_path):
    learned(tmp_path)
    eta = JumpEta(load(tmp_path))
    select(eta, 21, surface=True)
    assert eta.target == (True, None)
    join(eta, TWO)
    select(eta, 21, surface=True)
    assert eta.target == (True, None)
    moved(eta, ONE)                                 # sent to another server during the game
    assert eta.target == (True, "Devera's Square")


def test_one_file_per_server_with_room_for_more(tmp_path):
    eta = learned(tmp_path)
    moved(eta, TWO)
    base(eta, 31, "Devera's Square")
    save(eta.places, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [ONE + ".json", TWO + ".json"]
    path = tmp_path / (ONE + ".json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"version": 1, "server": ONE, "places": {
        "21": {"name": "Devera's Square", "kind": "base", "type": "location_ht_a_habitation_xl_hub_001"}}}
    data["places"]["21"]["pad"] = "XL"              # written by a later version
    path.write_text(json.dumps(data), encoding="utf-8")
    eta = JumpEta(load(tmp_path))
    join(eta, ONE)
    base(eta, 22, "Hugo's Mining Facility")
    save(eta.places, tmp_path)
    places = json.loads(path.read_text(encoding="utf-8"))["places"]
    assert places["21"]["pad"] == "XL" and places["22"]["name"] == "Hugo's Mining Facility"


def test_only_what_changed_is_written(tmp_path):
    eta = learned(tmp_path)
    assert not eta.places.changed
    path = tmp_path / (ONE + ".json")
    path.unlink()
    base(eta, 21, "Devera's Square")                # known already
    assert not eta.places.changed
    save(eta.places, tmp_path)
    assert not path.exists()


def test_what_was_learned_while_the_files_were_read_is_kept(tmp_path):
    learned(tmp_path)
    book = PlaceBook()
    eta = JumpEta(book)
    join(eta, ONE)
    base(eta, 22, "Hugo's Mining Facility")
    asyncio.run(load_places(book, tmp_path))
    assert (eta.place_name("21"), eta.place_name("22")) == ("Devera's Square", "Hugo's Mining Facility")


def test_a_planet_is_named_as_the_game_loads_it():
    eta = JumpEta()
    join(eta, ONE)
    for number, code in enumerate(("OOC_Stanton_1b_Aberdeen", "OOC_Stanton_4_Microtech", "nyx1", "pyro5a", "new_thing7")):
        planet(eta, code, number)
    assert [eta.place_name(str(n)) for n in range(5)] == ["Aberdeen", "microTech", "Nyx I", "Ignis", None]


def test_the_telemetry_s_name_replaces_the_one_of_the_loading_not_the_other_way():
    eta = JumpEta()
    join(eta, ONE)
    planet(eta, "nyx1", 11)
    select(eta, 11)
    jump(eta, "Nyx One")
    planet(eta, "nyx1", 11)
    assert eta.place_name("11") == "Nyx One"


def test_a_station_flown_to_is_kept_too(tmp_path):
    eta = JumpEta()
    join(eta, ONE)
    select(eta, 11)
    jump(eta, "People's Service Station Delta")
    save(eta.places, tmp_path)
    eta = JumpEta(load(tmp_path))
    join(eta, ONE)
    select(eta, 11, gm=3, start="Somewhere")
    assert eta.target == (True, "People's Service Station Delta")


def test_without_a_server_names_last_until_the_log_ends(tmp_path):
    eta = JumpEta()
    base(eta, 21, "Devera's Square")
    assert eta.place_name("21") == "Devera's Square"
    save(eta.places, tmp_path)
    assert not list(tmp_path.iterdir())
    eta.places.leave()
    assert eta.place_name("21") is None


@pytest.mark.parametrize("server", ["local_shard", "", "../../x", "a/b", ".", "..", "x" * 81])
def test_a_server_s_name_never_leads_out_of_the_folder(tmp_path, server):
    eta, folder = JumpEta(), tmp_path / "places"
    join(eta, server)
    base(eta, 21, "Devera's Square")
    save(eta.places, folder)
    assert not list(tmp_path.rglob("*.*"))


def test_bad_files_are_skipped(tmp_path):
    learned(tmp_path)
    for n, bad in enumerate(("{", "[]", '{"server": 3}', json.dumps({"server": TWO, "places": {"1": {"name": "x"}}}))):
        (tmp_path / f"bad{n}.json").write_text(bad, encoding="utf-8")       # the last: not that server's file
    (tmp_path / (TWO + ".json")).write_text(json.dumps({"server": TWO, "places": {
        "1": 3, "2": {"name": 4}, "x": {"name": "a"}, "3": {"name": "Good"}}}), encoding="utf-8")
    book = load(tmp_path)
    assert {s: list(p) for s, p in book.servers.items()} == {ONE: ["21"], TWO: ["3"]}
    assert load(tmp_path / "missing").servers == {}


def test_only_the_latest_servers_are_read(tmp_path):
    import os
    for n in range(KEEP_SERVERS + 3):
        path = tmp_path / f"s{n}.json"
        path.write_text(json.dumps({"server": f"s{n}", "places": {"1": {"name": "x"}}}), encoding="utf-8")
        os.utime(path, (n, n))
    book = load(tmp_path)
    assert len(book.servers) == KEEP_SERVERS and "s0" not in book.servers


def core_at(folder, **more):
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    return Core(StatusHub(), cargo_table={}, places_path=folder, **more)


def write_log(path, *steps):
    lines = []

    class Lines:
        line = staticmethod(lambda text, live=True: lines.append(text))
    for step, *args in steps:
        step(Lines, *args)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_the_core_loads_saves_and_forgets_the_server_with_the_log(tmp_path, monkeypatch):
    import scfm.core as module
    folder, log = tmp_path / "places", tmp_path / "Game.log"
    monkeypatch.setattr(module, "find_game_log", lambda exe: log)

    async def play(*steps):
        core = core_at(folder)
        core._exe = tmp_path / "StarCitizen.exe"
        await core.load_state()
        write_log(log, *steps)
        await core.poll_missions()
        await asyncio.gather(*core._learned_saves)
        return core
    asyncio.run(play((join, ONE), (base, 21, "Devera's Square")))
    assert (folder / (ONE + ".json")).exists()

    async def later():
        core = await play((join, ONE))
        known = core.jump_eta.place_name("21")
        await core.reset_missions()                 # clearing the missions is not leaving the server
        kept = core.jump_eta.place_name("21")
        log.unlink()
        await core.poll_missions()
        return known, kept, core.jump_eta.place_name("21")
    assert asyncio.run(later()) == ("Devera's Square", "Devera's Square", None)


def test_a_replay_neither_reads_nor_writes_the_files(tmp_path):
    folder = tmp_path / "places"
    learned(folder)
    before = (folder / (ONE + ".json")).read_text(encoding="utf-8")

    async def run():
        core = core_at(folder, replay_file=tmp_path / "x.jsonl")
        await core.load_state()

        class Lines:
            line = staticmethod(lambda text, live=True: core.replay_gamelog(text))
        join(Lines, ONE)
        known = core.jump_eta.place_name("21")
        base(Lines, 22, "Hugo's Mining Facility")
        core.jump_eta.observe(q(), SHIP)
        core.replay_loop()
        return known, core.jump_eta.place_name("22")
    assert asyncio.run(run()) == (None, None)
    assert (folder / (ONE + ".json")).read_text(encoding="utf-8") == before
