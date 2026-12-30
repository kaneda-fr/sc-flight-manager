"""The reputation a contract gives, from the player's own game files."""
import json
import struct

import pytest
import zipfile
from datacore_fixtures import COURIER, NOTHING, STORY, example
from test_gamedata import v1

from scfm.gamedata import reputation
from scfm.gamedata.datacore import DataCore

COURIER_GIVES = [["FTL Courier", 100, ""], ["Big Movers", 50, "guild"]]
STORY_GIVES = [["FTL Courier", 50, "affinity"], ["Big Movers", -50, ""]]
WORDS = "\ufeffother=1\r\nFTL_Name,P=FTL Courier\r\n".encode()


def game(tmp_path, data=None, enc=0, words=True):
    exe = tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    files = [("Data\\Game2.dcb", example() if data is None else data, zipfile.ZIP_DEFLATED, enc)]
    if words:
        files.append(("Data\\Localization\\english\\global.ini", WORDS, zipfile.ZIP_DEFLATED, 0))
    (tmp_path / "LIVE" / "Data.p4k").write_bytes(v1(files))
    return exe


def test_what_each_contract_gives_when_completed(tmp_path):
    got = reputation.load(game(tmp_path), tmp_path / "rep.json")
    assert got.error is None and got.seconds is not None
    assert got.contracts == {COURIER: COURIER_GIVES, STORY: STORY_GIVES}        # the company first; NOTHING gives none
    assert [p.name for p in tmp_path.iterdir() if p.is_file()] == ["rep.json"]  # the big file is not kept


def test_without_the_games_words_the_names_come_from_the_records(tmp_path):
    got = reputation.load(game(tmp_path, words=False), tmp_path / "rep.json")
    assert got.contracts[COURIER][0][0] == "FTL"


def test_read_once_per_patch(tmp_path, monkeypatch):
    exe = game(tmp_path)
    first = reputation.load(exe, tmp_path / "rep.json")
    monkeypatch.setattr(reputation, "gains", lambda *a: pytest.fail("read again"))
    again = reputation.load(exe, tmp_path / "rep.json")
    assert again.contracts == first.contracts and again.seconds is None


@pytest.mark.parametrize("data, enc, error", [(b"junk", 0, "unreadable"), (example()[:-5], 0, "unreadable"), (example() + b"1234", 0, "unreadable"),
                                              (example(version=9), 0, "unreadable"), (None, 1, "encrypted")])
def test_what_cannot_be_read_is_said_and_remembered(tmp_path, data, enc, error):
    exe = game(tmp_path, data, enc)
    got = reputation.load(exe, tmp_path / "rep.json")
    assert (got.contracts, got.error) == ({}, error)
    assert reputation.load(exe, tmp_path / "rep.json") == ({}, error, None)
    assert [p.name for p in tmp_path.iterdir() if p.is_file()] == ["rep.json"]


def test_the_company_comes_before_its_guild_even_when_it_gives_less(tmp_path):
    data = example().replace(struct.pack("<i", 100), struct.pack("<i", 20))
    got = reputation.load(game(tmp_path, data), tmp_path / "rep.json").contracts[COURIER]
    assert [name for name, *_ in got] == ["FTL Courier", "Big Movers"]


def test_no_game(tmp_path):
    assert reputation.load(tmp_path / "LIVE" / "Bin64" / "x.exe", tmp_path / "rep.json").error == "missing"


def test_a_struct_the_patch_renamed_is_unreadable(tmp_path):
    data = example().replace(b"reputationAmount\0", b"reputationNumber\0")
    assert reputation.load(game(tmp_path, data), tmp_path / "rep.json").error == "unreadable"


def test_the_reader_refuses_a_struct_that_is_not_there():
    with pytest.raises(ValueError):
        DataCore([example()], ()).rows("Nope")


