"""Multi-stop trading loops: pure search and allocation over UEX rows, no I/O (trading plan).

A loop is stops 0..n-1 flown in order and back to 0. Leg k goes from stop k to the next; a
trade bought at stop `buy` is sold at stop `sell` % n, `sell` = n being the return. At each
stop the pilot sells, then buys.

Cargo already aboard is `held`, with `buy` -1 and `sell` n + 1 when nobody left in the lap buys
it: it stays in the hold, and no station is named.

The search is a bounded beam with a greedy allocation: a good loop, not a proven best one.
"""
from __future__ import annotations

import math
import statistics
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from scfm.haul_route import _NAME_FIELDS, _PLACE_FIELDS, _name

from . import boxes
from .advice import (_EMPTY_STATUS, _NO_DEMAND_STATUS, HANDLING_SECONDS, MAX_AGE_DAYS, STALE_DAYS,
                     _age_days, _number, _place, _sale_room, site_key, terminals_at)

MAX_STOPS = 5
MAX_BUYS_PER_STOP = 3       # cargo is loaded by hand
# Placeholders, to tune with real runs: a line earning less is not worth a terminal visit.
MIN_LINE_AUEC = 1000
MIN_LINE_SHARE = 0.01       # of the lap's profit
_BEAM = 40                  # paths extended at each size
_BEAM_BY_PROFIT = 10        # more of them, the richest whatever their length
_SUCCESSORS = 24            # stations tried after a path
_PAIR_GOODS = 8             # commodities considered between two stations
_SEARCH_SECONDS = 0.8


class Quote(NamedTuple):
    price: float
    limit: float            # stock, or room for a sale; inf = unknown
    age: float              # days
    sizes: tuple | None = None          # box sizes of that row; None: unknown


class Trade(NamedTuple):
    commodity: str
    buy: int                # stop indexes
    sell: int
    quantity: int
    price_buy: float
    price_sell: float
    age: float              # of the older price
    sizes: tuple | None = None          # usable box sizes; None: any quantity
    max_box: int | None = None          # the shop sells larger boxes than the sale takes


@dataclass(frozen=True)
class Place:
    key: tuple              # advice.site_key
    name: str
    names: tuple[str, ...]  # every normalised name that means this place
    terminal: dict          # one of its terminals, for the distances


@dataclass
class Market:
    places: list[Place] = field(default_factory=list)
    buys: list[dict[str, Quote]] = field(default_factory=list)
    sells: list[dict[str, Quote]] = field(default_factory=list)
    _pairs: dict = field(default_factory=dict)

    def index(self, key: tuple) -> int | None:
        return next((i for i, place in enumerate(self.places) if place.key == key), None)

    def add(self, place: Place) -> int:
        self.places.append(place)
        self.buys.append({})
        self.sells.append({})
        return len(self.places) - 1

    def pair(self, origin: int, destination: int, by_roi: bool) -> list:
        """(worth, commodity, buy quote, sell quote) between two places, best first."""
        found = self._pairs.get((origin, destination, by_roi))
        if found is None:
            sells = self.sells[destination]
            found = [((s.price - b.price) / (b.price if by_roi else 1), goods, b, s)
                     for goods, b in self.buys[origin].items()
                     if (s := sells.get(goods)) is not None and s.price > b.price
                     and boxes.usable(b.sizes, s.sizes) != ()]
            found.sort(key=lambda row: (-row[0], row[1]))
            del found[_PAIR_GOODS:]
            self._pairs[origin, destination, by_roi] = found
        return found


def place_of(terminals: list[dict], terminal: dict) -> Place:
    """The place of `terminal`, with the names that unambiguously mean it."""
    key = site_key(terminal)
    candidates = {t.get(f) for t in terminals if site_key(t) == key for f in (*_PLACE_FIELDS, *_NAME_FIELDS)}
    names = sorted({_name(c) for c in candidates if _name(c)
                    and (found := terminals_at(terminals, c)) and site_key(found[0]) == key})
    return Place(key, _place(terminal), tuple(names), terminal)


