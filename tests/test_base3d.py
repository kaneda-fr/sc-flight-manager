"""The target base in 3D on the QUANTUM screen: the ground around it, and which base it is. Made-up data only."""
import array
import asyncio
import base64
import json
import math
import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_base_place import Trip
from test_gamedata import binary, child, game, planet_args, socpak, tile

from scfm.cargo import load_sizes, load_table
from scfm.core import Core
from scfm.gamedata import bases, terrain
from scfm.ship_art import size_of
from scfm.state.tri import Known
from scfm.ui.server import StatusHub, make_app

W, H = 512, 256


def rise(lat, lon):                                         # metres: a gentle, smooth planet
    return 2000 + 1500 * math.sin(lon) * math.cos(lat) + 800 * math.sin(2 * lat)


def dds(value=lambda lat, lon: rise(lat, lon) / .5 + 9000, w=W, h=H):
    q = array.array("H", (round(value((.5 - (j + .5) / h) * math.pi, (i + .5) / w * 2 * math.pi)) for j in range(h) for i in range(w)))
    head = b"DDS " + struct.pack("<IIII", 124, 0, h, w)
    return head.ljust(128, b"\0") + q.tobytes()


def at(lat, lon, up=None):
    r = terrain.RADIUS + (rise(lat, lon) if up is None else up)
    return [round(r * math.cos(lat) * math.cos(lon)), round(r * math.cos(lat) * math.sin(lon)), round(r * math.sin(lat))]


SITES = [at(math.radians(-60 + 10 * k), .4 * k) for k in range(13)]


def grid(ground):
    q = array.array("h")
    q.frombytes(base64.b64decode(ground))
    n = math.isqrt(len(q))
    assert n * n == len(q) and n == 2 * terrain.SPAN + 1
    return [q[i * n:(i + 1) * n] for i in range(n)]


def test_the_ground_is_measured_from_the_base_with_north_last_and_east_right():
    got = terrain.around(dds(), SITES)
    lat, lon, n = math.radians(0), .4 * 6, terrain.SPAN
    alt, ground = got[6]
    g = grid(ground)
    assert alt == pytest.approx(rise(lat, lon), abs=2) and abs(g[n][n]) <= 25
    d = n * terrain.STEP / terrain.RADIUS
    assert g[2 * n][n] - g[0][n] == pytest.approx(rise(lat + d, lon) - rise(lat - d, lon), abs=25)
    assert g[n][2 * n] - g[n][0] == pytest.approx(rise(lat, lon + d) - rise(lat, lon - d), abs=25)


@pytest.mark.parametrize("data, sites", [
    (b"", SITES), (dds()[:-2], SITES), (b"PNG " + dds()[4:], SITES),        # not the picture expected
    (dds(), SITES[:3]),                                                    # too few bases to know the scale
    (dds(lambda la, lo: 9000), SITES),                                     # flat
    (dds(lambda la, lo: 9000 + 5000 * math.sin(7 * lo + 3)), SITES),       # does not go with the bases' heights
])
def test_no_ground_rather_than_a_wrong_one(data, sites):
    assert terrain.around(data, sites) is None


def layout():                                               # the made-up sector is turned by 90 degrees
    pads = [child(f"base_{k} (Base {k})", pos=f"{loc[1]},{-loc[0]},{loc[2]}", kids=[tile("landing_pad", 60, "0,0,0")]) for k, loc in enumerate(SITES)]
    return socpak(binary(*planet_args(*pads)))


def test_the_ground_goes_with_the_layouts(tmp_path, monkeypatch):
    exe, cache = game(tmp_path, layout()), tmp_path / "bases.json"
    read = bases.archive.read
    monkeypatch.setattr(bases.archive, "read", lambda path, name: dds() if name == terrain.PLANET else read(path, name))
    got = bases.load(exe, cache)
    assert got.error is None and len(got.bases) == 13 and all(b["ground"] and b["alt"] for b in got.bases)
    assert bases.load(exe, cache).bases == got.bases


def test_no_ground_in_the_archive_keeps_the_layouts(tmp_path):
    got = bases.load(game(tmp_path, layout()), tmp_path / "bases.json")
    assert got.error is None and len(got.bases) == 13 and "ground" not in got.bases[0]


# ---- which base

def core():
    c = Core(StatusHub(), client_factory=None)
    c.bases = [{"name": "Demo Hub", "loc": [1, 2, 3], "pad": 60, "blocks": []}]
    return c


def arrived(monkeypatch, chosen=False, name="Demo Annex"):
    c = core()
    monkeypatch.setattr(c.places, "hubs", lambda: {"Demo Annex": "Demo Hub"})
    monkeypatch.setattr(c.jump_eta, "base_name", {"22": name}.get)
    c.base._point, c.jump_eta._chosen = "22", chosen
    return c


GONE = {"target": None, "target_set": False, "surface": False, "state": "IDLE", "locked": False}


@pytest.mark.parametrize("state", ["IDLE", "ALIGNING", "TRAVELING"])
def test_a_target_is_not_drawn_before_the_arrival(state):
    assert core().base3d(GONE | {"target": "Demo Hub", "target_set": True, "surface": True, "state": state}) is None


def test_only_a_base_with_a_known_layout_is_drawn(monkeypatch):
    assert arrived(monkeypatch, name="Demo Hub").base3d(GONE) == "Demo Hub"
    c = arrived(monkeypatch, name="Demo Outpost")
    assert c.base3d(GONE) is None and c.approaching(GONE) == "Demo Outpost"
    c = arrived(monkeypatch, name="Demo Hub")
    c.bases = c.bases * 2                                    # two of one name: which one is not known
    assert c.base3d(GONE) is None


