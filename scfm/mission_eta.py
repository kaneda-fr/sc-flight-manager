"""Time left to finish the tracked delivery contract, published as `mission_eta`.

The game gives a time only during a quantum jump, for that jump. The rest is the player's own usual
time, learned from their deliveries: a whole objective (`leg`, from the one before), and the end of one
(`after`, from leaving quantum to the hand-over). Smoothed and saved in `<cache>/mission_eta.json`.
Until then, the two defaults below: guesses. The ETA is always shown as approximate.
"""
from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path

from scfm.cargo import _read_json, _write

LEG_S, AFTER_S = 900.0, 300.0           # guesses, until the player has made a delivery
ALPHA = 0.3                             # weight of a new sample
BOUNDS = {"leg": (60, 3600), "after": (20, 1800)}       # outside: a pause, or two objectives in one place


class _Seen:
    def __init__(self, done: int, now: float, clean: bool) -> None:
        self.done, self.since, self.clean = done, now, clean    # clean: `since` is when the objective began
        self.arrived: float | None = None                       # end of the last jump of this objective


class MissionEta:
    def __init__(self) -> None:
        self._usual = {"leg": (LEG_S, 0), "after": (AFTER_S, 0)}        # seconds, samples
        self._seen: dict[str, _Seen] = {}
        self._traveling = False
        self._watching = False          # the previous frame was live: what appears now has just begun
        self._status: dict | None = None

    def status(self) -> dict | None:
        return self._status

    def reset(self) -> None:
        self._seen, self._traveling, self._watching, self._status = {}, False, False, None

    def observe(self, missions: dict | None, tracked: dict | None, quantum: dict, now: float, live: bool) -> bool:
        """`live`: the log is read as it is written, not caught up with. True when something was learned."""
        active = {m["id"]: m for m in (missions or {}).get("active", [])
                  if m["legs"] and all(leg["action"] in ("pickup", "dropoff") for leg in m["legs"])}
        traveling = quantum.get("status") == "live" and quantum.get("state") == "TRAVELING"
        landed_from_jump, self._traveling = self._traveling and not traveling, traveling
        mission = self._tracked(active, tracked)
        learned = False
        watching, self._watching = self._watching and live, live
        for ended in (missions or {}).get("ended", []):         # its last objective and its end come together
            seen = self._seen.get(ended["id"])
            if seen is not None and ended["status"] == "complete" and ended["id"] not in active and watching:
                learned |= self._learn_objective(seen, now)
        self._seen = {key: seen for key, seen in self._seen.items() if key in active}
        for key, m in active.items():
            done, seen = sum(leg["done"] for leg in m["legs"]), self._seen.get(key)
            if seen is None:
                self._seen[key] = _Seen(done, now, watching)
            elif done != seen.done:
                if done == seen.done + 1 and watching:
                    learned |= self._learn_objective(seen, now)
                self._seen[key] = _Seen(done, now, watching)
        if mission is None:
            self._status = None
            return learned
        seen = self._seen[mission["id"]]
        if traveling:
            seen.arrived = None
        elif landed_from_jump:
            seen.arrived = now
        # After a reconnection the new log lists the contract with nothing done: the HUD's count still knows.
        # Not between two contracts of the same title, which it cannot tell apart.
        alike = sum(m["title"] == mission["title"] for m in active.values()) > 1
        completed = tracked.get("completed")
        done = seen.done if alike or type(completed) is not int else max(seen.done, completed)
        left = len(mission["legs"]) - done
        if left <= 0:
            self._status = None
            return learned
        leg, after, eta = self._usual["leg"][0], self._usual["after"][0], quantum.get("eta_seconds")
        if traveling and type(eta) in (int, float) and math.isfinite(eta) and eta >= 0:
            seconds, source = eta + after, "jump"
        elif traveling and self._status and self._status["mission_id"] == mission["id"]:
            return learned                  # a frame without the game's time: keep what was said
        elif seen.arrived is not None:
            seconds, source = max(after - (now - seen.arrived), 1), "approach"
        else:
            seconds, source = max(leg - (now - seen.since), after + 60), "usual"
        # whole minutes: one publish a minute, not one a frame
        self._status = {"mission_id": mission["id"], "minutes": math.ceil((seconds + (left - 1) * leg) / 60),
                        "source": source, "samples": self._usual["leg"][1]}
        return learned

    @staticmethod
    def _tracked(active: dict, tracked: dict | None) -> dict | None:
        """The log's contract that the HUD tracks: they share no id, only the title."""
        if not tracked or not tracked.get("title"):
            return None
        same = [m for m in active.values() if m["title"] == tracked["title"]]
        return next((m for m in same if sum(leg["done"] for leg in m["legs"]) == tracked.get("completed")),
                    same[0] if same else None)

    def _learn_objective(self, seen: _Seen, now: float) -> bool:
        learned = seen.clean and self._learn("leg", now - seen.since)
        return (seen.arrived is not None and self._learn("after", now - seen.arrived)) or learned

    def _learn(self, name: str, seconds: float) -> bool:
        low, high = BOUNDS[name]
        if not low <= seconds <= high:
            return False
        usual, samples = self._usual[name]
        self._usual[name] = (ALPHA * seconds + (1 - ALPHA) * usual if samples else seconds, samples + 1)
        return True

    def to_json(self) -> dict:
        return {name: list(value) for name, value in self._usual.items() if value[1]}

    def merge_json(self, data) -> None:
        for name, (low, high) in BOUNDS.items():
            row = data.get(name) if isinstance(data, dict) else None
            if isinstance(row, list) and len(row) == 2 and type(row[0]) in (int, float) and low <= row[0] <= high \
                    and type(row[1]) is int and row[1] > 0 and not self._usual[name][1]:
                self._usual[name] = (row[0], row[1])


async def load_eta(eta: MissionEta, path: Path | None) -> None:
    if path is not None:
        eta.merge_json(await asyncio.to_thread(_read_json, path))


async def save_eta(eta: MissionEta, path: Path | None) -> None:
    if path is not None:
        await asyncio.to_thread(_write, path, json.dumps(eta.to_json(), indent=1))
