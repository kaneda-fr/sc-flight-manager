"""The order of the stops of the tracked mission and of the missions that share a place with it,
published as `mission_route` (cockpit plan, WP46). Another mission's stop may come before the tracked one's.

The shortest way through every pickup and drop-off left, each pickup before its drop-off, from where the
player is, or was last at a station. Distances come from UEX. Without all of them the order has the fewest
stops and `approx` is true. The hold is not taken into account: that is HAUL's job (scfm/haul_route.py).
"""
from __future__ import annotations

import asyncio
import heapq
import logging
import math
from dataclasses import dataclass
from itertools import count

from scfm.haul_route import SAME_ORBIT_GM, RouteUnavailable, _current_hierarchy, _name, _same_orbit, _terminal_matches, uex_enabled

log = logging.getLogger(__name__)

PLACES, STEPS = 8, 16           # more than that is not ordered
_TRAIL = 32
_TIMEOUT_S = 15


@dataclass(frozen=True)
class _Step:
    mission: str
    pickup: bool
    place: str
    goods: str | None
    parcel: int | None          # its index in the mission's parcels
    needs: int                  # the steps to do before, as bits


def _linked(rows: list[dict]) -> list[dict]:
    """The tracked mission, then those that share a place with it; empty without any."""
    others = [r for r in rows if not r["tracked"] and any((r.get("shared") or {}).values())]
    return [*(r for r in rows if r["tracked"]), *others] if others else []


def _steps(rows: list[dict]) -> tuple[list[_Step], bool]:
    """What is left to do, and whether all of it has a known place."""
    steps, whole = [], True

    def add(row, pickup, place, goods, parcel=None, needs=0) -> int | None:
        nonlocal whole
        if not place or needs is None:
            whole = False
            return None
        steps.append(_Step(row["id"], pickup, place, goods, parcel, needs))
        return 1 << len(steps) - 1

    for row in rows:
        if row["parcels"]:
            for i, p in enumerate(row["parcels"]):
                if not p["dropped"]:
                    first = 0 if p["picked"] else add(row, True, p["from"], p["name"], i)
                    add(row, False, p["to"], p["name"], i, first)
            continue
        legs = [s for s in row.get("legs") or [] if s["action"]]
        pickups = [(s, 0 if s["done"] else add(row, True, s["place"], s["goods"])) for s in legs if s["action"] == "pickup"]
        for s in legs:
            if s["action"] == "dropoff" and not s["done"]:
                own = [bit for p, bit in pickups if s["goods"] and _name(p["goods"]) == _name(s["goods"])]
                bits = own or [bit for _, bit in pickups]       # which pickup is not said: after all of them
                add(row, False, s["place"], s["goods"], needs=None if None in bits else sum(bits))
    return steps, whole


def _shortest(start, sites: list, steps: list[_Step], distance) -> list[tuple[object, list[int]]]:
    """[(site, the steps done there)], in order. Between equal ways, the tracked mission's stops first."""
    def work(site, mask: int) -> tuple[int, list[int]]:
        did: list[int] = []
        while new := [i for i, s in enumerate(steps) if sites[i] == site and not mask >> i & 1 and s.needs & mask == s.needs]:
            did += new
            mask |= sum(1 << i for i in new)
        return mask, did

    goal, order, turn = (1 << len(steps)) - 1, list(dict.fromkeys(sites)), count()
    mask, did = work(start, 0)
    queue = [(0.0, next(turn), mask, start, ((start, did),) if did else ())]
    best = {(mask, start): 0.0}
    while queue:
        far, _, mask, here, path = heapq.heappop(queue)
        if mask == goal:
            return list(path)
        if far > best[mask, here]:
            continue
        for site in order:
            after, did = work(site, mask)
            total = far + distance(here, site)
            if did and total < best.get((after, site), math.inf):
                best[after, site] = total
                heapq.heappush(queue, (total, next(turn), after, site, (*path, (site, did))))
    return []