def test_it_stays_from_the_arrival_to_the_landing():
    trip = Trip().fly()
    trip.see()
    assert trip.place.near == "22"
    trip.see(after=5000)
    assert trip.place.near is None


def test_the_page_asks_for_one_base():
    async def go():
        c = core()
        async with TestClient(TestServer(make_app(c.hub, on_base=c.layout))) as client:
            got = await client.get("/api/base", params={"name": "Demo Hub"})
            assert got.status == 200 and (await got.json())["pad"] == 60 and "loc" not in await got.json()
            assert (await client.get("/api/base", params={"name": "Other"})).status == 404
            assert (await client.get("/api/base")).status == 404
    asyncio.run(go())


def test_the_view_is_turned_with_the_heading_only_where_it_is_live():
    """Far from a planet the game leaves the heading at its last value; it gives an altitude only near one."""
    page = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")
    assert "num(v.heading) && num(v.altitude)" in page


def test_after_the_arrival_the_name_is_the_targets_not_its_hubs(monkeypatch):
    c = arrived(monkeypatch)
    assert c.base3d(GONE) == "Demo Hub"
    assert c.base3d(GONE | {"state": "TRAVELING"}) is None
    assert arrived(monkeypatch, chosen=True).base3d(GONE | {"target_set": True}) is None       # another target, not known by name


def test_what_is_left_of_the_calibration_is_not_a_new_target(monkeypatch):
    c, left = arrived(monkeypatch), GONE | {"target_set": True, "calibration_ratio": .3}      # as in the recorded descents
    assert c.approaching(left) == "Demo Annex" and c.base3d(left) == "Demo Hub"


def test_the_approach_is_from_the_arrival_to_the_landing_only(monkeypatch):
    c = arrived(monkeypatch)
    assert c.approaching(GONE) == "Demo Annex"
    assert c.approaching(GONE | {"state": "TRAVELING"}) is None
    assert c.approaching(GONE | {"locked": True}) == "Demo Annex"            # calibrated on the old target: seen for 15 s
    assert arrived(monkeypatch, chosen=True).approaching(GONE) is None        # bound for somewhere else
    trip = Trip().fly()
    trip.see()
    assert trip.place.near == "22"
    trip.see(landed=True)
    assert trip.place.near is None
    trip.see(landed=False)
    assert trip.place.near is None                                          # taking off is not an approach


def test_the_screen_is_renamed_on_approach():
    page = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")
    assert '"APPROACH TARGET"' in page


def test_the_ships_size_goes_with_the_base_so_that_the_page_can_tell_its_pads(monkeypatch):
    c = arrived(monkeypatch)
    c._ship_sizes = {"MISC_Hull_B": 71.0}
    assert c.ship_side(Known("MISC_Hull_B")) == c.ship_side(Known("MISC_Hull_B_PU_AI")) == 71.0
    assert c.ship_side(Known("MISC_Hull_X")) is None and c.ship_side(None) is None       # unknown: no colour, no guess


def test_the_packaged_sizes_cover_the_ships_with_cargo():
    sizes, holds = asyncio.run(load_sizes()), asyncio.run(load_table())
    assert sizes["CRUS_Intrepid"] == pytest.approx(23.1) and sizes["MISC_Hull_C"] == pytest.approx(91.2)
    assert [s for s in holds if size_of(s, sizes) is None] == ["ARGO_MOTH"]             # the source has no size for it


PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


def script(body):
    """Runs the page's own zoom and pad functions."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    part = PAGE[PAGE.index("const B3_ZOOM"):PAGE.index("const b3 = {")]
    out = subprocess.run(["node", "-e", part + body], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_zoom_goes_in_stays_four_seconds_and_comes_out_without_a_jump():
    got = script("""
      const z = []; for (let t = 0; t <= 3 * (2 * B3_ZOOM + B3_STAY + B3_AWAY); t += 50) z.push(b3Zoom(t));
      console.log(JSON.stringify({ z, still: b3Zoom(B3_ZOOM + 1), cycle: (2 * B3_ZOOM + B3_STAY + B3_AWAY) / 50, stay: B3_STAY }))""")
    z, n = got["z"], int(got["cycle"])
    assert got["stay"] == 4000 and z[0] == 0 and got["still"] == 1
    assert sum(x == 1 for x in z[:n]) * 50 == pytest.approx(4000, abs=100)
    assert max(abs(a - b) for a, b in zip(z, z[1:])) < .03 and z[:n] == pytest.approx(z[n:2 * n])


def test_a_pad_is_green_when_the_ship_fits_red_when_not_and_neither_when_unknown():
    assert script("console.log(JSON.stringify([[40, 71], [80, 71], [71, 71], [80, null]].map(a => padFits(...a))))") == [
        False, True, True, None]


def test_the_cockpits_script_can_be_read(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    for i, part in enumerate(re.findall(r"<script>(.*?)</script>", PAGE, re.S)):
        file = tmp_path / f"{i}.js"
        file.write_text(part, encoding="utf-8")
        out = subprocess.run(["node", "--check", str(file)], capture_output=True, text=True, timeout=20)
        assert out.returncode == 0, out.stderr[:2000]


def test_a_dark_screen_costs_nothing():
    """In SCM the screen is off but still laid out: offsetParent alone does not tell."""
    tick = PAGE[PAGE.index("function baseTick"):PAGE.index("function baseModel")]
    assert '!S.q.sec.classList.contains("off")' in tick