def build_market(prices: Sequence[dict], commodities: list[dict], terminals: list[dict],
                 system: str, now: float) -> Market:
    """The offers of one star system, with the exclusions of BUY HERE. One price per side,
    commodity and place: the best one."""
    goods = {c.get("id"): c.get("name") for c in commodities
             if c.get("is_illegal") == 0 and c.get("name")}
    by_id = {t["id"]: t for t in terminals if system and t.get("star_system_name") == system}
    sites = {identity: site_key(t) for identity, t in by_id.items()}
    index: dict[tuple, int] = {}
    market = Market()
    for row in prices:
        terminal = by_id.get(row.get("id_terminal"))
        name = goods.get(row.get("id_commodity"))
        age = _age_days(row, now)
        if terminal is None or name is None or age is None or age > MAX_AGE_DAYS:
            continue
        buy_price, stock = _number(row.get("price_buy")), _number(row.get("scu_buy"))
        sell_price, room = _number(row.get("price_sell")), _sale_room(row)
        can_buy = buy_price and stock and row.get("status_buy") != _EMPTY_STATUS
        can_sell = sell_price and room != 0 and row.get("status_sell") != _NO_DEMAND_STATUS
        if not (can_buy or can_sell):
            continue
        sizes = boxes.parse(row.get("container_sizes"))
        key = sites[terminal["id"]]
        i = index.get(key)
        if i is None:
            i = index[key] = market.add(Place(key, _place(terminal), (), terminal))
        if can_buy:
            kept = market.buys[i].get(name)
            if kept is None or buy_price < kept.price:
                market.buys[i][name] = Quote(buy_price, stock, age, sizes)
        if can_sell:
            kept = market.sells[i].get(name)
            if kept is None or sell_price > kept.price:
                market.sells[i][name] = Quote(sell_price, math.inf if room is None else room, age, sizes)
    return market


def allocate(market: Market, path: Sequence[int], capacity: float, budget: float | None, *,
             start: int = 0, held: Sequence[Trade] = (), used_room: dict | None = None,
             by_roi: bool = False, closed: set = frozenset(), banned: set = frozenset(),
             taken: dict | None = None) -> list[Trade]:
    """What to buy on this path from stop `start` on. `held` is cargo already aboard (it takes
    room in the hold and pays when sold), `used_room` sale room already taken, `budget` the
    money at hand at stop `start` (None: no limit). Greedy, the most profitable first: at most
    MAX_BUYS_PER_STOP lines a stop, none trivial. `closed` stops are skipped, `banned` (stop,
    commodity) are already bought, `taken` counts the lines already used at a stop."""
    n = len(path)
    load = [0] * n                                  # aboard on each leg
    cash = None if budget is None else [budget] * (n + 1)      # after trading at each stop
    sold: dict[tuple, float] = dict(used_room or {})
    for trade in held:
        for leg in range(max(trade.buy, 0), min(trade.sell, n)):
            load[leg] += trade.quantity
        if trade.sell <= n:
            sold_at = path[trade.sell % n], trade.commodity
            sold[sold_at] = sold.get(sold_at, 0) + trade.quantity
            if cash is not None:
                for stop in range(trade.sell, n + 1):
                    cash[stop] += trade.quantity * trade.price_sell
    options = []
    for i in range(start, n):
        for j in range(i + 1, n + 1):
            origin, destination = path[i], path[j % n]
            if origin != destination and i not in closed and j not in closed:
                options += [(-worth, j - i, i, j, goods, b, s)
                            for worth, goods, b, s in market.pair(origin, destination, by_roi)
                            if (i, goods) not in banned]
    options.sort()
    by_size = None
    aboard = profit_of(held, n)
    floor = MIN_LINE_AUEC
    while True:
        trades, capped = _fill(options, path, capacity, load, cash, sold, floor, taken or {})
        if capped:          # few lines: a bulk load may beat the richest units
            if by_size is None:
                def size(row):
                    _, _, _, _, _, b, s = row
                    money = math.inf if budget is None else budget / b.price
                    return (s.price - b.price) * min(capacity, b.limit, s.limit, money)
                by_size = sorted(options, key=lambda row: (-size(row), *row[1:5]))
            other, _ = _fill(by_size, path, capacity, load, cash, sold, floor, taken or {})
            if profit_of(other, n) > profit_of(trades, n):
                trades = other
        need = max(MIN_LINE_AUEC, MIN_LINE_SHARE * (aboard + profit_of(trades, n)))
        if all(t.quantity * (t.price_sell - t.price_buy) >= need for t in trades):
            return trades
        floor = need        # again without the small ones: their room and money go to the others


