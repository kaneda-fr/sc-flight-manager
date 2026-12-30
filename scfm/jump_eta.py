"""How long the selected quantum jump will take, and where it goes, known before it starts.

The telemetry gives a jump's time and distance only once it is under way. When a target is selected, Game.log
gives the route's fuel cost, in the game's own units: proportional to the distance. So each jump teaches, per
ship class: units per Gm, the cruise speed, and the time it took. Saved in `<cache>/jumps.json`. Nothing is
estimated for a ship before its first jump, nor for a route of several jumps.

The target's name comes only as the jump starts, too. Game.log gives a number for the selected point, the start
and the cost: the first jump there teaches its name, found again by the number (scfm/places.py), else by the same
start and cost. A target chosen in the HUD instead of the map is not in the log.
For a base on the ground the telemetry names only its planet, and all the bases of a planet cost the same fuel:
its name comes from its number alone.

A target taken elsewhere writes no selection, but often a fuel request with its number, seconds before the jump
(2026-12-30). Looking at a target in the map writes one too, so it counts only once a jump starts.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
from pathlib import Path

from scfm.cargo import _read_json, _write
from scfm.places import PlaceBook

_SELECTED = "<Player Selected Quantum Target"
_LEGS = re.compile(r"New final index (\d+)")
_COST = re.compile(r"Successfully calculated route to \d+ fuel estimate (\d+(?:\.\d+)?)")
_POINT = re.compile(r"has selected point (\d+)")
_START = re.compile(r"Projected Start Location is (.+?) for route to destination")
_ASKED = re.compile(r"Player has requested fuel calculation to destination (\d+)")
_SURFACE = "Adding surface location"
_AROUND = "<Found Obstruction while Routing - Routing Around>"
_ARRIVED = "<Quantum Drive Arrived - Arrived at Final Destination>"
_OVER = ("CancelQuantumRoute>", "<Quantum Drive Arrived")
SAME_COST = .0001       # the same trip, 5 h apart: .00002; a station 30,000 km from its planet: .0016
HINT_S = 60.0           # a fuel request this long before a jump tells its target; 12 s in the one recorded
LEG_S = 120.0           # the next jump of the same route starts within: 33 s in the one recorded
ARRIVED_M = 10_000      # a jump left with less to go, or with 1 % of the way, has arrived: 2 km at most in 11 recorded
KEEP = 40               # jumps remembered per ship class
NEAR = .1               # a jump this close in distance is the same one
HOP_GM = .01            # shorter: around one planet, where the fuel no longer follows the distance (.37 and .47 of it, 2026-12-30)
HOP_PART = .25          # a hop goes at least this part of the distance its fuel stands for


def _positive(x) -> bool:
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def _route(r) -> bool:
    return isinstance(r, list) and len(r) == 3 and isinstance(r[0], str) and _positive(r[1]) and isinstance(r[2], str)


class JumpEta:
    def __init__(self, places: PlaceBook | None = None) -> None:
        self.places = places if places is not None else PlaceBook()
        self._ships: dict[str, dict] = {}       # class -> {units (per Gm), far (from a long jump), speed (Gm/s) | None, jumps [[gm, s]]}
        self._ship: str | None = None
        self._cost: float | None = None         # of the selected route
        self._asked, self._legs = False, 1
        self._state: str | None = None
        self._jump: dict | None = None
        self._point: str | None = None
        self._start: str | None = None
        self._chosen = False
        self._hint: tuple[str, float] | None = None     # the last fuel request's number, and when
        self._guessed = False                   # the target is that number, or the last jump's
        self._ended = 0.0                       # when the last jump did
        self._left: tuple[float, float] | None = None   # what the jump under way had to go: at first, now
        self._surface = False                   # the target is a base on the ground
        self._around = False                    # the route goes round an obstacle
        self._bound: str | None = None          # the base being flown to, from the jump on
        self._arrival: str | None = None

    def reset(self) -> None:
        self._cost, self._asked, self._state, self._jump = None, False, None, None
        self._point = self._start = None
        self._bound = self._arrival = self._hint = self._left = None
        self._drop()

    def _drop(self) -> None:
        self._chosen = self._surface = self._around = self._guessed = False

    @property
    def surface(self) -> bool:
        return self._surface or self._guessed and self.places.is_base(self._point)

    @property
    def target(self) -> tuple[bool, str | None]:
        """(a target was chosen in the map, its name when it is known)."""
        if not self._chosen:
            return False, None
        name = self.places.name(self._point)
        if name or self._surface or self._guessed:
            return True, name
        routes = self._ships.get(self._ship, {}).get("stops", [])
        names = {name for start, cost, name in routes
                 if self._cost and start == self._start and abs(cost / self._cost - 1) <= SAME_COST}
        return True, names.pop() if len(names) == 1 else None

    def place_name(self, point: str) -> str | None:
        return self.places.name(point)

    def base_name(self, point: str) -> str | None:
        """A ground base's name; a station has its own in the telemetry."""
        return self.places.name(point) if self.places.is_base(point) else None

    def take_arrival(self) -> str | None:
        """The number of the ground base the drive just arrived at, once."""
        arrival, self._arrival = self._arrival, None
        return arrival

    def line(self, line: str, live: bool = True, now: float = 0.0) -> None:
        """A Game.log line. `live`: just written; a target chosen in an old one may have been reached since."""
        self.places.line(line)
        if _SELECTED in line:
            self._cost, self._asked, self._legs = None, True, 1
            m = _POINT.search(line)
            self._point, self._start, self._chosen, self._surface = m and m.group(1), None, live, False
            self._around, self._bound, self._guessed, self._hint = False, None, False, None
        elif "requested fuel calculation" in line:
            if live and (m := _ASKED.search(line)):
                self._hint = m.group(1), now
        elif any(mark in line for mark in _OVER):
            if live and self._bound and _ARRIVED in line:       # the telemetry may have ended the jump already
                self._arrival = self._bound
            self._bound = None
            self._drop()
        elif self._asked and _AROUND in line:
            self._around = self._chosen
        elif self._asked and (m := _START.search(line)):
            self._start = m.group(1)
        elif self._asked and "CalculateRoute|" in line:
            if _SURFACE in line:
                self._surface = self._chosen
            if m := _LEGS.search(line):
                self._legs = int(m.group(1))
            elif m := _COST.search(line):
                self._cost, self._asked = float(m.group(1)) if self._legs <= 1 else None, False

    def observe(self, quantum: dict, ship: str | None, now: float = 0.0) -> bool:
        """The published quantum block. True when a jump taught something."""
        before = self._state
        learned = self._follow(quantum, ship, now)
        if self._state == "TRAVELING" and before not in (None, "TRAVELING"):
            hint, self._hint = self._hint, None
            if not self._chosen:
                there, point = quantum.get("destination"), None
                if hint and now - hint[1] <= HINT_S:
                    point = hint[0]
                elif now - self._ended <= LEG_S:
                    point = self._bound             # a route of several jumps
                if there and not self.places.is_planet(there):
                    point = None                    # the telemetry names another place
                self._bound = point
                if point:
                    self._point, self._chosen, self._guessed = point, True, True
        return learned

    def _follow(self, quantum: dict, ship: str | None, now: float) -> bool:
        if quantum.get("status") != "live":
            self._state = self._jump = self._left = None
            return False
        before, self._state = self._state, quantum.get("state")
        self._ship = ship or self._ship
        if self._state != "TRAVELING":
            jump, self._jump = self._jump, None
            if before == "TRAVELING":
                if self._bound and self._left and self._state is not None and self._left[1] <= max(self._left[0] * .01, ARRIVED_M):
                    self._arrival = self._bound     # the log does not always write it; kept for a next jump
                self._ended = now
                self._cost = self._left = None
                self._drop()
            return jump is not None and self._state is not None and self._learn(jump)
        metres, eta = quantum.get("remaining_distance_m"), quantum.get("eta_seconds")
        if _positive(metres):
            self._left = (self._left or (metres,))[0], metres
        if not (_positive(metres) and _positive(eta)):
            return False
        gm = metres / 1e9
        if self._jump is None and before not in (None, "TRAVELING") and self._ship and self._cost:
            self._jump = {"ship": self._ship, "cost": self._cost, "gm": gm, "s": eta, "points": [],
                          "name": quantum.get("destination"), "start": self._start, "point": self._point, "surface": self._surface}
            if not self._as_planned(self._jump):
                self._drop()
            elif self._surface:
                self._bound = self._point
        elif self._jump is not None and .35 <= gm / self._jump["gm"] <= .65:
            self._jump["points"] = [*self._jump["points"][:1], (gm, eta)]       # the first and the last
        return False

    def _part(self, jump: dict) -> float:
        """The jump's distance, as a part of the one its fuel stands for."""
        units = self._ships.get(jump["ship"], {}).get("units")
        return jump["gm"] * units / jump["cost"] if units else 1

    def _as_planned(self, jump: dict) -> bool:
        """False when another target was taken in the HUD since: the distance is not the chosen route's."""
        part, ship = self._part(jump), self._ships.get(jump["ship"], {})
        if not ship.get("far"):             # the rate itself comes from a hop, or from a version that did not say
            return HOP_PART <= part <= 1 / HOP_PART
        hop = jump["cost"] / ship["units"] < HOP_GM
        return (HOP_PART if hop else 1 - NEAR) <= part <= 1 + NEAR

    def _remember(self, jump: dict, name: str) -> None:
        if jump["start"]:
            ship = self._ships[jump["ship"]]
            others = [r for r in ship.get("stops", []) if (r[0], r[2]) != (jump["start"], name)]
            ship["stops"] = [*others, [jump["start"], jump["cost"], name]][-KEEP:]

    def _learn(self, jump: dict) -> bool:
        ship = self._ships.setdefault(jump["ship"], {"units": 0, "speed": None, "jumps": []})
        if abs(self._part(jump) - 1) <= NEAR and jump["name"] and not jump["surface"]:
            if jump["point"]:
                self.places.learn(jump["point"], jump["name"], "stop")
            self._remember(jump, jump["name"])
        if jump["gm"] >= HOP_GM or not ship.get("far"):
            ship["units"], ship["far"] = jump["cost"] / jump["gm"], jump["gm"] >= HOP_GM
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
                self._ships.setdefault(name, {"units": raw["units"], "far": raw.get("far") is True, "speed": speed if _positive(speed) else None,
                                              "jumps": jumps[-KEEP:],
                                              "stops": [r for r in raw.get("stops") or [] if _route(r)][-KEEP:]})


async def load_jumps(eta: JumpEta, path: Path | None) -> None:
    if path is not None:
        eta.merge_json(await asyncio.to_thread(_read_json, path))


async def save_jumps(eta: JumpEta, path: Path | None) -> None:
    if path is not None:
        await asyncio.to_thread(_write, path, json.dumps(eta.to_json(), indent=1))
