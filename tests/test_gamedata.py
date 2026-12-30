"""The layouts of the bases, read from the player's own Data.p4k. Everything here is made up: no game data."""
import io
import json
import struct
import zipfile
import zlib

import pytest
import zstandard

from scfm.gamedata import archive, bases, cryxml

NAME = "Data\\ObjectContainers\\PU\\system\\nyx\\nyx1.socpak"
OTHER = "Data\\Textures\\nyx1.socpak.dds"


def v1(entries, sixty_four=True):
    """The ZIP64 layout, with the game's extra fields. entries: (name, bytes, method, encrypted)."""
    out, cd = io.BytesIO(), b""
    for name, data, method, enc in entries:
        raw, at, n = pack(data, method), out.tell(), name.encode()
        out.write(struct.pack("<IHHHHHIIIHH", 0x14034B50, 45, 0, method, 0, 0, 0, 0xFFFFFFFF, 0xFFFFFFFF, len(n), 5) + n + b"extra" + raw)
        extra = struct.pack("<HHQQQ", 1, 24, len(data), len(raw), at) + struct.pack("<HH", 0x5000, 12) + b"\0" * 8
        extra += struct.pack("<HHH", 0x5002, 6, enc) + struct.pack("<HH", 0x5003, 8) + b"\0" * 4
        cd += struct.pack("<IHHHHIIIIHHHHHII", 0x02014B50, 45, 45, 0, method, 0, 0, 0xFFFFFFFF, 0xFFFFFFFF, len(n), len(extra), 0, 0, 0, 0, 0xFFFFFFFF) + n + extra
    at = out.tell()
    out.write(cd)
    end = out.tell()
    out.write(struct.pack("<IQHHIIQQQQ", 0x06064B50, 44, 45, 45, 0, 0, len(entries), len(entries), len(cd), at))
    out.write(struct.pack("<IIQI", 0x07064B50, 0, end, 1))
    out.write(struct.pack("<IHHHHIIH", 0x06054B50, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0))
    return out.getvalue()


def v2(entries):
    out, rows, names = io.BytesIO(), b"", b""
    for name, data, method, enc in entries:
        raw = pack(data, method)
        rows += struct.pack("<HHHIQQQQ", method, 0, 0, 0, len(raw), len(data), out.tell(), len(names)) + b"\0" * 128 + struct.pack("<H", enc)
        rows += b"\0" * (204 - len(rows) % 204 if len(rows) % 204 else 0)
        names += name.encode() + b"\0"
        out.write(raw)
    d = out.tell(); out.write(rows)
    n = out.tell(); out.write(names)
    foot = struct.pack("<QQQQQQQ", len(entries), 0, d, len(rows), 0, n, len(names))
    out.write(foot.ljust(169, b"\0") + bytes([2, 0, 0x4A, 0x69, 0x6A, 0x69]))
    return out.getvalue()


def pack(data, method):
    if method == 100:
        return zstandard.ZstdCompressor().compress(data)
    if method == 8:
        c = zlib.compressobj(wbits=-15)
        return c.compress(data) + c.flush()
    return data


@pytest.fixture(params=[v1, v2], ids=["v1", "v2"])
def make(request, tmp_path):
    def _make(entries):
        p = tmp_path / "Data.p4k"
        p.write_bytes(request.param(entries))
        return p
    return _make


@pytest.mark.parametrize("method", [0, 8, 100])
def test_one_entry_is_found_among_others(make, method):
    p = make([(OTHER, b"no", 0, 0), ("Data\\a.xml", b"a" * 500, 100, 0), (NAME, b"yes" * 100, method, 0), ("Data\\z", b"z", 0, 0)])
    assert archive.read(p, NAME) == b"yes" * 100


def test_case_and_slashes_do_not_matter(make):
    p = make([(NAME.lower().replace("\\", "/"), b"yes", 0, 0)])
    assert archive.read(p, NAME) == b"yes"