def _fill(options: list, path: Sequence[int], capacity: float, load: list, cash: list | None,
          sold: dict, floor: float, taken: dict) -> tuple[list[Trade], bool]:
    """One greedy pass over `options`; also whether the line limit turned one down."""
    n = len(path)
    load, sold = load.copy(), sold.copy()
    cash = None if cash is None else cash.copy()
    bought: dict[tuple, float] = {}
    lines: dict[tuple, Trade] = {}
    used = [taken.get(i, 0) for i in range(n)]      # buy lines at each stop
    capped = False
    # twice when money matters: a late sale can pay for an earlier purchase that was skipped
    for _ in range(1 if cash is None else 2):
        for _worth, _length, i, j, goods, b, s in options:
            limit = capacity - max(load[i:j])
            if limit < 1:
                continue
            stocked, roomed = (path[i], goods), (path[j % n], goods)
            limit = min(limit, b.limit - bought.get(stocked, 0), s.limit - sold.get(roomed, 0))
            if cash is not None:
                limit = min(limit, min(cash[i:j]) / b.price)
            if limit < 1:
                continue
            line = goods, i, j
            kept = lines.get(line)
            # the whole line must make boxes: not only what is added to it
            sizes = boxes.usable(b.sizes, s.sizes)
            held = 0 if kept is None else kept.quantity
            quantity = boxes.fit(sizes, held + limit) - held
            if quantity <= 0:
                continue
            if kept is None:
                if quantity * (s.price - b.price) < floor:
                    continue
                if used[i] >= MAX_BUYS_PER_STOP:
                    capped = True
                    continue
                used[i] += 1
                lines[line] = Trade(goods, i, j, quantity, b.price, s.price, max(b.age, s.age), sizes,
                                    boxes.max_box(b.sizes, sizes))
            else:
                lines[line] = kept._replace(quantity=kept.quantity + quantity)
            for leg in range(i, j):
                load[leg] += quantity
            bought[stocked] = bought.get(stocked, 0) + quantity
            sold[roomed] = sold.get(roomed, 0) + quantity
            if cash is not None:
                for stop in range(i, j):
                    cash[stop] -= quantity * b.price
                for stop in range(j, n + 1):
                    cash[stop] += quantity * (s.price - b.price)
    return sorted(lines.values(), key=lambda t: (t.buy, t.sell, t.commodity)), capped


def profit_of(trades: Sequence[Trade], n: int) -> float:
    """What the sales of a lap of `n` stops earn; cargo with no buyer earns nothing."""
    return sum(t.quantity * (t.price_sell - t.price_buy) for t in trades if t.sell <= n)


def every_stop_used(n: int, trades: Sequence[Trade]) -> bool:
    return len({t.buy for t in trades} | {t.sell % n for t in trades}) == n


def _money_is_short(market: Market, capacity: float, budget: float | None) -> bool:
    if budget is None:
        return False
    prices = [quote.price for quotes in market.buys for quote in quotes.values()]
    return bool(prices) and budget < capacity * statistics.median(prices)


def search(market: Market, start: int, capacity: float, budget: float | None, *,
           seconds: float = _SEARCH_SECONDS) -> list[tuple[tuple[int, ...], tuple[Trade, ...]]]:
    """Loops from `start`, the best order found for each set of stations, best profit per stop
    first. Stops extending paths after `seconds`."""
    deadline = time.monotonic() + seconds
    by_roi = _money_is_short(market, capacity, budget)
    count = len(market.places)
    values: list[dict[int, float]] = [{} for _ in range(count)]     # one trade's profit
    for a in range(count):
        if not market.buys[a]:
            continue
        for b in range(count):
            if a != b and (rows := market.pair(a, b, by_roi)):
                values[a][b] = max(
                    (s.price - q.price) * min(capacity, q.limit, s.limit,
                                              math.inf if budget is None else budget / q.price)
                    for _, _, q, s in rows)
    onward = [max(row.values(), default=0) for row in values]
    best: dict[frozenset, tuple[float, tuple, tuple]] = {}
    beam = [(start,)]
    for _size in range(2, MAX_STOPS + 1):
        level = []
        for path in beam:
            if time.monotonic() > deadline and best:
                break
            worth = {p: max(values[x].get(p, 0) for x in path) + values[p].get(start, 0) + onward[p] / 2
                     for p in range(count) if p not in path}
            for p in sorted((p for p in worth if worth[p] > 0), key=lambda p: -worth[p])[:_SUCCESSORS]:
                longer = (*path, p)
                trades = tuple(allocate(market, longer, capacity, budget, by_roi=by_roi))
                profit = profit_of(trades, len(longer))
                level.append((profit / len(longer), profit, longer))
                if profit > 0 and every_stop_used(len(longer), trades):
                    key = frozenset(longer)
                    if key not in best or profit > best[key][0]:
                        best[key] = profit, longer, trades
        level.sort(key=lambda row: (-row[0], row[2]))
        richest = sorted(level, key=lambda row: (-row[1], row[2]))
        beam, seen = [], set()
        for rows, size in ((level, _BEAM), (richest, _BEAM_BY_PROFIT)):
            taken = 0
            for _, _, path in rows:
                key = frozenset(path), path[-1]
                if key not in seen:
                    seen.add(key)
                    beam.append(path)
                    taken += 1
                    if taken == size:
                        break
    found = []
    for profit, path, trades in sorted(best.values(), key=lambda row: (-row[0] / len(row[1]), row[1])):
        found.append((path, trades))
    return found


