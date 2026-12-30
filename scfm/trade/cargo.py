"""The trade cargo aboard: a ledger the pilot writes, published as `trade_cargo` (trading plan,
"BOUGHT / SOLD").

The ledger is a list of events; lots and profit are what replaying them gives, so there is one
quantity aboard and UNDO is the removal of the last step. A step is one pilot record, or all the
pinned loop assumed when the pilot left a stop without recording (`auto`, kind "assumed").

The app only records and advises: nothing here buys or sells anything.

Interface for the Game.log side: `TradeCargo.log_trade(request, amount_auec, wallet_confirmed)`,
and the two attributes it sets, `guid_learned(guid, commodity)` and `name_of(guid)`.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from scfm.haul_route import RouteUnavailable, _commodity_terminals, _current_hierarchy, _name, uex_enabled

from . import advice, loops
from .prices import load_commodities, load_prices
from .service import _inputs, _read, _write

log = logging.getLogger(__name__)

OPS = ("bought", "sold", "set", "undo", "clear", "dismiss")
UNDO_LIMIT = 10
MAX_SCU = 100_000
_KEPT_EVENTS = 100              # older ones are folded into the base, once not undoable
_DOUBLE_PRESS_S = 1.0
_HINT_TOLERANCE = 0.05
_DEBOUNCE_S = 1.0
_STATION_REFRESH_S = 600
_RETRY_S = 60


def _round(value: float):
    value = round(value, 3)
    return int(value) if value == int(value) else value


class Ledger:
    """Pure: events in, lots, profit and what each event really moved out."""

    def __init__(self) -> None:
        self.base: dict = {"lots": [], "profit": 0}
        self.events: list[dict] = []
        self.seq = 0
        self.version = 0                # moves with every change
        self._cache: tuple | None = None

    # ---- reading ----

    def state(self) -> tuple[list[dict], int, dict[int, dict]]:
        """(lots oldest first, profit since the last clear, seq -> what the event moved)."""
        if self._cache is None:
            self._cache = _replay(self.base, self.events)
        return self._cache

    @property
    def lots(self) -> list[dict]:
        return self.state()[0]

    @property
    def loaded(self):
        return _round(sum(lot["scu"] for lot in self.lots))

    def lot(self, lot_id) -> dict | None:
        return next((lot for lot in self.lots if lot["id"] == lot_id), None)

    def last_record(self) -> dict | None:
        event = next((e for e in reversed(self.events) if e["record"]), None)
        if event is None:
            return None
        if event["auto"]:
            return {"kind": "assumed", "commodity": None, "scu": None}
        return {"kind": event["kind"], "commodity": event["commodity"], "scu": event["scu"]}

    # ---- writing ----

    def add(self, kind: str, *, commodity: str | None = None, scu=None, amount: int | None = None,
            place: str | None = None, confirmed: bool = True, tag: dict | None = None,
            lot: str | None = None, departure: str | None = None) -> str:
        """Appends an event; returns its id (the lot id of a purchase). Events of one
        `departure` are what the loop assumed there: one step for UNDO."""
        self.seq += 1
        self.events.append({"seq": self.seq, "kind": kind, "commodity": commodity, "scu": scu,
                            "amount": amount, "place": place, "confirmed": confirmed, "tag": tag,
                            "lot": lot, "record": True, "auto": departure is not None,
                            "step": departure or str(self.seq)})
        steps = list(dict.fromkeys(e["step"] for e in self.events if e["record"]))
        for event in self.events:
            if event["step"] in steps[:-UNDO_LIMIT]:
                event["record"] = False
        self._changed()
        self._fold()
        return str(self.seq)

    def undo(self, capacity: float | None = None) -> list[dict]:
        """Takes back the last step; returns its events."""
        last = next((e for e in reversed(self.events) if e["record"]), None)
        if last is None:
            raise ValueError("nothing to undo")
        rest = [e for e in self.events if e["step"] != last["step"]]
        after = sum(lot["scu"] for lot in _replay(self.base, rest)[0])
        if capacity is not None and after > max(capacity, self.loaded) + 1e-6:
            raise ValueError("the hold is too full to take that back")
        removed = [e for e in self.events if e["step"] == last["step"]]
        self.events = rest
        self._changed()
        return removed

    def _changed(self) -> None:
        self.version += 1
        self._cache = None

    def _fold(self) -> None:
        first = next((i for i, e in enumerate(self.events) if e["record"]), len(self.events))
        cut = min(first, len(self.events) - _KEPT_EVENTS)
        if cut > 0:
            lots, profit, _ = _replay(self.base, self.events[:cut])
            self.base = {"lots": lots, "profit": profit}
            del self.events[:cut]
            self._cache = None

    # ---- the file ----

    def to_json(self) -> dict:
        return {"seq": self.seq, "version": self.version, "base": self.base, "events": self.events}

    @classmethod
    def from_json(cls, data) -> Ledger:
        """Raises unless `data` is a saved ledger."""
        ledger = cls()
        ledger.seq, ledger.version = int(data["seq"]), int(data["version"])
        ledger.base, ledger.events = data["base"], list(data["events"])
        for event in ledger.events:
            if (event["kind"] not in ("buy", "sell", "set", "clear") or not isinstance(event["step"], str)
                    or not all(isinstance(event[k], bool) for k in ("record", "auto"))):
                raise ValueError("not a ledger event")
        for lot in ledger.lots:
            if not (isinstance(lot["commodity"], str) and lot["scu"] > 0 and lot["cost"] >= 0):
                raise ValueError("not a lot")
        return ledger


def _replay(base: dict, events: list[dict]) -> tuple[list[dict], int, dict[int, dict]]:
    lots = [dict(lot) for lot in base["lots"]]
    profit = base["profit"]
    moved: dict[int, dict] = {}
    for event in events:
        kind, scu, amount = event["kind"], event["scu"], event["amount"]
        if kind == "clear":
            lots, profit = [], 0
        elif kind == "buy":
            lots.append({"id": str(event["seq"]), "commodity": event["commodity"], "scu": scu, "cost": amount,
                         "place": event["place"], "confirmed": event["confirmed"], "tag": event["tag"]})
            moved[event["seq"]] = {"scu": scu, "amount": amount, "recorded": not event["auto"]}
        elif kind == "set":
            lot = next((x for x in lots if x["id"] == event["lot"]), None)
            if lot is None:
                continue
            cost = amount if amount is not None else round(lot["cost"] * scu / lot["scu"])
            # a correction changes what was bought, in the history too
            moved[int(lot["id"])] = {"scu": scu, "amount": cost, "recorded": True}
            lot.update(scu=scu, cost=cost, confirmed=True)
            if scu <= 0:
                lots.remove(lot)
        else:
            left, cost, parts = scu, 0, []
            for lot in [x for x in lots if (x["id"] == event["lot"] if event["lot"] is not None
                                            else x["commodity"] == event["commodity"])]:
                take = min(lot["scu"], left)
                if take <= 0:
                    break
                share = round(lot["cost"] * take / lot["scu"])
                parts.append((lot["tag"], _round(take), share))
                lot["scu"], lot["cost"] = _round(lot["scu"] - take), lot["cost"] - share
                left, cost = _round(left - take), cost + share
                if lot["scu"] <= 0:
                    lots.remove(lot)
            sold = _round(scu - left)
            gained = round(amount * sold / scu) if sold else 0
            profit += gained - cost
            moved[event["seq"]] = {"scu": sold, "amount": gained, "parts": parts,
                                   "recorded": not event["auto"]}
    return lots, profit, moved


def _quantity(value, *, zero: bool = False) -> float:
    if (type(value) not in (int, float) or not math.isfinite(value) or value > MAX_SCU
            or value < 0 or (value == 0 and not zero) or (value and not _round(value))):
        raise ValueError("scu must be a positive number")
    return _round(value)


def _amount(value) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ValueError("amount_auec must be a whole number, 0 or more")
    return value


class TradeCargo:
    """The service: owns the ledger and the hint. The pinned loop (`self.loop`) shares its
    lock, so records, progress and recalculations happen one at a time."""

    def __init__(self, hub, uex, path: Path | None, *, clock: Callable[[], float] = time.time,
                 debounce: float = _DEBOUNCE_S) -> None:
        self._hub, self._uex, self._path = hub, uex, path
        self._clock, self._debounce = clock, debounce
        self.ledger = Ledger()
        self.lock = asyncio.Lock()
        self.loop = None                            # AutoLoops, when there is one
        self.guid_learned: Callable[[str, str], None] | None = None
        self.name_of: Callable[[str], str | None] | None = None
        self._loaded = False
        self._hint: dict | None = None
        self._hint_guid: str | None = None
        self._pressed: tuple = (None, -math.inf)
        self._wallet: int | None = None
        self._hierarchy: list = []
        self._station: tuple = (None, {}, {})       # name, price to buy, price to sell
        self._station_key: str | None = None
        self._task: asyncio.Task | None = None
        self._last: dict = {}

    async def run(self) -> None:
        """Watch the hub until cancelled."""
        queue = self._hub.subscribe()
        try:
            async with self.lock:
                await self.load()
            self.publish()
            while True:
                snapshot = await queue.get()
                try:
                    self._observe(snapshot)
                except Exception:  # noqa: BLE001 - the ledger must not cost anything else
                    log.exception("reading the status for the trade cargo failed")
        finally:
            if self._task is not None:
                self._task.cancel()
            self._hub.unsubscribe(queue)

    # ---- following the player ----

    def _observe(self, snapshot: dict) -> None:
        hierarchy = _current_hierarchy(snapshot)
        if hierarchy:
            self._hierarchy = hierarchy
            uex = uex_enabled(snapshot)
            key = json.dumps([hierarchy, uex, _inputs(snapshot)["prices"]])
            if key != self._station_key:
                self._station_key = key
                if self._task is not None:
                    self._task.cancel()
                if self._station[0] not in hierarchy or not uex:
                    self._station = (None, {}, {})
                self._task = asyncio.create_task(self._quote(list(hierarchy)))
            if self._hint is not None and self._hint["at"] not in (None, *hierarchy):
                self._hint = None
        wallet = _inputs(snapshot)["wallet"] if snapshot.get("link") == "live" else None
        previous, self._wallet = self._wallet, wallet if wallet is not None else self._wallet
        if wallet is not None and previous is not None and wallet != previous:
            self._wallet_hint(snapshot, wallet - previous)
        self.publish()

    async def _quote(self, hierarchy: list) -> None:
        """What the station pays and asks, refreshed while the player stays."""
        await asyncio.sleep(self._debounce)
        while True:
            try:
                async with self._uex.session(timeout=20) as source:
                    catalog = _commodity_terminals(await source.terminals())
                    name, here = next(((n, rows) for n in reversed(hierarchy)
                                       if (rows := advice.terminals_at(catalog, n))), (None, []))
                    if not here:
                        self._station = (None, {}, {})
                        return
                    market = loops.build_market(await load_prices(source), await load_commodities(source),
                                                catalog, here[0].get("star_system_name"), self._clock())
                index = market.index(advice.site_key(here[0]))
                quotes = (({}, {}) if index is None else
                          tuple({c: q.price for c, q in side[index].items()}
                                for side in (market.buys, market.sells)))
                self._station = (name, *quotes)
                self.publish()
                await asyncio.sleep(_STATION_REFRESH_S)
            except (RouteUnavailable, TimeoutError) as error:
                log.debug("station prices unavailable: %s", error)
                await asyncio.sleep(_RETRY_S)
            except Exception:  # noqa: BLE001
                log.exception("reading the station prices failed")
                await asyncio.sleep(_RETRY_S)

    # ---- hints ----

    def _advised(self) -> list[tuple[str, str, float, float]]:
        """(kind, commodity, scu, price) of every advised line here; the loop's first."""
        lines = list(self.loop.advised()) if self.loop is not None else []
        name, _, pays = self._station
        trade = self._hub.snapshot().get("trade") or {}
        if trade.get("status") == "ok" and trade.get("place") == name:
            lines += [("buy", r["commodity"], r["quantity_scu"], r["price_buy"]) for r in trade.get("buys", [])]
        held: dict[str, float] = {}
        for lot in self.ledger.lots:
            held[lot["commodity"]] = held.get(lot["commodity"], 0) + lot["scu"]
        lines += [("sell", c, _round(q), pays[c]) for c, q in held.items() if c in pays]
        return lines

    def _set_hint(self, kind, commodity, scu, amount, source, guid=None) -> None:
        at = self._station[0] or (self._hierarchy[-1] if self._hierarchy else None)
        self._hint = {"id": uuid.uuid4().hex[:12], "kind": kind, "commodity": commodity, "scu": scu,
                      "amount_auec": amount, "source": source, "at": at}
        self._hint_guid = guid

    def _wallet_hint(self, snapshot: dict, change: int) -> None:
        if (self._station[0] is None or self._station[0] not in self._hierarchy
                or (snapshot.get("flight_log") or {}).get("landed") is False
                or (self._hint or {}).get("source") == "log"):
            return
        kind, moved = ("buy" if change < 0 else "sell"), abs(change)
        fits: dict[str, float] = {}
        for line_kind, commodity, scu, price in self._advised():
            if line_kind == kind and abs(scu * price - moved) <= _HINT_TOLERANCE * moved:
                fits.setdefault(commodity, scu)
        if len(fits) == 1:
            [(commodity, scu)] = fits.items()
            self._set_hint(kind, commodity, scu, moved, "wallet")

    def log_trade(self, request, amount_auec: float | None, wallet_confirmed: bool) -> None:
        """A trade the Game.log side confirmed: a hint, never a record."""
        amount = amount_auec if amount_auec is not None else request.amount_auec
        amount = None if amount is None else max(round(amount), 0)
        scu = None if request.quantity_scu is None else _round(request.quantity_scu)
        commodity = self.name_of(request.guid) if self.name_of else None
        if commodity is None:
            def near(a, b) -> bool:
                return a is not None and abs(a - b) <= _HINT_TOLERANCE * max(b, 1)

            lines = [(c, q) for kind, c, q, price in self._advised()
                     if kind == request.kind and (near(amount, q * price) or (amount is None and near(scu, q)))]
            fits = {c for c, _ in lines}
            if len(fits) > 1:           # a budget gives many lines the same cost: the quantity tells
                fits = {c for c, q in lines if near(scu, q)}
            commodity = fits.pop() if len(fits) == 1 else None
        self._set_hint(request.kind, commodity, scu, amount, "log", request.guid)
        self.publish()

    # ---- the pilot's operations ----

    async def apply(self, op, value) -> dict:
        """The /api/trade cargo operations; returns `trade_cargo`. ValueError when refused."""
        async with self.lock:
            await self.load()
            if self.loop is not None:
                await self.loop.sync()              # an arrival not read yet comes first
            if op == "dismiss":
                if self._hint is None or value != self._hint["id"]:
                    raise ValueError("unknown hint")
                self._hint = None
                self.publish()
                return self._last
            if op in ("bought", "sold"):
                if not self._record(op, value):
                    return self._last               # a double press
            elif op == "set":
                self._correct(value)
            elif op == "undo":
                removed = self.ledger.undo(_inputs(self._hub.snapshot())["capacity"])
                if removed[0]["auto"] and self.loop is not None:
                    self.loop.assumption_undone(removed[0]["tag"])
            elif op == "clear":
                self.ledger.add("clear")
            else:
                raise ValueError("unknown operation")
            if op in ("undo", "clear", "set"):
                self._pressed = (None, -math.inf)
            await self.save()
            self.publish()
            if self.loop is not None:
                await self.loop.cargo_changed()
            return self._last

    def _check_room(self, scu: float, replaced: float = 0) -> None:
        capacity = _inputs(self._hub.snapshot())["capacity"]
        if (scu > replaced and capacity is not None
                and self.ledger.loaded - replaced + scu > capacity + 1e-6):
            raise ValueError("more than the hold takes")

    def _record(self, op: str, value) -> bool:
        if not isinstance(value, dict):
            raise ValueError('expected {"commodity", "scu", "amount_auec"?, "hint_id"?}')
        commodity, hint_id = value.get("commodity"), value.get("hint_id")
        if not (isinstance(commodity, str) and 0 < len(commodity.strip()) <= 100):
            raise ValueError("commodity must be a name")
        amount = _amount(value.get("amount_auec"))
        kind = "buy" if op == "bought" else "sell"
        press = (op, commodity, value.get("scu"), amount)
        now = self._clock()
        if press == self._pressed[0] and now - self._pressed[1] < _DOUBLE_PRESS_S:
            return False
        tag = self.loop.tag() if self.loop is not None else None
        hierarchy = _current_hierarchy(self._hub.snapshot())
        place = self._station[0] if self._station[0] in hierarchy else (hierarchy[-1] if hierarchy else None)
        unconfirmed = None
        if kind == "buy":
            here = {_name(x) for x in hierarchy}
            unconfirmed = next((
                lot for lot in reversed(self.ledger.lots)
                if lot["commodity"] == commodity and not lot["confirmed"]
                and (not here or (_name(lot["place"]) in here
                                  and (tag is None or lot["tag"] == tag)))), None)
        scu = _quantity(value.get("scu"), zero=unconfirmed is not None)
        if amount is None:
            price = self._price(kind, commodity)
            if price is None and unconfirmed is not None:
                price = unconfirmed["cost"] / unconfirmed["scu"]
            if price is None:
                raise ValueError("no advised price: give amount_auec")
            amount = round(scu * price)
        if kind == "sell":
            aboard = sum(lot["scu"] for lot in self.ledger.lots if lot["commodity"] == commodity)
            if scu > aboard + 1e-6:
                raise ValueError("more than is aboard")
            self.ledger.add("sell", commodity=commodity, scu=scu, amount=amount, place=place, tag=tag)
        elif unconfirmed is not None:
            self._check_room(scu, unconfirmed["scu"])
            self.ledger.add("set", commodity=commodity, scu=scu, amount=amount, lot=unconfirmed["id"],
                            tag=tag)
        else:
            self._check_room(scu)
            lot = self.ledger.add("buy", commodity=commodity, scu=scu, amount=amount, place=place, tag=tag)
            if self.loop is not None:
                self.loop.bought(commodity, lot)
        self._pressed = (press, now)
        hint = self._hint
        if hint is not None and (hint_id == hint["id"]
                                 or (hint["kind"] == kind and hint["commodity"] in (None, commodity))):
            if hint_id == hint["id"] and hint["source"] == "log" and self._hint_guid and self.guid_learned:
                self.guid_learned(self._hint_guid, commodity)
            self._hint = None
        return True

    def _price(self, kind: str, commodity: str) -> float | None:
        advised = next((price for k, c, _, price in self._advised() if k == kind and c == commodity), None)
        if advised is not None:
            return advised
        return self._station[1 if kind == "buy" else 2].get(commodity)

    def _correct(self, value) -> None:
        if not isinstance(value, dict):
            raise ValueError('expected {"id", "scu", "amount_auec"?}')
        lot = self.ledger.lot(value.get("id"))
        if lot is None:
            raise ValueError("unknown lot")
        scu, amount = _quantity(value.get("scu"), zero=True), _amount(value.get("amount_auec"))
        self._check_room(scu, lot["scu"])
        self.ledger.add("set", commodity=lot["commodity"], scu=scu, amount=amount, lot=lot["id"])

    # ---- publishing and the file ----

    def publish(self) -> None:
        lots, profit, _ = self.ledger.state()
        name, _, pays = self._station
        aboard: dict[str, dict] = {}
        for lot in lots:
            entry = aboard.setdefault(lot["commodity"], {
                "commodity": lot["commodity"], "scu": 0, "cost_auec": 0, "confirmed": True,
                "price_here": pays.get(lot["commodity"]) if name in self._hierarchy else None})
            entry["scu"] = _round(entry["scu"] + lot["scu"])
            entry["cost_auec"] += lot["cost"]
            entry["confirmed"] = entry["confirmed"] and lot["confirmed"]
        hint = None if self._hint is None else {k: v for k, v in self._hint.items() if k != "at"}
        block = {"loaded_scu": self.ledger.loaded, "cost_auec": sum(lot["cost"] for lot in lots),
                 "profit_auec": profit,
                 "lots": [{"id": x["id"], "commodity": x["commodity"], "scu": x["scu"], "cost_auec": x["cost"],
                           "place": x["place"], "confirmed": x["confirmed"]} for x in lots],
                 "aboard": list(aboard.values()), "hint": hint, "undo": self.ledger.last_record()}
        if block != self._last:
            self._last = block
            self._hub.publish(trade_cargo=block)

    async def load(self) -> None:
        if self._loaded:
            return
        if self._path is not None and await asyncio.to_thread(self._path.exists):
            data = await asyncio.to_thread(_read, self._path)
            try:
                self.ledger = Ledger.from_json(data)
            except Exception as error:  # noqa: BLE001 - kept aside: it is the pilot's record
                log.warning("trade cargo file unreadable, set aside: %s", error)
                with contextlib.suppress(OSError):
                    await asyncio.to_thread(self._path.replace, self._path.with_suffix(".bad"))
        self._loaded = True

    async def save(self) -> None:
        if self._path is None:
            return
        try:
            await asyncio.to_thread(_write, self._path, json.dumps(self.ledger.to_json()))
        except OSError as error:
            log.warning("trade cargo not saved: %s", error)