def test_a_name_across_two_pieces_is_found(make, monkeypatch):
    monkeypatch.setattr(archive, "PIECE", 204)
    p = make([(f"Data\\filler{i}", b"x", 0, 0) for i in range(40)] + [(NAME, b"yes", 0, 0)])
    assert archive.read(p, NAME) == b"yes"


def test_missing(make):
    with pytest.raises(archive.Missing):
        archive.read(make([(OTHER, b"no", 0, 0)]), NAME)


def test_an_encrypted_entry_is_refused_never_decrypted(make):
    with pytest.raises(archive.Encrypted):
        archive.read(make([(NAME, b"secret", 100, 1)]), NAME)


def test_an_unknown_compression_is_refused(make):
    with pytest.raises(archive.Unreadable):
        archive.read(make([(NAME, b"x", 77, 0)]), NAME)


@pytest.mark.parametrize("junk", [b"", b"x" * 10, b"x" * 5000, b"\0" * 169 + bytes([2, 0, 0x4A, 0x69, 0x6A, 0x69])])
def test_not_an_archive(tmp_path, junk):
    p = tmp_path / "Data.p4k"
    p.write_bytes(junk)
    with pytest.raises(archive.ArchiveError):
        archive.read(p, NAME)


def test_a_cut_archive_is_an_error(make):
    p = make([(NAME, b"yes" * 100, 0, 0)])
    p.write_bytes(p.read_bytes()[200:])
    with pytest.raises(archive.ArchiveError):
        archive.read(p, NAME)


@pytest.mark.parametrize("method", [0, 8, 100])
def test_a_large_entry_comes_in_pieces(make, monkeypatch, method):
    data = bytes(range(256)) * 40
    p = make([(OTHER, b"no", 0, 0), (NAME, data, method, 0)])
    monkeypatch.setattr(archive, "PIECE", 1000)
    size, *pieces = archive.stream(p, NAME)
    assert size == len(data) and b"".join(pieces) == data
    assert len(pieces) > 5 and max(map(len, pieces)) <= 1000


@pytest.mark.parametrize("method", [0, 8, 100])
@pytest.mark.parametrize("said", [99, 101])
def test_a_size_that_is_not_the_real_one_is_refused(method, said):
    with pytest.raises(archive.Unreadable):
        archive.unpack(pack(b"x" * 100, method), method, said)


def test_more_than_the_size_said_is_not_unpacked(monkeypatch):
    monkeypatch.setattr(archive, "PIECE", 1000)
    got = []
    with pytest.raises(archive.Unreadable):
        for piece in archive.unpacked(io.BytesIO(pack(b"x" * 10_000_000, 100)), 100, 5000):
            got.append(len(piece))
    assert sum(got) <= 5000


# ---- the game's binary XML

def binary(tag, attrs=None, *children):
    """(tag, attributes, children) as CryXmlB."""
    nodes, table, attributes, strings, seen = [], [], [], bytearray(), {}

    def text(s):
        if s not in seen:
            seen[s] = len(strings)
            strings.extend(s.encode() + b"\0")
        return seen[s]
    todo = [((tag, attrs or {}, children), -1)]
    while todo:
        (t, a, kids), parent = todo.pop(0)
        nodes.append([text(t), len(a), len(kids), parent, len(attributes)])
        attributes += [(text(k), text(v)) for k, v in a.items()]
        todo += [(k, len(nodes) - 1) for k in kids]
    at, body = 44, b""
    parts = [b"".join(struct.pack("<IIHHiiii", t, 0, a, k, p, f, 0, 0) for t, a, k, p, f in nodes),
             b"".join(struct.pack("<II", *x) for x in attributes), b"".join(struct.pack("<i", i) for i in table), bytes(strings)]
    head = [44 + sum(map(len, parts))]
    for part, count in zip(parts, (len(nodes), len(attributes), len(table), len(strings))):
        head += [at, count]
        at += len(part)
        body += part
    return b"CryXmlB\0" + struct.pack("<9I", *head) + body


def el(tag, attrs=None, *children):
    return (tag, attrs or {}, children)


