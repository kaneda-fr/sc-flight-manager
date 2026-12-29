"""How long the selected quantum jump will take, and where it goes, known before it starts.

The telemetry gives a jump's time and distance only once it is under way. When a target is selected, Game.log
gives the route's fuel cost, in the game's own units: proportional to the distance. So each jump teaches, per
ship class: units per Gm, the cruise speed, and the time it took. Saved in `<cache>/jumps.json`. Nothing is
estimated for a ship before its first jump, nor for a route of several jumps.

The target's name comes only as the jump starts, too. Game.log gives a number for the selected point (its own
in each session), the start and the cost: the first jump there teaches its name, found again by the number,
else by the same start and cost. A target chosen in the HUD instead of the map is not in the log.
For a base on the ground the telemetry names only its planet. Game.log names the bases around, with their
numbers, as the ship comes near the planet: the base's name comes from there, never from the telemetry.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
from pathlib import Path

from scfm.cargo import _read_json, _write

_SELECTED = "<Player Selected Quantum Target"
_LEGS = re.compile(r"New final index (\d+)")
_COST = re.compile(r"Successfully calculated route to \d+ fuel estimate (\d+(?:\.\d+)?)")
_POINT = re.compile(r"has selected point (\d+)")
_START = re.compile(r"Projected Start Location is (.+?) for route to destination")
_SURFACE = "Adding surface location"
_AROUND = "<Found Obstruction while Routing - Routing Around>"
_PLACE = re.compile(r"<InitializeSlotMetadata_Success> .*?\[[^\]]*? \((.+?)\)\]\[(\d+)\]")
_ARRIVED = "<Quantum Drive Arrived - Arrived at Final Destination>"
_OVER = ("CancelQuantumRoute>", "<Quantum Drive Arrived")
SAME_COST = .001        # the same trip, 5 h apart: 0.00002
KEEP = 40               # jumps remembered per ship class
NEAR = .1               # a jump this close in distance is the same one


def _positive(x) -> bool:
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def _route(r) -> bool:
    return isinstance(r, list) and len(r) == 3 and isinstance(r[0], str) and _positive(r[1]) and isinstance(r[2], str)


class JumpEta:
    def __init__(self) -> None:
        self._ships: dict[str, dict] = {}       # class -> {units (per Gm), speed (Gm/s) | None, jumps [[gm, s]]}
        self._ship: str | None = None
        self._cost: float | None = None         # of the selected route
        self._asked, self._legs = False, 1
        self._state: str | None = None
        self._jump: dict | None = None
        self._names: dict[str, str] = {}        # point number -> name, this game session
        self._point: str | None = None
        self._start: str | None = None
        self._chosen = False
        self.surface = False                    # the target is a base on the ground
        self._around = False                    # the route goes round an obstacle
        self._unnamed: dict | None = None       # the last jump to a base that had no name yet
        self._taught = False
        self._bound: str | None = None          # the base being flown to, from the jump on
        self._arrival: str | None = None

    def reset(self) -> None:
        self._cost, self._asked, self._state, self._jump = None, False, None, None
        self._point, self._start, self._unnamed = None, None, None
        self._bound = self._arrival = None
        self._drop()
        self._names.clear()

    def _drop(self) -> None:
        self._chosen = self.surface = self._around = False

    @property
    def target(self) -> tuple[bool, str | None]:
        """(a target was chosen in the map, its name when it is known)."""
        if not self._chosen:
            return False, None
        if self._point in self._names:
            return True, self._names[self._point]
        routes = self._ships.get(self._ship, {}).get("routes", [])
        names = {name for start, cost, name in routes
                 if self._cost and start == self._start and abs(cost / self._cost - 1) <= SAME_COST}
        return True, names.pop() if len(names) == 1 else None

    def place_name(self, point: str) -> str | None:
        return self._names.get(point)

    def take_arrival(self) -> str | None:
        """The number of the ground base the drive just arrived at, once."""
        arrival, self._arrival = self._arrival, None
        return arrival

    def line(self, line: str, live: bool = True) -> None:
        """A Game.log line. `live`: just written; a target chosen in an old one may have been reached since."""
        if _SELECTED in line:
            self._cost, self._asked, self._legs = None, True, 1
            m = _POINT.search(line)
            self._point, self._start, self._chosen, self.surface = m and m.group(1), None, live, False
            self._around, self._bound = False, None
        elif "<InitializeSlotMetadata_Success>" in line:
            if m := _PLACE.search(line):
                self._names[m.group(2)] = m.group(1)
                if self._unnamed and self._unnamed["point"] == m.group(2):
                    self._remember(self._unnamed, m.group(1))
                    self._unnamed, self._taught = None, True
        elif any(mark in line for mark in _OVER):
            if live and _ARRIVED in line:       # the telemetry may have ended the jump already
                self._arrival = self._bound
            self._bound = None
            self._drop()
        elif self._asked and _AROUND in line:
            self._around = self._chosen
        elif self._asked and (m := _START.search(line)):
            self._start = m.group(1)
        elif self._asked and "CalculateRoute|" in line:
            if _SURFACE in line:
                self.surface = self._chosen
            if m := _LEGS.search(line):
                self._legs = int(m.group(1))
            elif m := _COST.search(line):
                self._cost, self._asked = float(m.group(1)) if self._legs <= 1 else None, False

    def observe(self, quantum: dict, ship: str | None) -> bool:
        """The published quantum block. True when a jump taught something."""
        if quantum.get("status") != "live":
            self._state = self._jump = None
            return False
        taught, self._taught = self._taught, False
        return self._follow(quantum, ship) or taught

    def _follow(self, quantum: dict, ship: str | None) -> bool:
        before, self._state = self._state, quantum.get("state")
        self._ship = ship or self._ship
        if self._state != "TRAVELING":
            jump, self._jump = self._jump, None
            if before == "TRAVELING":
                self._cost = None
                self._drop()
            return jump is not None and self._state is not None and self._learn(jump)
        metres, eta = quantum.get("remaining_distance_m"), quantum.get("eta_seconds")
        if not (_positive(metres) and _positive(eta)):
            return False
        gm = metres / 1e9
        if self._jump is None and before not in (None, "TRAVELING") and self._ship and self._cost:
            self._jump = {"ship": self._ship, "cost": self._cost, "gm": gm, "s": eta, "points": [],
                          "name": quantum.get("destination"), "start": self._start, "point": self._point, "surface": self.surface}
            if not self._as_planned(self._jump):
                self._drop()
            elif self.surface:
                self._bound = self._point
        elif self._jump is not None and .35 <= gm / self._jump["gm"] <= .65:
            self._jump["points"] = [*self._jump["points"][:1], (gm, eta)]       # the first and the last
        return False

    def _as_planned(self, jump: dict) -> bool:
        """False when another target was taken in the HUD since: the distance is not the chosen route's."""
        units = self._ships.get(jump["ship"], {}).get("units")
        return not units or abs(jump["gm"] * units / jump["cost"] - 1) <= NEAR

    def _remember(self, jump: dict, name: str) -> None:
        if jump["start"]:
            ship = self._ships[jump["ship"]]
            others = [r for r in ship.get("routes", []) if (r[0], r[2]) != (jump["start"], name)]
            ship["routes"] = [*others, [jump["start"], jump["cost"], name]][-KEEP:]

    def _learn(self, jump: dict) -> bool:
        ship = self._ships.setdefault(jump["ship"], {"units": 0, "speed": None, "jumps": []})
        if self._as_planned(jump):
            name = self._names.get(jump["point"]) if jump["surface"] else jump["name"]
            self._unnamed = None if name else jump
            if name:
                if jump["point"]:
                    self._names[jump["point"]] = name
                self._remember(jump, name)
        ship["units"] = jump["cost"] / jump["gm"]
        if len(jump["points"]) == 2:
            (gm, s), (gm2, s2) = jump["points"]
            if s > s2 and gm > gm2:         # the longest jump is the one that surely reached its cruise speed
                ship["speed"] = max(ship["speed"] or 0, (gm - gm2) / (s - s2))
        others = [j for j in ship["jumps"] if abs(j[0] / jump["gm"] - 1) > NEAR / 2]
        ship["jumps"] = [*others, [jump["gm"], jump["s"]]][-KEEP:]
        return True

    @property
    def detour(self) -> bool:
        return self._around

    def route_gm(self) -> float | None:
        """The length of the chosen route, from its fuel cost; None before this ship's first jump."""
        ship = self._ships.get(self._ship)
        return self._cost / ship["units"] if self._chosen and self._cost and ship else None

    def seconds(self) -> float | None:
        ship = self._ships.get(self._ship)
        if ship is None or self._cost is None or self._state == "TRAVELING":
            return None
        gm, jumps = self._cost / ship["units"], sorted(ship["jumps"])
        near = min(jumps, key=lambda j: abs(j[0] - gm))
        if abs(near[0] / gm - 1) <= NEAR:
            return near[1] + ((gm - near[0]) / ship["speed"] if ship["speed"] else 0)
        shorter, longer = [j for j in jumps if j[0] < gm], [j for j in jumps if j[0] > gm]
        if shorter and longer:
            (a, s), (b, s2) = shorter[-1], longer[0]
            return s + (s2 - s) * (gm - a) / (b - a)
        if ship["speed"]:                   # cruise, plus what the longest jump spent speeding up and slowing down
            ramp = max(0, jumps[-1][1] - jumps[-1][0] / ship["speed"])
            if gm > ramp * ship["speed"]:
                return gm / ship["speed"] + ramp
        return None

    def to_json(self) -> dict:
        return {"ships": self._ships}

    def merge_json(self, data) -> None:
        ships = data.get("ships") if isinstance(data, dict) else None
        for name, raw in (ships.items() if isinstance(ships, dict) else ()):
            if not isinstance(raw, dict) or not _positive(raw.get("units")) or not isinstance(raw.get("jumps"), list):
                continue
            jumps = [j for j in raw["jumps"] if isinstance(j, list) and len(j) == 2 and all(map(_positive, j))]
            if jumps:
                speed = raw.get("speed")
                self._ships.setdefault(name, {"units": raw["units"], "speed": speed if _positive(speed) else None,
                                              "jumps": jumps[-KEEP:],
                                              "routes": [r for r in raw.get("routes") or [] if _route(r)][-KEEP:]})


async def load_jumps(eta: JumpEta, path: Path | None) -> None:
    if path is not None:
        eta.merge_json(await asyncio.to_thread(_read_json, path))


async def save_jumps(eta: JumpEta, path: Path | None) -> None:
    if path is not None:
        await asyncio.to_thread(_write, path, json.dumps(eta.to_json(), indent=1))
