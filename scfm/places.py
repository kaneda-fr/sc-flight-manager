"""What the game's numbers are called: its own list of places, learned from Game.log, one file per game server.

Game.log gives a selected target as a number only. The number is the place's on that server ("shard"), named as
the game is joined: the same after leaving and coming back, another one on another server (2026-12-27 and 28: two
runs on one server, five servers). Three sources name it: the bases listed as the ship comes near their planet, the
planets as they load, and the telemetry when a jump starts. Only the exact number on the same server gives a name.

`<cache>/places/<server>.json`: {"version", "server", "places": {number: {"name", "kind", ...}}}. What a later
version adds to a place is kept. No player, ship or mission is written there.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from scfm.cargo import _read_json, _write

KEEP_SERVERS = 200          # files read at the start, the latest first
KEEP_PLACES = 5000          # per server
_SERVER = re.compile(r"<Join PU> .*?shard\[([^\]]*)\]|<Update Shard Id> New Shard Id: ?(\S*?)\.?(?:\s|$)")
_FILE = re.compile(r"[A-Za-z0-9][\w.-]{0,79}", re.ASCII)
_BASE = re.compile(r"<InitializeSlotMetadata_Success> .*?\[([^\]]*?) \((.+?)\)\]\[(\d+)\]")
_PLANET = re.compile(r"> Planet '(\w+)' \(entity (\d+)\)")
_STANTON = re.compile(r"OOC_Stanton_\d[a-z]?_(\w+)")
_PLANETS = {"Microtech": "microTech", "nyx1": "Nyx I", "pyro1": "Pyro I", "pyro2": "Monox", "pyro3": "Bloom",
            "pyro4": "Pyro IV", "pyro5": "Pyro V", "pyro5a": "Ignis", "pyro5b": "Vatra", "pyro5c": "Adir",
            "pyro5d": "Fairo", "pyro5e": "Fuego", "pyro5f": "Vuur", "pyro6": "Terminus"}


def _is_server(name) -> bool:
    return isinstance(name, str) and name != "local_shard" and _FILE.fullmatch(name) is not None


def _planet(code: str) -> str | None:
    m = _STANTON.fullmatch(code)
    return _PLANETS.get(m.group(1), m.group(1)) if m else _PLANETS.get(code)


class PlaceBook:
    def __init__(self) -> None:
        self.servers: dict[str, dict[str, dict]] = {}
        self.server: str | None = None
        self._here: dict[str, dict] = {}        # the current server's; not kept while it is unknown
        self._changed: set[str] = set()

    @property
    def changed(self) -> bool:
        return bool(self._changed)

    def leave(self) -> None:
        """The log ended: the next one says which server it is on."""
        self.server, self._here = None, {}

    def line(self, line: str) -> None:
        if ("<Join PU>" in line or "<Update Shard Id>" in line) and (m := _SERVER.search(line)):
            self._join(m.group(1) or m.group(2))
        elif "<InitializeSlotMetadata_Success>" in line:
            if m := _BASE.search(line):
                self.learn(m.group(3), m.group(2), "base", type=m.group(1))
        elif "> Planet '" in line and (m := _PLANET.search(line)):
            if m.group(2) not in self._here and (name := _planet(m.group(1))):
                self.learn(m.group(2), name, "planet")

    def _join(self, server: str | None) -> None:
        if not _is_server(server):
            self.leave()
        elif server != self.server:
            self.server, self._here = server, self.servers.setdefault(server, {})

    def learn(self, number: str, name: str, kind: str, **more) -> None:
        place = self._here.get(number)
        if place is not None and place["name"] == name or place is None and len(self._here) >= KEEP_PLACES:
            return
        self._here[number] = {**(place or {}), "name": name, "kind": place["kind"] if place and "kind" in place else kind, **more}
        if self.server:
            self._changed.add(self.server)

    def name(self, number: str | None) -> str | None:
        place = self._here.get(number)
        return place["name"] if place else None

    def merge(self, server: str, places: dict) -> None:
        """What a file holds; what was learned since the start wins."""
        here = self.servers.setdefault(server, {})
        for number, place in places.items():
            here.setdefault(number, place)

    def take_changed(self) -> dict[str, str]:
        """server -> its file's text, once. A failed write is tried again with the next change."""
        texts = {s: json.dumps({"version": 1, "server": s, "places": self.servers[s]}, indent=1, ensure_ascii=False)
                 for s in self._changed}
        self._changed.clear()
        return texts


def _read(folder: Path) -> list[tuple[str, dict]]:
    def age(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0
    out = []
    for path in sorted(folder.glob("*.json"), key=age, reverse=True)[:KEEP_SERVERS]:
        data = _read_json(path)
        server = data.get("server") if isinstance(data, dict) else None
        places = data.get("places") if _is_server(server) and server == path.stem else None
        if isinstance(places, dict):
            out.append((server, {n: p for n, p in places.items() if n.isdecimal() and isinstance(p, dict)
                                 and isinstance(p.get("name"), str) and p["name"]}))
    return out


async def load_places(book: PlaceBook, folder: Path | None) -> None:
    if folder is not None:
        for server, places in await asyncio.to_thread(_read, folder):
            book.merge(server, places)


async def save_places(book: PlaceBook, folder: Path | None) -> None:
    if folder is not None:
        for server, text in book.take_changed().items():
            await asyncio.to_thread(_write, folder / f"{server}.json", text)