def test_binary_xml():
    root = cryxml.parse(binary("a", {"x": "1"}, el("b", {"y": "é"}), el("c", None, el("d"))))
    assert (root.tag, root.get("x"), [c.tag for c in root], root.find("b").get("y"), root.find("c/d").tag) == ("a", "1", ["b", "c"], "é", "d")


def test_plain_xml_too():
    assert cryxml.parse(b"<a><b/></a>").find("b") is not None


@pytest.mark.parametrize("cut", [8, 20, 60, 90])
def test_cut_binary_xml_is_an_error(cut):
    with pytest.raises(ValueError):
        cryxml.parse(binary("a", {"x": "1"}, el("b", {"y": "2"}))[:cut])


# ---- the bases

def child(entity, name="", pos="0,0,0", rot="1,0,0,0", kids=(), **more):
    return el("Child", {"entityName": entity, "name": name, "pos": pos, "rot": rot, **more}, *([el("ChildObjectContainers", None, *kids)] if kids else []))


def tile(kind, size, pos, rot="1,0,0,0"):
    return child("t", f"objectcontainers/pu/loc/tile_ht_a_{kind}_{size:03d}m_01.socpak", pos, rot)


def planet(*sites):
    """One sector turned by 90 degrees about the axis; the sites are placed in its frame."""
    return el("ObjectContainer", None, el("ChildObjectContainers", None,
              child("sector_ht_a_grass (North)", rot="0.70710678,0,0,0.70710678", kids=[child("cluster_ht_a_x_01", kids=sites)])))


def test_blocks_are_east_and_north_of_the_base():
    # in the sector's frame the base is at (0,-1000000,0); turned by 90 degrees that is +x: east is +y, north is +z
    site = child("outpost_l_hub (Test Hub AB-1)", pos="0,-1000000,0", kids=[
        tile("landing_pad", 140, "0,0,50"), tile("landing_pad", 80, "30,0,0"), tile("guildhall", 80, "0,0,0", "0.96592583,0,0.25881905,0"),
        child("light", "objectcontainers/other.socpak")])
    (b,) = bases.layouts(cryxml.parse(binary(*planet_args(site))))
    assert (b["name"], b["pad"], b["loc"]) == ("Test Hub AB-1", 140, [1000000, 0, 0])
    kinds = {(k, s): (e, n, yaw) for k, s, e, n, yaw in b["blocks"]}
    assert kinds["landing_pad", 140] == (0, 50, 0)
    assert kinds["landing_pad", 80] == (30, 0, 0)
    assert kinds["guildhall", 80][2] in (30, 60) and len(kinds) == 3


def planet_args(*sites):
    tag, attrs, kids = planet(*sites)
    return (tag, attrs, *kids)


def test_only_named_bases_with_a_pad():
    pad = tile("landing_pad", 40, "0,0,0")
    got = bases.layouts(cryxml.parse(binary(*planet_args(
        child("cave_01", pos="0,-1000000,0", kids=[pad]), child("camp (Campsite)", pos="0,-1000000,0", kids=[tile("campsite", 20, "0,0,0")]),
        child("x (Kept)", pos="0,-1000000,0", kids=[pad])))))
    assert [b["name"] for b in got] == ["Kept"]


def socpak(xml, name="nyx1.xml", method=zipfile.ZIP_DEFLATED):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as z:
        z.writestr("nyx1/other.xml", b"<no/>")
        z.writestr(name, xml)
    return out.getvalue()


def game(tmp_path, data, enc=0, name=NAME):
    root = tmp_path / "StarCitizen" / "LIVE"
    (root / "Bin64").mkdir(parents=True, exist_ok=True)
    (root / "Data.p4k").write_bytes(v1([(name, data, 100, enc)]))
    return root / "Bin64" / "StarCitizen.exe"


def good():
    return socpak(binary(*planet_args(child("x (Kept)", pos="0,-1000000,0", kids=[tile("landing_pad", 40, "0,0,0")]))))