async def _distances(source, steps: list[_Step], here: list[str], trail: list[str]):
    """(start, the site of each step, distances by pair), or None when one of them is not known."""
    rows = {r["id"]: r for r in await source.terminals() if r.get("is_available_live") == 1 and type(r.get("id")) is int}
    matches = _terminal_matches(list(rows.values()))
    sites = [matches.get(_name(s.place)) for s in steps]
    start = next((matches[_name(p)] for names in (here, trail) for p in reversed(names) if _name(p) in matches), None)
    if start is None or None in sites:
        return None
    ends = sorted({start, *sites})
    pairs = [(a, b) for a in ends for b in ends if a < b]
    found = await asyncio.gather(*(source.distance(*pair) for pair in pairs))
    far = {}
    for (a, b), gm in zip(pairs, found, strict=True):
        if gm is None and _same_orbit(rows[a], rows[b]):
            gm = SAME_ORBIT_GM
        if gm is None:
            return None
        far[a, b] = far[b, a] = gm
    return start, sites, far


async def plan(rows: list[dict], here: list[str], trail: list[str], uex,
               hubs: dict[str, str] | None = None) -> dict | None:
    """`uex` None: do not ask it. None when no mission shares a place with the tracked one.
    `hubs`: the parts of a hub, one stop with its core (scfm/places.py)."""
    site = lambda place: _name((hubs or {}).get(place, place))
    linked = _linked(rows)
    steps, whole = _steps(linked)
    if not steps or len(steps) > STEPS or len({site(s.place) for s in steps}) > PLACES:
        return None
    known = None
    if uex is not None:
        try:
            async with asyncio.timeout(_TIMEOUT_S), uex.session() as source:
                known = await _distances(source, steps, here, trail)
        except (RouteUnavailable, TimeoutError):
            pass
    if known:
        start, sites, far = known
        path = await asyncio.to_thread(_shortest, start, sites, steps, lambda a, b: far.get((a, b), 0))
    else:
        sites = [site(s.place) for s in steps]
        start = next((site(p) for p in reversed(here) if site(p) in sites), None)
        path = await asyncio.to_thread(_shortest, start, sites, steps, lambda a, b: 1)
    missions = {r["id"]: {"n": None, "next": None, "parcels": [{"from": None, "to": None} for _ in r["parcels"]]} for r in linked}
    for n, (_, did) in enumerate(path, 1):
        for step in (steps[i] for i in did):
            mission = missions[step.mission]
            if mission["n"] is None:
                verb, link = ("Collect", "from") if step.pickup else ("Deliver", "to")
                mission.update(n=n, next=" ".join([verb, *([step.goods] if step.goods else []), link, step.place]))
            if step.parcel is not None:
                mission["parcels"][step.parcel]["from" if step.pickup else "to"] = n
    return {"approx": not (known and whole), "stops": [steps[did[0]].place for _, did in path], "missions": missions}


class MissionRoute:
    """Follows the hub: a new order when a linked mission, the place or the UEX setting changes."""

    def __init__(self, hub, uex, debounce: float = .5) -> None:
        self._hub, self._uex, self._debounce = hub, uex, debounce
        self._rows: list | None = None
        self._linked: list[dict] = []
        self._key: tuple | None = None
        self._trail: list[str] = []
        self._task: asyncio.Task | None = None

    async def run(self) -> None:
        queue = self._hub.subscribe()
        self._hub.publish(mission_route=None)
        try:
            while True:
                self._observe(await queue.get())
        finally:
            self._cancel()
            self._hub.unsubscribe(queue)

    def _cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _observe(self, snapshot: dict) -> None:
        here = _current_hierarchy(snapshot)
        if here and here != self._trail[-len(here):]:
            self._trail = [*(p for p in self._trail if p not in here), *here][-_TRAIL:]
        rows, before = snapshot.get("open_missions") or [], self._linked
        if rows is not self._rows:                          # telemetry frames repeat the same list
            self._rows, self._linked = rows, _linked(rows)
        hubs = snapshot.get("hubs") or {}
        key = (self._linked, here, uex_enabled(snapshot), hubs)
        if key == self._key:
            return
        self._key = key
        self._cancel()
        if self._linked != before and snapshot.get("mission_route") is not None:
            self._hub.publish(mission_route=None)           # its numbers are for other items
        if self._linked:
            self._task = asyncio.create_task(self._calculate(self._linked, here, list(self._trail), key[2], hubs))

    async def _calculate(self, rows: list[dict], here: list[str], trail: list[str], uex: bool,
                         hubs: dict[str, str]) -> None:
        await asyncio.sleep(self._debounce)
        try:
            route = await plan(rows, here, trail, self._uex if uex else None, hubs)
        except Exception:  # noqa: BLE001 - the order must not cost anything else
            log.exception("mission order failed")
            route = None
        if route != self._hub.snapshot().get("mission_route"):
            self._hub.publish(mission_route=route)
