"""The game's files through dev mode. The archives are made up."""
import json
import os

import pytest

from scfm.dev import client
from scfm.gamedata import archive, bases
from scfm.gamedata.files import GameFiles
from tests.test_dev_client import cli, home, server  # noqa: F401 - fixtures
from tests.test_dev_port import serve
from tests.test_gamedata import NAME, good, make  # noqa: F401 - fixture

XML = "Data\\Libs\\one.xml"
SECRET = "Data\\Libs\\secret.xml"


def entries():
    return [("Data\\a.dds", b"a" * 9, 0, 0), (XML, b"<one/>", 100, 0), (SECRET, b"no", 100, 1), (NAME, good(), 100, 0)]


@pytest.fixture
def game(make, tmp_path):  # noqa: F811
    path = make(entries())
    root = tmp_path / "LIVE"
    root.mkdir()
    path.rename(root / "Data.p4k")
    return GameFiles(lambda: root / "Bin64" / "StarCitizen.exe", tmp_path / "bases.json")


# ---- the archive's names

def test_search_by_part_of_a_name(game):
    got = archive.search(game.path(), "libs/", 10)
    assert [(e["name"], e["size"], e["encrypted"]) for e in got] == [(XML, 6, False), (SECRET, 2, True)]
    assert archive.search(game.path(), "nothing", 10) == []


def test_search_stops_at_the_limit_and_names_each_file_once(make):  # noqa: F811
    path = make([(f"Data\\aa\\aa{i}.aa", b"x", 0, 0) for i in range(30)])
    assert len(archive.search(path, "aa", 5)) == 5
    got = archive.search(path, "aa", 100)
    assert [e["name"] for e in got] == [f"Data\\aa\\aa{i}.aa" for i in range(30)]


def test_search_across_two_pieces(make, monkeypatch):  # noqa: F811
    path = make([(f"Data\\filler{i}\\needle.xml", b"x", 0, 0) for i in range(60)])
    monkeypatch.setattr(archive, "PIECE", 408)
    assert len(archive.search(path, "needle", 100)) == 60


# ---- the port

URLS = ("/dev/game/bases", "/dev/game/files?find=xml", "/dev/game/file?name=x")


def test_a_token_is_needed(tmp_path, game):
    async def body(env):
        return [(await env.client.get(u)).status for u in URLS]
    assert serve(tmp_path, body, game=game) == [401] * 3


def test_the_port_answers(tmp_path, game):
    async def body(env):
        async def get(url):
            r = await env.client.get(url, headers=env.auth)
            return r.status, await r.read()
        return [await get(u) for u in ("/dev/game/bases", "/dev/game/files?find=one", "/dev/game/file?name=data/libs/ONE.xml")]
    (a, layouts), (b, files), (c, one) = serve(tmp_path, body, game=game)
    assert (a, b, c) == (200, 200, 200) and one == b"<one/>"
    assert [x["name"] for x in json.loads(layouts)["bases"]] == ["Kept"]
    assert [x["name"] for x in json.loads(files)["files"]] == [XML]


@pytest.mark.parametrize("url,status", [
    ("/dev/game/file?name=Data/none.xml", 404), ("/dev/game/file", 400), ("/dev/game/file?name=../../Windows/win.ini", 404),
    ("/dev/game/file?name=Data/Libs/secret.xml", 403), ("/dev/game/files?find=ab", 400), ("/dev/game/files", 400),
    ("/dev/game/files?find=xml&limit=0", 400), ("/dev/game/files?find=xml&limit=x", 400), ("/dev/game/files?find=" + "x" * 300, 400)])
def test_refusals(tmp_path, game, url, status):
    async def body(env):
        r = await env.client.get(url, headers=env.auth)
        return r.status
    assert serve(tmp_path, body, game=game) == status


@pytest.mark.parametrize("game", [None, GameFiles(lambda: None, None)])
def test_no_game_is_said(tmp_path, monkeypatch, game):
    monkeypatch.setattr("scfm.gamedata.files.USUAL", ())

    async def body(env):
        return [(await env.client.get(u, headers=env.auth)).status for u in URLS]
    assert serve(tmp_path, body, game=game) == [404] * 3


def test_the_archive_is_remembered_after_the_game_closed(tmp_path, game, monkeypatch):
    monkeypatch.setattr("scfm.gamedata.files.USUAL", ())
    assert game.bases()["bases"]
    assert GameFiles(lambda: None, tmp_path / "bases.json").path() == game.path()


# ---- the commands