def test_read_once_then_from_the_cache(tmp_path, monkeypatch):
    exe, cache = game(tmp_path, good()), tmp_path / "bases.json"
    first = bases.load(exe, cache)
    assert first.error is None and [b["name"] for b in first.bases] == ["Kept"] and first.seconds is not None
    monkeypatch.setattr(archive, "read", lambda *a: pytest.fail("read again"))
    again = bases.load(exe, cache)
    assert again.bases == first.bases and again.seconds is None


def test_a_patched_game_is_read_again(tmp_path):
    exe, cache = game(tmp_path, good()), tmp_path / "bases.json"
    bases.load(exe, cache)
    game(tmp_path, socpak(b"<ObjectContainer/>  " * 1 + b" " * 50))
    assert bases.load(exe, cache).bases == []


@pytest.mark.parametrize("data,enc,name,error", [(b"x", 1, NAME, "encrypted"), (b"x", 0, OTHER, "missing"), (b"not a zip", 0, NAME, "unreadable")])
def test_what_cannot_be_read_is_said_and_remembered(tmp_path, monkeypatch, data, enc, name, error):
    exe, cache = game(tmp_path, data, enc, name), tmp_path / "bases.json"
    got = bases.load(exe, cache)
    assert (got.error, got.bases) == (error, [])
    monkeypatch.setattr(archive, "read", lambda *a: pytest.fail("read again"))
    assert bases.load(exe, cache).error == error


def test_no_archive_or_a_broken_cache(tmp_path):
    exe, cache = game(tmp_path, good()), tmp_path / "bases.json"
    cache.write_text("{broken")
    assert len(bases.load(exe, cache).bases) == 1
    (exe.parent.parent / "Data.p4k").unlink()
    assert bases.load(exe, cache).error == "missing"
    assert json.loads(cache.read_text())["bases"]            # a moved archive does not wipe what is known


# ---- in the app

def app(tmp_path, monkeypatch, replies, **options):
    from types import SimpleNamespace

    from scfm import core as module
    from scfm.ui.server import StatusHub
    asked = []

    def fake(exe, cache):
        asked.append((exe, cache))
        got = replies.pop(0)
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(module, "load_bases", fake)
    core = module.Core(StatusHub(), client_factory=None, bases_path=tmp_path / "bases.json", **options)
    return core, asked, lambda exe: core.on_report(SimpleNamespace(unsupported=(), pool=None, exe=exe, telemetry_ok=False))


def run_app(core, *steps):
    import asyncio

    async def go():
        for step in steps:
            await step()
            await asyncio.gather(*core._learned_saves)
        await core.aclose()
    asyncio.run(go())


def test_the_app_reads_the_bases_when_the_game_is_found(tmp_path, monkeypatch, caplog):
    caplog.set_level("INFO", "scfm")
    core, asked, report = app(tmp_path, monkeypatch, [bases.Loaded([{"name": "Kept"}], None, 1.25)])
    run_app(core, lambda: report("game.exe"))
    assert asked == [("game.exe", tmp_path / "bases.json")] and core.bases == [{"name": "Kept"}]
    assert "game files: 1 bases read in 1.2" in caplog.text


def test_the_app_says_why_it_has_no_bases(tmp_path, monkeypatch, caplog):
    caplog.set_level("INFO", "scfm")
    core, _, report = app(tmp_path, monkeypatch, [bases.Loaded([], "encrypted", .1), RuntimeError("no")])
    run_app(core, lambda: report("game.exe"), lambda: report("game.exe"))
    assert core.bases == [] and "encrypted" in caplog.text and "reading the base layouts failed" in caplog.text


def test_nothing_is_read_without_a_game_or_in_the_demo(tmp_path, monkeypatch):
    core, asked, report = app(tmp_path, monkeypatch, [])
    run_app(core, lambda: report(None))
    demo, asked2, report2 = app(tmp_path, monkeypatch, [], mock=True)
    run_app(demo, lambda: report2("game.exe"))
    assert asked == asked2 == []
