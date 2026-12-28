"""The freight elevator the player uses, and the cargo of a contract called up with it, from Game.log.

The telemetry has nothing on it. Published as `cargo_lift`: `lift`, where the elevator is, and `calls`, per
mission, how many times cargo was called at the kiosk and whether all of it was; `loading`, whether the ship is
still where the last call was made. The game never says that a box is in the ship: "all called" is not "all on
board".

Elevators of other hangars are logged too, under names that several share: ours is the one that starts within
KIOSK_S of the player using a kiosk. After that only the next steps of its own move count. The kiosk line's
"Entities" is not a count: 0 when 400 SCU came up.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from scfm.cargo import _read_json, _write
from scfm.gamelog.events import Ended, ObjectiveState, parse_line
from scfm.gamelog.notices import _stamp

_PLATFORM = re.compile(r"\[(LoadingPlatform[^\]]*)\] Platform state changed to (\w+)")
_HANGAR = re.compile(r"_(Hangar[A-Za-z]+)")
KIOSK_S = 6.0           # measured: 1 to 4.3 s
CALL_S = 5.0            # from the call to the pickup objective; measured: 0 to 1 s
STALE_S = 1200.0        # the elevator is not shown for ever
AWAY_S = 120.0          # in the air for longer: the ship left. Measured: 64 s to move it inside the hangar
KEEP = 30               # missions remembered
STARTS = {"ClosingFrontGate": "lowering", "LoweringPlatform": "lowering", "RaisingPlatform": "raising"}
ENDS = {("lowering", "ClosedIdle"): "down", ("raising", "OpenIdle"): "up"}


class CargoLift:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._calls: dict[str, dict] = {}           # mission -> {"at": [log times of the calls], "all": bool}
        self.changed = False                        # `calls` differs from what was saved
        self.new_log()

    def new_log(self) -> None:
        """The game started again: only what was called for the contracts goes on."""
        self._used: float | None = None             # log time the kiosk was last used
        self._called: float | None = None           # ... and cargo called up
        self._hangar: str | None = None             # the kiosk's hangar, when its name gives one
        self._platform: str | None = None
        self._lift: str | None = None
        self._lift_until = 0.0
        self._aloft: float | None = None            # since when the ship is in the air

    def flying(self, aloft: bool, now: float) -> None:
        if not aloft:
            self._aloft = None
        elif self._aloft is None:
            self._aloft = now
        elif now - self._aloft > AWAY_S:
            self._lift = self._called = None

    def line(self, line: str, now: float, live: bool = True) -> None:
        """A Game.log line. `live`: just written; an old one says nothing about where the elevator is."""
        if "Freight Inventory Grid InventoryDataRequest" in line:
            self._used, self._hangar = _stamp(line), None
        elif "FreightElevatorUIProvider::FillUnstowRequest>" in line:
            m = _HANGAR.search(line)
            self._used = self._called = _stamp(line)
            self._hangar = m and m[1]
        elif "OnLoadingPlatformStateChanged>" in line:
            if live and (m := _PLATFORM.search(line)) and "_ShipElevator" not in m[1]:
                self._move(m[1], m[2], _stamp(line), now)
        elif "<ObjectiveUpserted>" in line or "<MissionEnded>" in line or "<EndMission>" in line:
            event = parse_line(line)
            if isinstance(event, Ended):
                self.changed |= self._calls.pop(event.mission_id, None) is not None
            elif isinstance(event, ObjectiveState) and event.objective_id.startswith("pickup_"):
                self._count(event, _stamp(line))

    def _count(self, event: ObjectiveState, at: float | None) -> None:
        if self._called is None or at is None or not 0 <= at - self._called <= CALL_S:
            return
        calls = self._calls.setdefault(event.mission_id, {"at": [], "all": False})
        if self._called not in calls["at"]:         # a line read again after a restart is the same call
            calls["at"].append(self._called)
            self.changed = True
        if event.completed != calls["all"] and self._called == max(calls["at"]):
            calls["all"], self.changed = event.completed, True
        while len(self._calls) > KEEP:
            del self._calls[next(iter(self._calls))]

    def _move(self, platform: str, state: str, at: float | None, now: float) -> None:
        start = STARTS.get(state)
        hangar = _HANGAR.search(platform)
        if start and self._used is not None and at is not None and 0 <= at - self._used <= KIOSK_S \
                and (self._hangar is None or hangar is None or hangar[1] == self._hangar):
            self._platform, self._lift, self._used = platform, start, None
        elif platform == self._platform and (self._lift, state) in ENDS:
            self._lift = ENDS[self._lift, state]
        else:
            return
        self._lift_until = now + STALE_S

    def status(self, now: float) -> dict:
        return {"lift": self._lift if now < self._lift_until else None, "loading": self._called is not None,
                "calls": {m: {"loads": len(c["at"]), "all": c["all"]} for m, c in self._calls.items()}}

    def to_json(self) -> dict:
        return {"calls": self._calls}

    def merge_json(self, data) -> None:
        calls = data.get("calls") if isinstance(data, dict) else None
        for mission, c in (calls.items() if isinstance(calls, dict) else ()):
            if isinstance(c, dict) and isinstance(c.get("at"), list) and c["at"] and type(c.get("all")) is bool \
                    and all(type(t) in (int, float) for t in c["at"]):
                self._calls.setdefault(mission, {"at": list(c["at"]), "all": c["all"]})


async def load_calls(lift: CargoLift, path: Path | None) -> None:
    if path is not None:
        lift.merge_json(await asyncio.to_thread(_read_json, path))


async def save_calls(lift: CargoLift, path: Path | None) -> None:
    if path is not None:
        await asyncio.to_thread(_write, path, json.dumps(lift.to_json(), indent=1))
