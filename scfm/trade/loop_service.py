"""Trading loops, published as `trade_loops` (trading plan, "Multi-stop loops").

Proposals are searched at a trading station. The pinned loop is saved to disk, follows the
player from stop to stop, and gets fresh quantities for the stops left at each arrival, its
order unchanged.

The pinned loop holds the advice only: what is aboard is the ledger (`cargo.py`). Leaving a
stop where nothing was recorded takes its advice as done, as unconfirmed ledger events.

Distances: checked on the live UEX data of 2026-12-23, they depend only on the pair of orbits,
in either direction (8 pairs, 5 terminal pairs each), and UEX has none inside an orbit (15
pairs). So they are cached by orbit pair, same-orbit legs are estimated without asking, and a
search makes at most 40 new lookups: the rate limit is shared with the cargo route.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from scfm.haul_route import (SAME_ORBIT_GM, SAME_ORBIT_SECONDS, UEX_OFF, RouteUnavailable, _commodity_terminals,
                             _current_hierarchy, _flight_time, _location_services, _name, _same_orbit,
                             uex_enabled)

from . import advice, boxes, loops
from .cargo import OPS as CARGO_OPS
from .cargo import TradeCargo
from .prices import load_commodities, load_prices
from .service import _inputs, _read, _write

log = logging.getLogger(__name__)

_DEBOUNCE_S = 1.0
_RETRY_S = 60
_REFRESH_S = 600
_TIMEOUT_S = 29
_DISTANCE_S = 12 * 60 * 60
_LOOKUPS = 40               # new distance requests per calculation
_PROPOSALS = 5
_BY_STOP, _BY_PROFIT = 20, 10       # loops a distance is looked up for
_UNKNOWN_LEG = {"distance": None, "seconds": None, "source": "unavailable"}
_OPS = ("pin", "unpin", "skip")
_TERMINAL_FIELDS = ("id", "star_system_name", "orbit_name")     # all a saved loop needs


def _resell(market: loops.Market, path: list[int], trade: loops.Trade, pos: int, here: bool,
            closed: set) -> loops.Trade:
    """Cargo aboard at fresh prices. Its planned stop, when that is still ahead and buys it;
    else the best later buyer with room; none: it stays aboard and no station is named.
    `pos` is the first stop not left, `here` whether the player is at it."""
    n = len(path)
    if (pos <= trade.sell <= n and trade.sell not in closed
            and (quote := market.sells[path[trade.sell % n]].get(trade.commodity)) is not None):
        return trade._replace(price_sell=quote.price, age=max(trade.age, quote.age))
    stops = [j for j in range(max(pos, 1), n + 1) if j not in closed]
    if pos == 0 and here:
        stops.insert(0, 0)
    offers = [(found.price, -j, j, found.age) for j in stops
              if (found := market.sells[path[j % n]].get(trade.commodity)) and found.limit >= trade.quantity]
    if not offers:
        return trade._replace(sell=n + 1)
    price, _, sell, age = max(offers)
    return trade._replace(sell=sell, price_sell=price, age=max(trade.age, age))


def trade_ops(trade, loop_service, cargo=None) -> Callable:
    """The one /api/trade callback: loop and cargo operations, settings to the advice."""
    async def apply(op, value):
        if op in _OPS:
            return await loop_service.apply(op, value)
        if cargo is not None and op in CARGO_OPS:
            return await cargo.apply(op, value)
        return await trade.apply(op, value)
    return apply


def _planned(row: list) -> loops.Trade:
    """A saved line of the plan."""
    trade = loops.Trade(*row)
    return trade if trade.sizes is None else trade._replace(sizes=tuple(trade.sizes))


def _position(pin: dict) -> int:
    """The first stop not left: the number of stops when only the return is."""
    n = len(pin["stops"])
    return pin["current"] if pin["current"] is not None else (pin["next"] or n)


def view(pin: dict, ledger) -> tuple[dict, list, list]:
    """The pinned Loop from the advice and the ledger; also the advice left at the current stop
    as (sales, purchases): what leaving it without a record takes as done."""
    stops = pin["stops"]
    n = len(stops)
    lap, current, pos = pin["lap"], pin["current"], _position(pin)
    lots, _, moved = ledger.state()
    mine = [lot for lot in lots if (lot["tag"] or {}).get("run") == pin["run"]]
    lines = [{"sells": [], "buys": []} for _ in range(n)]
    done: set = set()                               # (stop, commodity) bought or recorded this lap
    profit, stale = 0, False

    for event in ledger.events:                     # what happened at each stop this lap
        tag = event["tag"] or {}
        if (tag.get("run"), tag.get("lap")) != (pin["run"], lap) or event["kind"] in ("clear", "set"):
            continue                                # a correction is shown on the line it changes
        stop = tag["stop"]
        effect = moved.get(event["seq"])
        if effect is None:
            continue
        commodity, scu, amount = event["commodity"], effect["scu"], effect["amount"]
        if event["kind"] == "buy":
            done.add((stop, commodity))
            target = pin["targets"].get(str(event["seq"]))
            sell_at = None if not target or target[0] is None else target[0] % n
            # advice taken as done names its sale or is not listed; a record always shows
            if scu <= 0 or (sell_at is None and not effect["recorded"]):
                continue
            lines[stop]["buys"].append({
                "commodity": commodity, "quantity_scu": scu, "price": loops._plain(amount / scu),
                "cost_auec": amount, "sell_at": sell_at, "age_days": 0, "recorded": effect["recorded"]})
        else:
            sources = [(t or {}) for t, _, _ in effect["parts"]]
            own = [(q, cost) for t, q, cost in effect["parts"] if (t or {}).get("run") == pin["run"]]
            if stop == 0 and current != 0:
                continue        # last lap's return: the card shows the return still to come
            if stop:            # and its profit belonged to that lap
                profit += sum(amount * q / scu - cost for q, cost in own) if scu else 0
            lines[stop]["sells"].append({
                "commodity": commodity, "quantity_scu": scu,
                "price": loops._plain(amount / scu) if scu else 0, "amount_auec": amount,
                "bought_at": next((t["stop"] for t in sources if t.get("run") == pin["run"]), None),
                "recorded": effect["recorded"]})

    # sales of the cargo aboard, where it is meant to go
    now_at_start = current == 0 and bool(lines[0]["sells"] or any(
        (pin["targets"].get(lot["id"]) or [None])[0] == 0 for lot in mine))
    advised_sales, unsold = [], {}
    for lot in mine:
        target = pin["targets"].get(lot["id"])
        sell = target[0] if target else None
        unit = lot["cost"] / lot["scu"]
        if sell is None or sell < pos or sell > n or sell in pin["skipped"]:
            entry = unsold.setdefault(lot["commodity"], [0, 0])
            entry[0] += lot["scu"]
            entry[1] += lot["cost"]
            continue
        price, age = target[1], target[2]
        if sell:            # a return being sold now is last lap's profit
            profit += lot["scu"] * (price - unit)
        stale = stale or age > advice.STALE_DAYS
        line = {"commodity": lot["commodity"], "quantity_scu": lot["scu"], "price": price,
                "amount_auec": round(lot["scu"] * price), "bought_at": lot["tag"]["stop"],
                "recorded": False}
        if sell == current:
            advised_sales.append((lot, line))
        lines[sell % n]["sells"].append(line)

    total: dict[str, float] = {}                    # aboard now, the loop's and the rest
    for lot in lots:
        total[lot["commodity"]] = total.get(lot["commodity"], 0) + lot["scu"]
    others: dict[str, float] = {}
    for lot in lots:
        if lot not in mine:
            others[lot["commodity"]] = others.get(lot["commodity"], 0) + lot["scu"]
    for commodity, quantity in sorted(others.items()):
        offer = pin["offers"].get(commodity)
        if offer and pos <= offer[0] <= n and offer[0] not in pin["skipped"]:
            lines[offer[0] % n]["sells"].append({
                "commodity": commodity, "quantity_scu": loops._plain(quantity), "price": offer[1],
                "amount_auec": round(quantity * offer[1]), "bought_at": None, "recorded": False})

    # stops left behind: the load as it was on leaving (a skipped one carries the one before)
    loads: list[dict] = [{} for _ in range(n)]
    for stop in range(pos):
        loads[stop] = pin["loads"].get(str(stop), loads[stop - 1] if stop else {})

    # and ahead: sell, then buy what still fits
    aboard = dict(total)
    purchases, sales = [], {}
    for stop in range(pos, n):
        for lot in mine:                            # planned sales of the cargo aboard
            target = pin["targets"].get(lot["id"])
            if target and target[0] == stop and stop not in pin["skipped"]:
                aboard[lot["commodity"]] -= lot["scu"]
        for commodity, quantity in sales.pop(stop, ()):
            aboard[commodity] -= quantity
        for row in pin["plan"]:
            commodity, buy, sell, quantity, price_buy, price_sell, age, sizes, max_box = _planned(row)
            if buy != stop or (stop, commodity) in done or stop in pin["skipped"] or sell in pin["skipped"]:
                continue
            room = math.floor(pin["capacity"] - sum(aboard.values()))
            quantity = loops._plain(boxes.fit(sizes, min(quantity, room)) if room < quantity else quantity)
            if quantity <= 0:
                continue
            aboard[commodity] = aboard.get(commodity, 0) + quantity
            sales.setdefault(sell, []).append((commodity, quantity))
            profit += quantity * (price_sell - price_buy)
            stale = stale or age > advice.STALE_DAYS
            lines[stop]["buys"].append({
                "commodity": commodity, "quantity_scu": quantity, "price": price_buy,
                "cost_auec": round(quantity * price_buy), "sell_at": sell % n, "age_days": round(age, 1),
                "recorded": False, "boxes": boxes.boxes(sizes, quantity), "max_box": max_box})
            if stop == current:
                purchases.append((commodity, quantity, price_buy, sell, price_sell, age))
            if not (sell == n and now_at_start):
                lines[sell % n]["sells"].append({
                    "commodity": commodity, "quantity_scu": quantity, "price": price_sell,
                    "amount_auec": round(quantity * price_sell), "bought_at": stop, "recorded": False})
        loads[stop] = {c: max(q, 0) for c, q in aboard.items()}

    loop = loops.summary(
        pin["id"], [s["place"] for s in stops], list(zip(lines, loads, strict=True)),
        [s["leg"] for s in stops], [s["services"] for s in stops], pin["capacity"], profit=profit,
        stale=stale, unsold=[{"commodity": c, "scu": loops._plain(q), "cost_auec": cost}
                             for c, (q, cost) in unsold.items()])
    return loop, advised_sales, purchases


class AutoLoops:
    def __init__(self, hub, uex, path: Path | None, *, debounce: float = _DEBOUNCE_S,
                 retry: float = _RETRY_S, refresh: float = _REFRESH_S, lookups: int = _LOOKUPS,
                 clock: Callable[[], float] = time.time, cargo: TradeCargo | None = None) -> None:
        self._hub, self._uex, self._path = hub, uex, path
        self._cargo = cargo if cargo is not None else TradeCargo(hub, uex, None, clock=clock)
        self._cargo.loop = self
        self._debounce, self._retry, self._refresh = debounce, retry, refresh
        self._lookups, self._clock = lookups, clock
        self._distances: dict[tuple, tuple[float, float]] = {}
        self._lock = self._cargo.lock           # the ledger and the pinned loop, one at a time
        self._loaded = False
        self._pin: dict | None = None
        self._proposals: dict[str, dict] = {}   # id -> what pinning it saves
        self._loops: list[dict] = []
        self._status, self._message = "none", None
        self._here: str | None = None           # the station the proposals start from
        self._key = self._refresh_key = None
        self._paused = False
        self._prices = 0                        # the price reader's revision last seen
        self._search: asyncio.Task | None = None
        self._update: asyncio.Task | None = None
        self._last: dict = {}

    # ---- the loop ----

    async def run(self) -> None:
        """Watch the hub until cancelled."""
        queue = self._hub.subscribe()
        try:
            async with self._lock:
                await self._load()
            self._publish()
            while True:
                snapshot = await queue.get()
                try:
                    async with self._lock:
                        await self._observe(snapshot)
                except Exception:  # noqa: BLE001 - trade loops must not cost anything else
                    log.exception("reading the status for trade loops failed")
        finally:
            for task in (self._search, self._update):
                if task is not None:
                    task.cancel()
            self._hub.unsubscribe(queue)

    async def apply(self, op, value) -> dict:
        """pin / unpin / skip; returns the pinned id and progress. ValueError when refused."""
        async with self._lock:
            await self.sync()
            if op == "pin":
                proposal = self._proposals.get(value) if isinstance(value, str) else None
                if proposal is None:
                    raise ValueError("unknown loop")
                here = self._stop_at(proposal, _current_hierarchy(self._hub.snapshot()))
                self._pin = {**json.loads(json.dumps(proposal)), "run": uuid.uuid4().hex,
                             "current": 0 if here == 0 else None, "next": 1, "lap": 1, "left": None,
                             "targets": {}, "offers": {}, "loads": {}, "skipped": [], "epoch": 0,
                             "dirty": bool(self._cargo.ledger.lots)}     # where to sell it
            elif op == "unpin":
                self._pin = None                    # the ledger stays
            elif op == "skip" and self._pin is not None:
                self._skip()
            else:
                raise ValueError("expected pin, unpin or skip with a pinned loop")
            await self._save_all()
            await self.sync()
            pin = self._pin or {}
            return {"pinned": pin.get("id"), "current": pin.get("current"), "next": pin.get("next"),
                    "lap": pin.get("lap", 0)}

    async def sync(self) -> None:
        """Take in the latest status. The lock is held."""
        await self._load()
        await self._observe(self._hub.snapshot())

    async def _observe(self, snapshot: dict) -> None:
        hierarchy = _current_hierarchy(snapshot)
        inputs = _inputs(snapshot)
        trade = snapshot.get("trade") or {}
        share = trade.get("budget_share", 0.5)
        rank = trade.get("rank", "hour")
        context = {"hierarchy": hierarchy, "capacity": inputs["capacity"], "wallet": inputs["wallet"],
                   "budget": None if inputs["wallet"] is None else math.floor(inputs["wallet"] * share),
                   "other": {x["commodity"]: x["scu"]
                             for x in (snapshot.get("trade_cargo") or {}).get("aboard", [])},
                   "rank": rank, "uex": uex_enabled(snapshot), "prices": inputs["prices"]}
        self._paused = inputs["contracts"]
        if inputs["prices"] != self._prices:
            self._prices = inputs["prices"]
            if self._pin is not None:
                self._touch()           # new prices: fresh quantities for the stops left
        if hierarchy and not inputs["contracts"] and self._pin is not None:
            if self._move(hierarchy):
                await self._save_all()
        self._plan_update(context, inputs["contracts"])
        self._plan_search(context, inputs["contracts"])
        self._publish()

    # ---- the ledger's side ----

    def tag(self) -> dict | None:
        """Where a record made now belongs in the pinned loop."""
        pin = self._pin
        if pin is None or pin["current"] is None or self._paused:
            return None
        return {"run": pin["run"], "lap": pin["lap"], "stop": pin["current"]}

    def advised(self) -> list[tuple[str, str, float, float]]:
        """(kind, commodity, scu, price) of the advice left at the current stop."""
        if self._pin is None or self._pin["current"] is None or self._paused:
            return []
        _, sales, purchases = view(self._pin, self._cargo.ledger)
        return ([("sell", line["commodity"], line["quantity_scu"], line["price"]) for _, line in sales]
                + [("buy", commodity, scu, price) for commodity, scu, price, *_ in purchases])

    def bought(self, commodity: str, lot: str) -> None:
        """A recorded purchase takes the sale the advice had for it, until recalculated."""
        pin = self._pin
        if self.tag() is None:
            return
        for trade in map(_planned, pin["plan"]):
            if trade.commodity == commodity and trade.buy == pin["current"]:
                pin["targets"][lot] = [trade.sell, trade.price_sell, trade.age]
                return

    def assumption_undone(self, tag: dict) -> None:
        """The stop was left with what is aboard now: its card shows that load."""
        pin = self._pin
        if pin is None or (tag["run"], tag["lap"]) != (pin["run"], pin["lap"]):
            return
        pin["loads"] = {k: v for k, v in pin["loads"].items() if int(k) < tag["stop"]}
        pin["loads"][str(tag["stop"])] = self._load_aboard()

    def _load_aboard(self) -> dict:
        load: dict[str, float] = {}
        for lot in self._cargo.ledger.lots:
            load[lot["commodity"]] = loops._plain(load.get(lot["commodity"], 0) + lot["scu"])
        return load

    async def cargo_changed(self) -> None:
        if self._pin is not None:
            self._touch()
            await self._save()
        await self._observe(self._hub.snapshot())

    def _touch(self) -> None:
        """To recalculate; an answer being worked out is out of date."""
        self._pin["dirty"] = True
        self._pin["epoch"] += 1

    # ---- following the pinned loop ----

    @staticmethod
    def _stop_at(pin: dict, hierarchy: list) -> int | None:
        for place in reversed(hierarchy):
            for index, stop in enumerate(pin["stops"]):
                if _name(place) in stop["names"]:
                    return index
        return None

    def _move(self, hierarchy: list) -> bool:
        """True when the progress changed."""
        pin = self._pin
        n = len(pin["stops"])
        here, current, ahead = self._stop_at(pin, hierarchy), pin["current"], pin["next"]
        if here is not None and here == current:
            return False
        if here == ahead:
            if current is not None:
                self._depart()
            pin.update(current=here, next=(here + 1) % n, left=None)
            if here == 0:
                self._new_lap()
            self._touch()
            return True
        new = here if here is not None and here == pin["left"] else None     # landed again
        if new == current:
            return False
        if current is not None:
            self._depart()
        pin["current"] = new
        if new is not None:
            self._touch()           # an UNDO since leaving may change the advice here
        return True

    def _depart(self) -> None:
        """Leaving the current stop: with nothing recorded there, its advice is done."""
        pin, ledger = self._pin, self._cargo.ledger
        tag = {"run": pin["run"], "lap": pin["lap"], "stop": pin["current"]}
        _, sales, purchases = view(pin, ledger)
        if not any(e["tag"] == tag and not e["auto"] for e in ledger.events):
            departure = uuid.uuid4().hex
            for lot, line in sales:
                ledger.add("sell", commodity=lot["commodity"], scu=lot["scu"], amount=line["amount_auec"],
                           place=pin["stops"][tag["stop"]]["place"], tag=tag, lot=lot["id"], departure=departure)
            for commodity, scu, price, sell, price_sell, age in purchases:
                lot = ledger.add("buy", commodity=commodity, scu=scu, amount=round(scu * price),
                                 place=pin["stops"][tag["stop"]]["place"], confirmed=False, tag=tag,
                                 departure=departure)
                pin["targets"][lot] = [sell, price_sell, age]
        elif any(pin["targets"].get(lot["id"], [None])[0] == tag["stop"] for lot, _ in sales):
            self._touch()                           # not all sold here: another buyer
        pin["loads"][str(tag["stop"])] = self._load_aboard()
        pin["left"], pin["current"] = pin["current"], None
        self._cargo.publish()

    def _new_lap(self) -> None:
        pin = self._pin
        n = len(pin["stops"])
        pin["lap"] += 1
        pin["skipped"], pin["loads"] = [], {}
        held = {lot["id"] for lot in self._cargo.ledger.lots}
        pin["targets"] = {lot: [0 if t[0] == n else t[0], *t[1:]]      # the return is now
                          for lot, t in pin["targets"].items() if lot in held}
        pin["offers"] = {c: [0 if t[0] == n else t[0], t[1]] for c, t in pin["offers"].items()}

    def _skip(self) -> None:
        pin = self._pin
        n = len(pin["stops"])
        skipped = pin["next"]
        if skipped == 0:                            # past the start: what is left of the lap too
            if pin["current"] is not None:
                self._depart()
            self._new_lap()
            # the return's cargo is still aboard
            pin["targets"] = {lot: t for lot, t in pin["targets"].items() if t[0] != 0}
            pin["offers"] = {}
        else:
            pin["skipped"].append(skipped)
            pin["targets"] = {lot: t for lot, t in pin["targets"].items() if t[0] != skipped}
        pin.update(next=(skipped + 1) % n, left=None)
        self._touch()

    # ---- tasks ----

    def _key_of(self, pin: dict) -> tuple:
        return (pin["run"], pin["lap"], pin["current"], pin["next"], pin["epoch"], self._cargo.ledger.version)

    def _plan_update(self, context: dict, contracts: bool) -> None:
        pin = self._pin
        key = (None if pin is None or contracts or not pin["dirty"] or context["capacity"] is None
               or not context["uex"]
               or not context["hierarchy"]       # no live wallet: no budget to size buys with
               else self._key_of(pin))
        if key == self._refresh_key:
            return
        self._refresh_key = key
        if self._update is not None:
            self._update.cancel()
        self._update = None if key is None else asyncio.create_task(self._refresh_pin(key, context))

    def _plan_search(self, context: dict, contracts: bool) -> None:
        hierarchy = context["hierarchy"]
        key = (json.dumps([context, contracts], sort_keys=True) if hierarchy else None)
        if key == self._key:
            return
        self._key = key
        if self._search is not None:
            self._search.cancel()               # its result is never published
            self._search = None
        if contracts:
            self._clear("paused")
        elif key is None or self._here not in hierarchy:
            self._clear("none")                 # never show another place's loops
        if key is not None and not contracts and not context["uex"]:
            self._clear("unavailable", UEX_OFF)
        elif key is not None and not contracts:
            self._search = asyncio.create_task(self._propose(context))

    def _clear(self, status: str, message: str | None = None) -> None:
        self._status, self._message, self._here = status, message, None
        self._loops, self._proposals = [], {}

    async def _propose(self, context: dict) -> None:
        await asyncio.sleep(self._debounce)
        while True:
            try:
                async with asyncio.timeout(_TIMEOUT_S):
                    await self._find(context)
            except (RouteUnavailable, TimeoutError) as error:
                message = str(error) or "The UEX service did not respond in time."
            except Exception:  # noqa: BLE001 - trade loops must not cost anything else
                log.exception("trade loop search failed")
                message = "The trade loops could not be calculated."
            else:
                self._publish()
                if self._status != "ok":
                    return
                await asyncio.sleep(self._refresh)
                continue
            if self._status != "ok":            # a failed refresh keeps the loops up
                self._clear("unavailable", message)
                self._publish()
            await asyncio.sleep(self._retry)

    async def _find(self, context: dict) -> None:
        capacity, budget = context["capacity"], context["budget"]
        other = context["other"]
        free = None if capacity is None else max(capacity - sum(other.values()), 0)
        async with self._uex.session(timeout=20) as source:
            catalog = _commodity_terminals(await source.terminals())
            name, here = next(((n, rows) for n in reversed(context["hierarchy"])
                               if (rows := advice.terminals_at(catalog, n))), (None, []))
            if not here:
                self._clear("none")
                return
            if capacity is None:
                self._clear("unavailable", "Hold capacity unknown.")
                return
            if self._status != "ok" or self._here != name:
                self._clear("loading")
                self._publish()
            prices, commodities = await load_prices(source), await load_commodities(source)

            def work():
                market = loops.build_market(prices, commodities, catalog,
                                            here[0].get("star_system_name"), self._clock())
                start = market.index(advice.site_key(here[0]))
                if start is None:
                    return market, []
                found = loops.search(market, start, free, budget)
                chosen = {path: trades for path, trades in found[:_BY_STOP]}
                chosen.update(sorted(found, key=lambda row: -loops.profit_of(row[1], len(row[0])))[:_BY_PROFIT])
                return market, [(path, loops.improve(market, path, trades, free, budget))
                                for path, trades in chosen.items()]

            market, chosen = await asyncio.to_thread(work)
            legs = await self._legs(source, [[market.places[i].terminal for i in path]
                                             for path, _ in chosen])
            rows = []
            for (path, trades), flown in zip(chosen, legs, strict=True):
                places = [market.places[i] for i in path]
                identity = hashlib.sha1(json.dumps([p.key for p in places]).encode()).hexdigest()[:12]
                loop = loops.render(identity, [p.name for p in places], trades, flown,
                                    [None] * len(path), capacity, other)
                rows.append((loop, places, trades, flown))
            value = "profit_per_hour" if context["rank"] == "hour" else "profit_auec"
            rows.sort(key=lambda row: (row[0]["profit_per_hour"] is None, -(row[0][value] or 0),
                                       -row[0]["profit_auec"], row[0]["id"]))
            del rows[_PROPOSALS:]
            services = await self._services(source, [p.terminal for row in rows for p in row[1]])
        published, proposals = [], {}
        for loop, places, trades, flown in rows:
            own = [services.get(p.terminal["id"]) for p in places]
            for stop, service in zip(loop["stops"], own, strict=True):
                stop["services"] = service
            published.append(loop)
            names = [list(loops.place_of(catalog, p.terminal).names) for p in places]
            proposals[loop["id"]] = {
                "id": loop["id"], "capacity": capacity, "plan": [list(t) for t in trades],
                "stops": [{"key": list(p.key), "place": p.name, "names": n,
                           "terminal": {k: p.terminal.get(k) for k in _TERMINAL_FIELDS},
                           "leg": leg, "services": s}
                          for p, n, leg, s in zip(places, names, flown, own, strict=True)]}
        self._loops, self._proposals = published, proposals
        self._status, self._message, self._here = "ok", None, name

    async def _refresh_pin(self, key: tuple, context: dict) -> None:
        """Fresh prices for the stops left of the pinned loop; the order is kept."""
        await asyncio.sleep(self._debounce)
        while True:
            try:
                async with asyncio.timeout(_TIMEOUT_S):
                    await self._recalculate(key, context)
                return
            except (RouteUnavailable, TimeoutError) as error:
                log.warning("pinned trade loop not refreshed: %s", error)
            except Exception:  # noqa: BLE001
                log.exception("refreshing the pinned trade loop failed")
            await asyncio.sleep(self._retry)

    async def _recalculate(self, key: tuple, context: dict) -> None:
        pin = self._pin
        stops = pin["stops"]
        n = len(stops)
        async with self._uex.session(timeout=20) as source:
            catalog = _commodity_terminals(await source.terminals())
            prices, commodities = await load_prices(source), await load_commodities(source)
            legs = [stop["leg"] for stop in stops]
            if any(leg["seconds"] is None for leg in legs):
                legs = (await self._legs(source, [[stop["terminal"] for stop in stops]]))[0]
        n = len(stops)
        ledger = self._cargo.ledger
        pos, here = _position(pin), pin["current"] is not None
        closed, run, tag = set(pin["skipped"]), pin["run"], self.tag()
        lots = [dict(lot) for lot in ledger.lots]
        mine = [x for x in lots if (x["tag"] or {}).get("run") == run]
        others = [x for x in lots if x not in mine]
        targets = dict(pin["targets"])
        at_stop = [e for e in ledger.events if tag is not None and e["tag"] == tag]
        moved = ledger.state()[2]
        capacity, budget = context["capacity"], context["budget"]

        def work():
            market = loops.build_market(prices, commodities, catalog, stops[0]["key"][0], self._clock())
            path = []
            for stop in stops:
                place = tuple(stop["key"])
                index = market.index(place)
                if index is None:
                    index = market.add(loops.Place(place, stop["place"], (), stop["terminal"]))
                path.append(index)
            held = []
            for lot in mine:
                sell, price, age = targets.get(lot["id"]) or (None, lot["cost"] / lot["scu"], 0)
                trade = loops.Trade(lot["commodity"], -1, n + 1 if sell is None else sell, lot["scu"],
                                    lot["cost"] / lot["scu"], price, age)
                held.append(_resell(market, path, trade, pos, here, closed))
            offers = {}
            for commodity in sorted({x["commodity"] for x in others}):
                for stop in [*range(pos, n), n]:
                    quote = market.sells[path[stop % n]].get(commodity)
                    if quote is not None and stop not in closed:
                        offers[commodity] = [stop, quote.price]
                        break
            banned = {(pos, e["commodity"]) for e in at_stop if e["kind"] == "buy"}
            used = {}
            for event in at_stop:
                if event["kind"] == "sell":
                    room = path[pos % n], event["commodity"]
                    used[room] = used.get(room, 0) + moved[event["seq"]]["scu"]
            free = max(capacity - sum(x["scu"] for x in others), 0)
            kwargs = {"start": pos, "held": held, "used_room": used, "closed": closed, "banned": banned,
                      "taken": {pos: len(banned)}}
            new = loops.allocate(market, path, free, budget, **kwargs)
            if budget is not None:
                other = loops.allocate(market, path, free, budget, by_roi=True, **kwargs)
                new = max(new, other, key=lambda t: loops.profit_of(t, n))
            aimed = {lot["id"]: [None if t.sell > n else t.sell, t.price_sell, t.age]
                     for lot, t in zip(mine, held, strict=True)}
            return new, aimed, offers

        new, aimed, offers = await asyncio.to_thread(work)
        async with self._lock:
            pin = self._pin
            if pin is None or self._key_of(pin) != key:
                return                          # the pilot moved or recorded: an old answer
            # a lot already sold keeps its target: the card of the stop that bought it names it
            pin.update(plan=[list(t) for t in new], targets={**pin["targets"], **aimed}, offers=offers,
                       capacity=capacity, dirty=False)
            for stop, leg in zip(pin["stops"], legs, strict=True):
                stop["leg"] = leg
            self._refresh_key = None
            await self._save()
            self._publish()

    # ---- distances and services ----

    async def _legs(self, source, loops_: list[list[dict]]) -> list[list[dict]]:
        """For each loop (its terminals), the leg into every stop. New lookups are limited:
        loops come best first."""
        now = time.monotonic()

        def pair(a: dict, b: dict) -> tuple:
            return tuple(sorted([(str(a.get("star_system_name")), str(a.get("orbit_name"))),
                                 (str(b.get("star_system_name")), str(b.get("orbit_name")))]))

        wanted: dict[tuple, tuple[int, int]] = {}
        for stops in loops_:
            for k, destination in enumerate(stops):
                origin = stops[k - 1]
                key = pair(origin, destination)
                cached = self._distances.get(key)
                if (not _same_orbit(origin, destination) and not (cached and now < cached[0])
                        and key not in wanted and len(wanted) < self._lookups):
                    wanted[key] = origin["id"], destination["id"]
        found = await asyncio.gather(*(source.distance(*ids) for ids in wanted.values()))
        for key, value in zip(wanted, found, strict=True):
            if value is not None:
                self._distances[key] = now + _DISTANCE_S, value
        result = []
        for stops in loops_:
            legs = []
            for k, destination in enumerate(stops):
                origin = stops[k - 1]
                cached = self._distances.get(pair(origin, destination))
                distance = cached[1] if cached else None
                if _same_orbit(origin, destination) or distance == 0:
                    legs.append({"distance": SAME_ORBIT_GM, "seconds": SAME_ORBIT_SECONDS,
                                 "source": "estimate"})
                elif distance is None:
                    legs.append(dict(_UNKNOWN_LEG))
                else:
                    seconds, how = _flight_time(origin, destination, distance, False, None)
                    legs.append({"distance": distance, "seconds": seconds, "source": how})
            result.append(legs)
        return result

    @staticmethod
    async def _services(source, terminals: list[dict]) -> dict:
        rows = {t["id"]: t for t in terminals}
        try:
            return await _location_services(source, rows, list(rows))
        except Exception as error:  # noqa: BLE001 - optional icons
            log.debug("trade loop services unavailable: %s", error)
            return {}

    # ---- publishing and the file ----

    def _pinned_loop(self) -> dict | None:
        return None if self._pin is None else view(self._pin, self._cargo.ledger)[0]

    def _publish(self) -> None:
        pin = self._pin or {}
        block = {"status": self._status, "loops": self._loops, "pinned": self._pinned_loop(),
                 "current": pin.get("current"), "next": pin.get("next"), "lap": pin.get("lap", 0)}
        if self._status == "unavailable":
            block["message"] = self._message
        if block != self._last:
            self._last = block
            self._hub.publish(trade_loops=block)

    async def _load(self) -> None:
        await self._cargo.load()
        if self._loaded:
            return
        data = await asyncio.to_thread(_read, self._path) if self._path is not None else None
        self._loaded = True
        if data is None:
            return
        try:
            _check(data)                    # a step 2 file fails here: that pin is dropped
            if any(len(row) < 9 for row in data["plan"]):
                data["dirty"] = True        # saved before box sizes: fetch them
            self._pin = data
            self._pinned_loop()
            if any(lot["id"] not in data["targets"] for lot in self._cargo.ledger.lots):
                data["dirty"] = True
        except Exception as error:  # noqa: BLE001 - a damaged file is only a lost pin
            self._pin = None
            log.warning("pinned trade loop unreadable: %s", error)

    async def _save_all(self) -> None:
        """The ledger first: a departure done twice after a crash adds nothing."""
        await self._cargo.save()
        await self._save()

    async def _save(self) -> None:
        if self._path is None:
            return
        try:
            await asyncio.to_thread(_write, self._path, json.dumps(self._pin))
        except OSError as error:
            log.warning("pinned trade loop not saved: %s", error)


def _check(pin: dict) -> None:
    """Raises unless the saved loop has the shape this module writes."""
    def index(value, limit) -> bool:
        return type(value) is int and 0 <= value < limit

    def number(value) -> bool:
        return type(value) in (int, float) and math.isfinite(value)

    stops = pin["stops"]
    n = len(stops)
    ok = (2 <= n <= loops.MAX_STOPS and isinstance(pin["id"], str) and isinstance(pin["run"], str)
          and type(pin["lap"]) is int and type(pin["epoch"]) is int and isinstance(pin["dirty"], bool)
          and index(pin["next"], n) and (pin["current"] is None or index(pin["current"], n))
          and (pin["left"] is None or index(pin["left"], n))
          and all(index(x, n) for x in pin["skipped"]) and number(pin["capacity"]))
    for row in pin["plan"]:             # 7 fields: saved before box sizes
        commodity, buy, sell, *numbers = row[:7]
        ok = ok and (isinstance(commodity, str) and index(buy, n) and type(sell) is int and buy < sell <= n
                     and len(numbers) == 4 and all(number(x) for x in numbers) and len(row) in (7, 9))
        if ok and len(row) == 9:
            sizes, top = row[7:]
            ok = ((sizes is None or all(type(x) is int and 0 < x <= boxes.MAX_BOX for x in sizes)
                   and list(sizes) == sorted(set(sizes)) and bool(sizes))
                  and (top is None or type(top) is int))
    for sell, price, age in pin["targets"].values():
        ok = ok and (sell is None or index(sell, n + 1)) and number(price) and number(age)
    for load in pin["loads"].values():
        ok = ok and all(number(x) for x in load.values())
    for stop, price in pin["offers"].values():
        ok = ok and index(stop, n + 1) and number(price)
    for stop in stops:
        leg = stop["leg"]
        ok = ok and (isinstance(stop["place"], str) and len(stop["key"]) == 4
                     and all(isinstance(name, str) for name in stop["names"])
                     and type(stop["terminal"]["id"]) is int and "services" in stop
                     and all(leg[k] is None or type(leg[k]) in (int, float) for k in ("distance", "seconds"))
                     and isinstance(leg["source"], str))
    if not ok:
        raise ValueError("not a saved loop")