@pytest.mark.parametrize("size", [1, 7, 119, 4096])
def test_the_file_is_read_as_it_comes_and_only_what_is_asked_is_kept(size):
    data = example()
    pieces = [data[i:i + size] for i in range(0, len(data), size)]
    assert reputation.gains(DataCore(iter(pieces), reputation.STRUCTS), {"ftl_name": "FTL Courier"}) == {
        COURIER: COURIER_GIVES, STORY: STORY_GIVES}
    core = DataCore(iter(pieces), ("FactionReputation",))
    assert [r["displayName"] for r in core.rows("FactionReputation")] == ["@FTL_Name", "@Unknown_Name"]
    other = core.rows("SReputationRewardAmount")[0]
    assert other.kind == "SReputationRewardAmount"
    with pytest.raises(ValueError):
        other["reputationAmount"]


def test_the_large_file_is_never_written_to_the_disk(tmp_path, monkeypatch):
    seen, whole = [], reputation.gains
    monkeypatch.setattr(reputation, "gains", lambda *a: seen.append([p.name for p in tmp_path.iterdir()]) or whole(*a))
    assert reputation.load(game(tmp_path), tmp_path / "rep.json").error is None
    assert seen == [["LIVE"]]


def test_the_total_of_a_session():
    contracts = {COURIER: COURIER_GIVES, STORY: STORY_GIVES}
    assert reputation.total(contracts, [COURIER, COURIER.upper(), STORY, NOTHING, None]) == [
        ["FTL Courier", 200, ""], ["Big Movers", 100, "guild"], ["FTL Courier", 50, "affinity"], ["Big Movers", -50, ""]]
    assert reputation.total(contracts, []) == [] and json.dumps(reputation.total(contracts, [STORY]))


# ---- in the app

def test_the_app_gives_it_for_each_open_mission_and_for_the_session(tmp_path):
    import asyncio
    from types import SimpleNamespace

    from gamelog_fixtures import M1, M2, O1, O2, accepted, end_mission, marker

    from scfm.core import Core
    from scfm.ui.server import StatusHub
    hub = StatusHub()
    core = Core(hub, client_factory=None, cargo_table={}, reputation_path=tmp_path / "rep.json")
    for n, (mission, objective, contract) in enumerate(((M1, O1, COURIER), (M2, O2, STORY))):
        core.replay_gamelog(accepted(n, mission, f"Mission {n}"))
        core.replay_gamelog(marker(n, mission, objective, gen="X", contract="Y", definition=contract))
    assert [r["reputation"] for r in hub.snapshot()["open_missions"]] == [[], []]

    async def go():
        await core.on_report(SimpleNamespace(unsupported=(), pool=None, exe=game(tmp_path), telemetry_ok=False))
        await asyncio.gather(*core._learned_saves)
        assert [r["reputation"] for r in hub.snapshot()["open_missions"]] == [COURIER_GIVES, STORY_GIVES]
        assert hub.snapshot()["earnings"]["reputation"] == []
        core.replay_gamelog(end_mission(10, M1, "Complete"))
        core.replay_gamelog(end_mission(11, M2, "Abandon"))
        assert hub.snapshot()["earnings"]["reputation"] == COURIER_GIVES
        await core.aclose()
    asyncio.run(go())


# ---- on the cockpit

def test_a_company_is_named_only_when_it_is_not_the_missions_giver():
    import shutil
    import subprocess
    from pathlib import Path
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    page = (Path(reputation.__file__).parents[1] / "ui/static/cockpit.html").read_text(encoding="utf-8")
    code = page[page.index("const repNum ="):page.index("function repTag(")]
    calls = [[COURIER_GIVES, "FTL Courier"], [COURIER_GIVES, "FTL Courier Service"], [COURIER_GIVES, None], [STORY_GIVES, "Big Movers"], [[], "x"]]
    out = subprocess.run(["node", "-e", code + f"console.log(JSON.stringify({json.dumps(calls)}.map(a => repText(...a))))"],
                         capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["+100 · GUILD +50", "+100 · GUILD +50", "FTL Courier +100 · GUILD +50",
                                      "FTL Courier AFFINITY +50 · −50", ""]
