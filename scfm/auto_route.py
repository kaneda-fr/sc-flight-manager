"""The cargo route, recalculated on its own and published as `haul_route` (cockpit plan, WP22).

It runs when the cargo contracts, the hold size or the quantum destination change. Moving does
not recalculate. `haul_route.status` is "none", "calculating" (the previous answer is kept
under it), "ok" (`route`), "over_capacity" (`capacity_scu`, `needed_scu`) or "unavailable"
(`message`, retried after a minute).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable

from scfm.haul_route import OverCapacity, RouteUnavailable, _current_hierarchy, uex_enabled

log = logging.getLogger(__name__)

_DEBOUNCE_S = 1.0
_RETRY_S = 60
_TRAIL_LIMIT = 32


def route_key(snapshot: dict) -> str | None:
    """A short hash of everything a route is calculated from; None with nothing left to carry."""
    missions = snapshot.get("missions") or {}
    if missions.get("status") != "ok":
        return None
    cargo = [c for c in missions.get("active", []) if c["kind"] == "cargo"]
    if not any(not leg["done"] for c in cargo for leg in c["legs"]):
        return None
    quantum = snapshot.get("quantum") or {}
    destination = (quantum.get("destination") if quantum.get("status") == "live"
                   and quantum.get("state") in ("ALIGNING", "TRAVELING") else None)
    fields = ("id", "action", "place", "from_pickup", "done", "scu_total", "scu_done")
    data = [[[c["id"], [[leg.get(f) for f in fields] for leg in c["legs"]]] for c in cargo],
            (missions.get("capacity") or {}).get("capacity_scu"), destination]
    return hashlib.sha1(json.dumps(data).encode()).hexdigest()[:12]


class AutoRoute:
    def __init__(self, hub, plan: Callable[[dict, tuple[str, ...]], Awaitable[dict]], *,
                 debounce: float = _DEBOUNCE_S, retry: float = _RETRY_S) -> None:
        self._hub, self._plan, self._debounce, self._retry = hub, plan, debounce, retry
        self._key: str | None = None
        self._uex = True
        self._task: asyncio.Task | None = None
        self._trail: list[str] = []             # places the player has been, latest last
        self._failed_at: list | None = None     # where the player was when a calculation failed
        self._last: dict = {"status": "none"}

    async def run(self) -> None:
        """Watch the hub until cancelled."""
        queue = self._hub.subscribe()
        self._publish(self._last)
        try:
            while True:
                self._observe(await queue.get())
        finally:
            self._cancel()
            self._hub.unsubscribe(queue)

    def _observe(self, snapshot: dict) -> None:
        here = _current_hierarchy(snapshot)
        for place in here:
            if place in self._trail:
                self._trail.remove(place)
            self._trail.append(place)
        del self._trail[:-_TRAIL_LIMIT]
        key = route_key(snapshot)
        # after a failure, a new place may be the station it was missing
        retry = self._failed_at is not None and bool(here) and here != self._failed_at
        uex = uex_enabled(snapshot)
        if key == self._key and uex == self._uex and not retry:
            return
        self._key, self._uex, self._failed_at = key, uex, None
        self._cancel()                          # at most one calculation, never a stale one
        if key is None:
            self._publish({"status": "none"})
        else:
            self._task = asyncio.create_task(self._calculate(key))

    def _cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _publish(self, block: dict) -> None:
        self._last = block
        self._hub.publish(haul_route=block)

    async def _calculate(self, key: str) -> None:
        await asyncio.sleep(self._debounce)
        while True:
            self._failed_at = None
            self._publish({**self._last, "status": "calculating", "key": key})
            snapshot = self._hub.snapshot()
            try:
                route = await self._plan(snapshot, tuple(self._trail))
            except OverCapacity as error:
                self._publish({"status": "over_capacity", "key": key,
                               "capacity_scu": error.capacity_scu, "needed_scu": error.needed_scu})
                return
            except RouteUnavailable as error:
                message = str(error)
            except Exception:  # noqa: BLE001 - the route must not cost anything else
                log.exception("cargo route calculation failed")
                message = "The cargo route could not be calculated."
            else:
                self._publish({"status": "ok", "key": key, "route": route,
                               "capacity_scu": route["capacity_scu"]})
                return
            self._failed_at = _current_hierarchy(snapshot)
            self._publish({"status": "unavailable", "key": key, "message": message})
            await asyncio.sleep(self._retry)
