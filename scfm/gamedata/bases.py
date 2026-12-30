"""The layout of Nyx I's bases: which block stands where, from the player's own game files.

The planet's object container (nyx1.socpak, a ZIP holding nyx1.xml) lists sectors > clusters > bases > tiles, each
with a position (metres) and a rotation (quaternion, w first) in its parent's frame; z is the planet's axis. That tree
and the meaning of the tile names were found by starorg-lab (github.com/voidput/starorg-lab, build_map_sites.py). The files give a tile's
place, angle and nominal size, not its outline or height.

The result stays in the app's cache, on the player's PC. It is made again when the archive changes (a patch).
"""
from __future__ import annotations

import io
import json
import logging
import math
import re
import struct
import time
import zipfile
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree as ET

from scfm.cargo import _read_json, _write
from scfm.gamedata import archive, cryxml, terrain
from scfm.telemetry.profile import channel_root

log = logging.getLogger(__name__)

VERSION = 2                     # 2: with the ground around each base
PLANET = "Data\\ObjectContainers\\PU\\system\\nyx\\nyx1.socpak"
_NAME = re.compile(r"\((.*)\)\s*(?:-\d+)?$")
_TILE = re.compile(r"tile_(?:[a-z]+_[a-z]_|encounter_)(.+?)_(\d+)m(?:_|$)")
_KIDS = "ChildObjectContainers/Child"


class Loaded(NamedTuple):
    bases: list[dict]
    error: str | None = None        # missing | encrypted | unreadable
    seconds: float | None = None    # None: from the cache


def load(exe: Path, cache: Path) -> Loaded:
    """The bases for the game at `exe`, read from its archive once per patch. Blocking: call it in a thread."""
    path = channel_root(Path(exe)) / "Data.p4k"
    try:
        st = path.stat()
    except OSError:
        return Loaded([], "missing")
    stamp, known = [str(path), st.st_size, st.st_mtime_ns], _read_json(cache)
    if isinstance(known, dict) and known.get("version") == VERSION and known.get("archive") == stamp and isinstance(known.get("bases"), list):
        return Loaded(known["bases"], known.get("error"))
    start, found, error = time.perf_counter(), [], None
    try:
        found = layouts(cryxml.parse(_member(archive.read(path, PLANET), "nyx1.xml")))
        _add_ground(path, found)
    except archive.Missing:
        error = "missing"
    except archive.Encrypted:
        error = "encrypted"
    except (archive.ArchiveError, ValueError, zipfile.BadZipFile) as e:
        log.warning("the game's layout file could not be read: %s", e)
        error = "unreadable"
    got = Loaded(found, error, time.perf_counter() - start)
    try:
        _write(cache, json.dumps({"version": VERSION, "archive": stamp, "error": error, "bases": found}))
    except OSError:
        log.warning("the base layouts could not be saved")
    return got


def _add_ground(path: Path, found: list[dict]) -> None:
    """Adds "alt" and "ground" (scfm/gamedata/terrain.py) to each base. The layouts are worth keeping without them."""
    try:
        ground = terrain.around(archive.read(path, terrain.PLANET), [b["loc"] for b in found])
    except (archive.ArchiveError, ValueError) as e:
        log.info("no ground around the bases: %s", type(e).__name__)
        return
    if ground is None:
        log.info("no ground around the bases: the height picture is not as expected")
        return
    for base, (alt, heights) in zip(found, ground):
        base["alt"], base["ground"] = alt, heights


def _member(pak: bytes, name: str) -> bytes:
    """One file of a socpak. Read by hand: zipfile refuses names that differ by their slashes in the two headers."""
    with zipfile.ZipFile(io.BytesIO(pak)) as z:
        info = next((i for i in z.infolist() if i.filename.replace("\\", "/").lower() == name), None)
    if info is None:
        raise archive.Missing(name)
    if info.flag_bits & 1:
        raise archive.Encrypted(name)
    try:
        at = info.header_offset + 30 + sum(struct.unpack_from("<HH", pak, info.header_offset + 26))
    except struct.error as e:
        raise ValueError("the layout file is cut") from e
    return archive.unpack(pak[at:at + info.compress_size], info.compress_type, info.file_size)


def _numbers(text: str | None, default: tuple) -> tuple:
    if not text:
        return default
    got = tuple(float(x) for x in text.split(","))
    if len(got) != len(default) or not all(map(math.isfinite, got)):
        raise ValueError(f"not a position: {text[:40]}")
    return got


def _turn(q: tuple, v: tuple) -> tuple:
    """`v` turned by the unit quaternion `q`."""
    w, *u = q
    t = [2 * c for c in _cross(u, v)]
    c = _cross(u, t)
    return tuple(v[i] + w * t[i] + c[i] for i in range(3))


def _then(a: tuple, b: tuple) -> tuple:
    """The rotation `b`, then `a`."""
    (w, *u), (s, *v) = a, b
    c = _cross(u, v)
    return (w * s - _dot(u, v), *(w * v[i] + s * u[i] + c[i] for i in range(3)))


def _cross(a, b) -> tuple:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def layouts(root: ET.Element) -> list[dict]:
    """The named bases that have a landing pad:
    {"name", "loc" (metres from the planet's centre), "pad" (its largest, metres), "blocks": [[kind, size, east, north, degrees]]}"""
    out: list[dict] = []
    todo = [(root, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.0))]
    while todo:
        node, at, turned = todo.pop()
        for child in node.findall(_KIDS):
            name = child.get("entityName") or ""
            here = tuple(a + b for a, b in zip(at, _turn(turned, _numbers(child.get("pos"), (0.0, 0.0, 0.0)))))
            q = _then(turned, _numbers(child.get("rot"), (1.0, 0.0, 0.0, 0.0)))
            if name.startswith(("sector_", "cluster_")):
                todo.append((child, here, q))
            elif (m := _NAME.search(name)) and (blocks := _blocks(child, here, q)):
                pads = [size for kind, size, *_ in blocks if kind == "landing_pad"]
                if pads:
                    out.append({"name": m.group(1), "loc": [round(x) for x in here], "pad": max(pads), "blocks": blocks})
    return sorted(out, key=lambda b: (b["name"], b["loc"]))


def _blocks(base: ET.Element, at: tuple, q: tuple) -> list[list]:
    flat = math.hypot(at[0], at[1])
    if flat < 1:
        return []               # on the axis there is no east
    east = (-at[1] / flat, at[0] / flat, 0.0)
    far = math.hypot(*at)
    north = _cross(tuple(x / far for x in at), east)
    out = []
    for tile in base.findall(_KIDS):
        file = (tile.get("name") or "").replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".socpak")
        if m := _TILE.match(file or tile.get("entityName") or ""):
            d = _turn(q, _numbers(tile.get("pos"), (0.0, 0.0, 0.0)))
            x = _turn(_then(q, _numbers(tile.get("rot"), (1.0, 0.0, 0.0, 0.0))), (1.0, 0.0, 0.0))
            angle = round(math.degrees(math.atan2(_dot(x, north), _dot(x, east)))) % 90      # a square: a quarter turn changes nothing
            out.append([m.group(1), int(m.group(2)), round(_dot(d, east)), round(_dot(d, north)), angle])
    return out