@pytest.fixture
def pc(server, home, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr("getpass.getpass", lambda prompt="": server.token)
    assert cli(capsys, "connect", f"127.0.0.1:{server.port}")[0] == 0
    return home / ".cache" / "scfm" / "remote"


@pytest.fixture
def game_options(game):
    return {"game": game}


def test_commands(pc, capsys):
    code, out, _ = cli(capsys, "files", "one")
    assert code == 0 and json.loads(out)["name"] == XML
    code, out, _ = cli(capsys, "file", XML)
    saved = pc / "game" / "Data" / "Libs" / "one.xml"
    assert code == 0 and json.loads(out) == {"saved": str(saved), "size": 6} and saved.read_bytes() == b"<one/>"
    code, out, _ = cli(capsys, "bases")
    assert code == 0 and json.loads(out)["bases"] == 1
    assert json.loads((pc / "game" / "bases.json").read_text())["bases"][0]["name"] == "Kept"


def test_what_the_pc_refuses_is_said(pc, capsys):
    code, _, err = cli(capsys, "file", SECRET)
    assert code == 1 and "encrypted" in err and not (pc / "game").exists()


@pytest.mark.parametrize("name", ["../x", "Data/../../x", "/etc/x", "C:\\x", "", "Data//x"])
def test_a_file_is_never_saved_elsewhere(name):
    with pytest.raises(client.ClientError):
        client.local_name(name)


def test_bases_is_an_error_when_the_pc_has_none(pc, capsys, monkeypatch):
    monkeypatch.setattr(bases, "load", lambda *a: bases.Loaded([], "encrypted"))
    code, _, err = cli(capsys, "bases")
    assert code == 1 and "encrypted" in err


def test_a_large_file_is_sent_in_pieces(tmp_path, game, monkeypatch):
    monkeypatch.setattr(archive, "PIECE", 100)

    async def body(env):
        r = await env.client.get("/dev/game/file", params={"name": NAME}, headers=env.auth)
        again = await env.client.get("/dev/game/files?find=one", headers=env.auth)      # the next request is not blocked
        return r.status, r.content_length, await r.read(), again.status
    assert serve(tmp_path, body, game=game) == (200, len(good()), good(), 200)


def test_a_file_that_breaks_on_the_way_is_not_kept(pc, capsys, monkeypatch):
    def broken(self, name):
        yield 1000
        yield b"x" * 10
        yield b"x" * 10
        raise archive.Unreadable("cut")
    monkeypatch.setattr(GameFiles, "stream", broken)
    code, _, err = cli(capsys, "file", XML)
    assert code == 1 and "cut short" in err
    assert not [f for f in (pc / "game").rglob("*") if f.is_file()]


# ---- the player's screenshots

SHOT = "ScreenShot-2026-12-30_10-11-12-ABC.jpg"


@pytest.fixture
def shots(game):
    folder = game.path().parent / "ScreenShots"
    folder.mkdir()
    for age, name in ((20, "older shot (1).PNG"), (10, SHOT), (5, "notes.txt")):
        (folder / name).write_bytes(name.encode())
        os.utime(folder / name, (1_800_000_000 - age,) * 2)
    (folder / "folder.jpg").mkdir()
    return folder


def test_screenshots_are_listed_newest_first_and_nothing_else(tmp_path, game, shots):
    async def body(env):
        r = await env.client.get("/dev/screenshots", headers=env.auth)
        return r.status, (await r.json())["files"]
    status, files = serve(tmp_path, body, game=game)
    assert status == 200 and [f["name"] for f in files] == [SHOT, "older shot (1).PNG"]
    assert files[0]["size"] == len(SHOT) and files[0]["date"].startswith("20")


def test_no_screenshots_folder_is_an_empty_list(tmp_path, game):
    async def body(env):
        return await (await env.client.get("/dev/screenshots", headers=env.auth)).json()
    assert serve(tmp_path, body, game=game) == {"files": []}


@pytest.mark.parametrize("name,status", [
    (SHOT, 200), ("notes.txt", 404), ("folder.jpg", 404), ("none.jpg", 404), ("../secret.jpg", 404),
    ("..\\secret.jpg", 404), ("C:secret.jpg", 404), ("link.jpg", 404), ("", 404)])
def test_only_a_picture_of_that_folder_is_sent(tmp_path, game, shots, name, status):
    (shots.parent / "secret.jpg").write_bytes(b"secret")
    try:
        (shots / "link.jpg").symlink_to(shots.parent / "secret.jpg")
    except OSError:
        pass                    # Windows without the right to make links: the name is then missing

    async def body(env):
        r = await env.client.get("/dev/screenshot", params={"name": name}, headers=env.auth)
        return r.status, await r.read()
    got, data = serve(tmp_path, body, game=game)
    assert got == status and b"secret" not in data and (status != 200 or data == SHOT.encode())


def test_screenshots_need_a_token_and_a_game(tmp_path, monkeypatch):
    monkeypatch.setattr("scfm.gamedata.files.USUAL", ())
    urls = ("/dev/screenshots", "/dev/screenshot?name=a.jpg")

    async def body(env):
        return [(await env.client.get(u, headers=h)).status for h in ({}, env.auth) for u in urls]
    assert serve(tmp_path, body, game=None) == [401, 401, 404, 404]


def test_the_screenshot_commands(shots, pc, capsys):
    code, out, _ = cli(capsys, "screenshots")
    assert code == 0 and json.loads(out.splitlines()[0])["name"] == SHOT
    code, out, _ = cli(capsys, "screenshot", SHOT)
    saved = pc / "screenshots" / SHOT
    assert code == 0 and json.loads(out) == {"saved": str(saved), "size": len(SHOT)} and saved.read_bytes() == SHOT.encode()
    assert cli(capsys, "screenshot", "../x.jpg")[0] == 1
