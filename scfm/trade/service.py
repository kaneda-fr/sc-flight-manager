"""What to buy at the station the player is at, published as `trade` (trading plan).

It recalculates when the place, the wallet, the hold, the contract route or the settings
change, and every 10 minutes while buys are shown. `trade.status` is "none" (not at a trading station), "loading", "ok"
(`buys`) or "unavailable" (`message`; a failure is retried after a minute).

Trade cargo already aboard (`trade_cargo`) takes its room.

The app only advises: nothing here buys, sells or sends anything to the game or to UEX.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections.abc import Callable
from pathlib import Path

from scfm.auto_route import route_key
from scfm.haul_route import RouteUnavailable, _commodity_terminals, _current_hierarchy, uex_enabled

from . import advice
from .prices import load_commodities, load_prices

log = logging.getLogger(__name__)

_DEBOUNCE_S = 1.0
_RETRY_S = 60
_REFRESH_S = 600                 # prices are cached 30 min, their ages move on
_TIMEOUT_S = 29
BUDGET_SHARES = (0.25, 0.5, 1.0)
RANKS = ("hour", "run")


class _Blocked(Exception):
    """No advice can be given; the message says why. A change of the inputs lifts it."""


def _valid_share(value) -> bool:
    return type(value) in (int, float) and value in BUDGET_SHARES


def _contracts_active(missions: dict) -> bool:
    return any(c["kind"] == "cargo" and any(not leg["done"] for leg in c["legs"])
               for c in missions.get("active", []))


def _inputs(snapshot: dict) -> dict:
    """Everything but the place and the settings that the advice is calculated from."""
    cockpit = snapshot.get("cockpit") or {}
    missions = snapshot.get("missions") or {}
    haul = snapshot.get("haul_route") or {}
    wallet = (cockpit.get("values") or {}).get("uec_balance")
    contracts = _contracts_active(missions)
    # only a route calculated from the contracts as they are now
    route = (haul.get("route") or {}) if (
        contracts and haul.get("status") == "ok" and haul.get("key") == route_key(snapshot)) else None
    capacity = (missions.get("capacity") or {}).get("capacity_scu")
    if capacity is None:
        capacity = (snapshot.get("cargo") or {}).get("capacity_scu")
    return {
        "wallet": wallet if type(wallet) is int and wallet >= 0 else None,
        "capacity": capacity,
        "aboard": (snapshot.get("trade_cargo") or {}).get("loaded_scu") or 0,     # the ledger
        "contracts": contracts,
        "peak": None if route is None else route.get("peak_scu"),
        "stops": None if route is None else [s["place"] for s in route.get("stops", [])],
        # goes up when the price reader changes the prices: calculate again
        "prices": (snapshot.get("price_reader") or {}).get("revision") or 0,
    }


def _number(value: float) -> float:
    value = round(value, 3)
    return int(value) if value == int(value) else value


def _room(inputs: dict) -> float:
    """The hold left for trade cargo: contract cargo comes first."""
    if inputs["capacity"] is None:
        raise _Blocked("Hold capacity unknown.")
    if inputs["contracts"] and inputs["peak"] is None:
        raise _Blocked("No contract route yet: trade advice follows its stops.")
    # not the cargo log: the cockpit can no longer correct it, an old value would stay for good
    taken = (inputs["peak"] if inputs["contracts"] else 0) + inputs["aboard"]
    return _number(max(inputs["capacity"] - taken, 0))


class AutoTrade:
    def __init__(self, hub, uex, settings_path: Path | None, *, debounce: float = _DEBOUNCE_S,
                 retry: float = _RETRY_S, refresh: float = _REFRESH_S,
                 clock: Callable[[], float] = time.time) -> None:
        self._hub, self._uex, self._path = hub, uex, settings_path
        self._debounce, self._retry, self._clock = debounce, retry, clock
        self._refresh = refresh
        self._settings = {"budget_share": 0.5, "rank": "hour"}
        self._loaded = False
        self._lock = asyncio.Lock()             # settings: one load or save at a time
        self._key: str | None = None
        self._task: asyncio.Task | None = None
        self._last: dict = {}

    async def run(self) -> None:
        """Watch the hub until cancelled."""
        queue = self._hub.subscribe()
        try:
            async with self._lock:
                await self._load()
            self._publish(self._block("none"))
            while True:
                snapshot = await queue.get()
                try:
                    self._observe(snapshot)
                except Exception:  # noqa: BLE001 - trade advice must not cost anything else
                    log.exception("reading the status for trade advice failed")
        finally:
            self._cancel()
            self._hub.unsubscribe(queue)

    async def apply(self, op, value) -> dict:
        """The /api/trade operations; returns the settings. ValueError on a bad op or value."""
        if op == "budget" and _valid_share(value):
            name = "budget_share"
        elif op == "rank" and value in RANKS:
            name = "rank"
        else:
            raise ValueError("expected budget 0.25, 0.5 or 1.0, or rank hour or run")
        async with self._lock:
            await self._load()
            changed = self._settings[name] != value
            self._settings[name] = value
            if self._path is not None:
                try:
                    await asyncio.to_thread(_write, self._path, json.dumps(self._settings))
                except OSError as error:
                    log.warning("trade settings not saved: %s", error)
            settings = dict(self._settings)
        if changed and self._last:              # running: show the new setting at once
            status = "loading" if self._last["status"] == "ok" else self._last["status"]
            if name == "budget_share":          # the old amount is not the new share's
                settings_shown = {**settings, "budget_auec": None}
            else:
                settings_shown = settings
            self._publish({**self._last, **settings_shown, "status": status})
            self._observe(self._hub.snapshot())
        return settings

    async def _load(self) -> None:
        if self._loaded:
            return
        data = await asyncio.to_thread(_read, self._path) if self._path is not None else None
        if isinstance(data, dict):
            if _valid_share(data.get("budget_share")):
                self._settings["budget_share"] = data["budget_share"]
            if data.get("rank") in RANKS:
                self._settings["rank"] = data["rank"]
        self._loaded = True

    def _observe(self, snapshot: dict) -> None:
        hierarchy = _current_hierarchy(snapshot)
        key = (json.dumps([hierarchy, _inputs(snapshot), self._settings, uex_enabled(snapshot)], sort_keys=True)
               if hierarchy else None)
        if key == self._key:
            return
        self._key = key
        self._cancel()                          # at most one calculation, never a stale one
        if self._last.get("place") not in hierarchy:
            self._publish(self._block("none"))  # never show the previous place's buys
        if key is not None:
            self._task = asyncio.create_task(self._calculate(snapshot))

    def _cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _block(self, status: str, **fields) -> dict:
        return {"status": status, "place": None, **self._settings, "budget_auec": None,
                "room_scu": 0, "on_route": False, "buys": [], **fields}

    def _publish(self, block: dict) -> None:
        if block != self._last:
            self._last = block
            self._hub.publish(trade=block)

    async def _calculate(self, snapshot: dict) -> None:
        await asyncio.sleep(self._debounce)
        shown = False                           # this calculation's buys are up
        while True:
            try:
                async with asyncio.timeout(_TIMEOUT_S):
                    block = await self._advise(snapshot)
            except (RouteUnavailable, TimeoutError) as error:
                message = str(error) or "The UEX service did not respond in time."
            except Exception:  # noqa: BLE001 - trade advice must not cost anything else
                log.exception("trade advice calculation failed")
                message = "The trade advice could not be calculated."
            else:
                self._publish(block)
                if block["status"] != "ok":
                    return
                shown = True
                await asyncio.sleep(self._refresh)
                continue
            if shown:                           # a failed refresh: the rows stay up
                log.warning("trade advice not refreshed: %s", message)
            else:
                self._publish(self._block("unavailable", message=message,
                                          place=self._last.get("place")))
            await asyncio.sleep(self._retry)

    async def _advise(self, snapshot: dict) -> dict:
        hierarchy = _current_hierarchy(snapshot)
        inputs, settings = _inputs(snapshot), dict(self._settings)
        async with self._uex.session(timeout=20) as source:
            catalog = _commodity_terminals(await source.terminals())
            place, here = next(((name, rows) for name in reversed(hierarchy)
                                if (rows := advice.terminals_at(catalog, name))), (None, []))
            if not here:
                return self._block("none")
            budget = (None if inputs["wallet"] is None
                      else math.floor(inputs["wallet"] * settings["budget_share"]))
            known = {"place": place, "budget_auec": budget, "on_route": inputs["contracts"]}
            try:
                room = _room(inputs)
            except _Blocked as blocked:
                return self._block("unavailable", message=str(blocked), **known)
            known["room_scu"] = room
            # the same place's advice stays up while it is recalculated
            if self._last.get("place") != place or self._last["status"] not in ("ok", "loading"):
                self._publish(self._block("loading", **known))
            allowed = None
            if inputs["contracts"]:
                allowed = {advice.site_key(t) for stop in inputs["stops"]
                           for t in advice.terminals_at(catalog, stop)}
            offers = advice.best_places(advice.buys_here(
                prices=await load_prices(source), commodities=await load_commodities(source),
                terminals=catalog, here=here, allowed=allowed, room_scu=room, budget=budget,
                now=self._clock()))
            pairs = list(dict.fromkeys((o.origin, o.destination) for o in offers))
            found = await asyncio.gather(*(source.distance(*pair) for pair in pairs))
            buys = advice.finish(offers, dict(zip(pairs, found, strict=True)), catalog,
                                 settings["rank"])
        return self._block("ok", buys=buys, **known)


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
