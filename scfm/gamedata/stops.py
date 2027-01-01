"""Where the stations and cities around the planets stand, from the player's own game files.

A contract between two star systems has no word for its pickup, and only "Stanton System" for its delivery (2026-12-30).
Game.log still gives the position of each marker, in metres from the centre of its planet: the planet's file has the
station at that same position (Ruin Station: to the millimetre). Once the player is close, the marker is at a dock or a
hangar, up to 2.8 km away (Baijini Point, Ruin Station). In a city the marker is at the port: 9.1 km from
Lorville's origin.

Only the file names and the names the game shows are written here; the positions stay in the app's cache, on the player's PC.
"""
from __future__ import annotations

import json
import logging
import math
import time
import zipfile
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree as ET

from scfm.cargo import _read_json, _write
from scfm.gamedata import archive, cryxml
from scfm.gamedata.bases import _KIDS, _member, _numbers
from scfm.telemetry.profile import channel_root

log = logging.getLogger(__name__)

VERSION = 2
STATION_M, CITY_M = 5_000, 12_000
# the planet as scfm/places.py names it -> its file, and what to look for in it
_FILES = {
    "Hurston": ("stanton", "stanton1", {"rs_ext_hur-leo1": ("Everus Harbor", STATION_M), "lorville": ("Lorville", CITY_M)}),
    "Crusader": ("stanton", "stanton2", {"rs_ext_cru-leo1": ("Seraphim Station", STATION_M), "orison_all": ("Orison", CITY_M)}),
    "ArcCorp": ("stanton", "stanton3", {"rs_ext_arc-leo1": ("Baijini Point", STATION_M), "a18_city": ("Area18", CITY_M)}),
    "microTech": ("stanton", "stanton4", {"rs_ext_mic-leo1": ("Port Tressler", STATION_M), "newbab_all": ("New Babbage", CITY_M)}),
    "Bloom": ("pyro", "pyro3", {"rs_ext_pyro3_leo": ("Orbituary", STATION_M)}),
    "Terminus": ("pyro", "pyro6", {"rs_ext_pyro6_leo": ("Ruin Station", STATION_M)}),
}


class Loaded(NamedTuple):
    stops: dict[str, list]          # planet -> [[name, x, y, z, how near a marker must be]], metres
    error: str | None = None        # missing | encrypted | unreadable: of the last planet that failed
    seconds: float | None = None    # None: from the cache


def load(exe: Path, cache: Path) -> Loaded:
    """The stops for the game at `exe`, read from its archive once per patch. Blocking: call it in a thread."""
    path = channel_root(Path(exe)) / "Data.p4k"
    try:
        st = path.stat()
    except OSError:
        return Loaded({}, "missing")
    stamp, known = [str(path), st.st_size, st.st_mtime_ns], _read_json(cache)
    if isinstance(known, dict) and known.get("version") == VERSION and known.get("archive") == stamp and isinstance(known.get("stops"), dict):
        return Loaded(known["stops"], known.get("error"))
    start, found, error = time.perf_counter(), {}, None
    for planet, (system, code, wanted) in _FILES.items():
        try:
            pak = archive.read(path, f"Data\\ObjectContainers\\PU\\system\\{system}\\{code}.socpak")
            if rows := _stops(cryxml.parse(_member(pak, f"{code}.xml")), wanted):
                found[planet] = rows
        except archive.Missing:
            error = "missing"
        except archive.Encrypted:
            error = "encrypted"
        except (archive.ArchiveError, ValueError, zipfile.BadZipFile) as e:
            log.warning("the game's file of %s could not be read: %s", planet, e)
            error = "unreadable"
    got = Loaded(found, error, time.perf_counter() - start)
    try:
        _write(cache, json.dumps({"version": VERSION, "archive": stamp, "error": error, "stops": found}))
    except OSError:
        log.warning("the places of the stations could not be saved")
    return got


def _stops(root: ET.Element, wanted: dict[str, tuple[str, int]]) -> list[list]:
    out = []
    for child in root.findall(_KIDS):
        file = (child.get("name") or "").replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".socpak")
        if file in wanted:
            name, near = wanted[file]
            out.append([name, *(round(x) for x in _numbers(child.get("pos"), (0.0, 0.0, 0.0))), near])
    return out


def name(stops: dict[str, list], planet: str | None, at: tuple[float, float, float]) -> str | None:
    """The station or city at this position, metres from the planet's centre; None when none is there."""
    near = [(math.dist(at, row[1:4]), row[0]) for row in stops.get(planet, ()) if math.dist(at, row[1:4]) <= row[4]]
    return min(near)[1] if near else None