def improve(market: Market, path: Sequence[int], trades: tuple[Trade, ...], capacity: float,
            budget: float | None) -> tuple[Trade, ...]:
    """The other greedy order, kept when it earns more. For the few loops that are shown."""
    if budget is None:
        return trades
    for by_roi in (False, True):
        other = tuple(allocate(market, path, capacity, budget, by_roi=by_roi))
        if profit_of(other, len(path)) > profit_of(trades, len(path)) and every_stop_used(len(path), other):
            trades = other
    return trades


def _plain(value: float) -> float:
    value = round(value, 3)
    return int(value) if value == int(value) else value


def render(identity: str, places: Sequence[str], trades: Sequence[Trade], legs: Sequence[dict],
           services: Sequence, capacity: float, other: dict | None = None) -> dict:
    """A proposed Loop. `legs[k]` is the leg into stop k; `other` is cargo aboard that is not
    the loop's: it takes room all lap."""
    n = len(places)
    stops = []
    for k in range(n):
        aboard: dict[str, float] = dict(other or {})
        for t in trades:
            if t.buy <= k < t.sell:
                aboard[t.commodity] = aboard.get(t.commodity, 0) + t.quantity
        stops.append(({
            "sells": [{"commodity": t.commodity, "quantity_scu": t.quantity, "price": t.price_sell,
                       "amount_auec": round(t.quantity * t.price_sell), "bought_at": t.buy}
                      for t in trades if t.sell % n == k],
            "buys": [{"commodity": t.commodity, "quantity_scu": t.quantity, "price": t.price_buy,
                      "cost_auec": round(t.quantity * t.price_buy), "sell_at": t.sell % n,
                      "age_days": round(t.age, 1), "boxes": boxes.boxes(t.sizes, t.quantity),
                      "max_box": t.max_box} for t in trades if t.buy == k]}, aboard))
    return summary(identity, places, stops, legs, services, capacity, profit=profit_of(trades, n),
                   stale=any(t.age > STALE_DAYS for t in trades), unsold=[])


def summary(identity: str, places: Sequence[str], stops: Sequence[tuple[dict, dict]],
            legs: Sequence[dict], services: Sequence, capacity: float, *, profit: float, stale: bool,
            unsold: list) -> dict:
    """The published Loop from the lines and the load after each stop."""
    n = len(places)
    outlay = invest = 0
    for k, (lines, _) in enumerate(stops):
        if k:                               # stop 0 sells the return, after all the buys
            outlay -= sum(line["amount_auec"] for line in lines["sells"])
        outlay += sum(line["cost_auec"] for line in lines["buys"])
        invest = max(invest, outlay)
    published = [{
        "place": places[k], "sells": lines["sells"], "buys": lines["buys"],
        "load_after_scu": _plain(sum(aboard.values())),
        "load_by_commodity": [{"commodity": c, "scu": _plain(q)} for c, q in aboard.items() if q > 0],
        "leg_distance_gm": legs[k]["distance"], "flight_time_seconds": legs[k]["seconds"],
        "flight_time_source": legs[k]["source"], "services": services[k]}
        for k, (lines, aboard) in enumerate(stops)]
    profit = round(profit)
    known = all(leg["seconds"] is not None for leg in legs)
    seconds = sum(leg["seconds"] for leg in legs) + n * HANDLING_SECONDS if known else None
    return {"id": identity, "profit_auec": profit,
            "profit_per_hour": round(profit * 3600 / seconds) if seconds else None,
            "time_seconds": seconds,
            "distance_gm": _plain(sum(leg["distance"] for leg in legs)) if known else None,
            "peak_scu": max((s["load_after_scu"] for s in published), default=0),
            "capacity_scu": capacity, "invest_auec": round(invest), "stale": stale,
            # with cargo still to sell, earning nothing is not yet losing money
            "losing": profit < 0 if unsold else profit <= 0, "stops": published, "unsold": unsold}
