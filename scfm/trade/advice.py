"""What to buy here and where to sell it. Pure functions over UEX rows, no I/O (trading plan).

UEX does not document what a 0 means; the reading used here is in the plan, "What a 0 means".
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from scfm.haul_route import (_NAME_FIELDS, _PLACE_FIELDS, SAME_ORBIT_GM, SAME_ORBIT_SECONDS,
                             _flight_time, _name, _same_orbit)

from . import boxes

# Placeholder, to tune with real runs: time spent at each of the two stops (land, load, take off).
HANDLING_SECONDS = 600
MAX_BUYS = 10                   # commodities
MAX_OTHERS = 3                  # other sale places kept with a commodity's row
MAX_SALE_PLACES = 12            # the sale places a distance is looked up for
STALE_DAYS = 3
MAX_AGE_DAYS = 7
_EMPTY_STATUS = 1               # status_buy: the terminal has none
_NO_DEMAND_STATUS = 7           # status_sell: the terminal wants none
_DAY = 86_400
_OTHER_FIELDS = ("sell_place", "price_sell", "quantity_scu", "profit_auec", "profit_per_hour",
                 "distance_gm")


@dataclass(frozen=True)
class Offer:
    origin: int                 # terminal ids
    destination: int
    site: tuple                 # the sale place
    row: dict                   # the published fields, the distance ones not filled yet


def _place(terminal: dict) -> str | None:
    return next((terminal[f] for f in _PLACE_FIELDS if terminal.get(f)), terminal.get("name"))


def site_key(terminal: dict) -> tuple:
    return (terminal.get("star_system_name"), terminal.get("orbit_name"), terminal.get("moon_name"),
            _name(_place(terminal)))


def terminals_at(terminals: list[dict], name: str) -> list[dict]:
    """Every terminal of the place called `name` (its own name or one of its terminals');
    none when the name is unknown or means several places."""
    key = _name(name)
    if not key:
        return []
    sites = {site_key(t) for t in terminals
             if any(_name(t.get(f)) == key for f in (*_PLACE_FIELDS, *_NAME_FIELDS))}
    if len(sites) != 1:
        return []
    site = sites.pop()
    return [t for t in terminals if site_key(t) == site]


def _number(value) -> float | None:
    ok = type(value) in (int, float) and math.isfinite(value) and value >= 0
    return value if ok else None


def _age_days(row: dict, now: float) -> float | None:
    stamp = _number(row.get("date_modified"))
    return max(now - stamp, 0) / _DAY if stamp else None


def _sale_room(row: dict) -> float | None:
    """scu_sell looks like the station's total capacity; 0 = unknown."""
    capacity = _number(row.get("scu_sell"))
    if not capacity:
        return None
    return max(capacity - (_number(row.get("scu_sell_stock")) or 0), 0)


def buys_here(*, prices: Iterable[dict], commodities: list[dict], terminals: list[dict],
              here: list[dict], allowed: set | None, room_scu: float, budget: float | None,
              now: float) -> list[Offer]:
    """The profitable buys at `here`, the best offer of each commodity per sale place, most
    profitable first. `allowed` limits the sale places (site keys); None allows all."""
    if not here:
        return []
    here_ids = {t["id"] for t in here}
    here_site, system = site_key(here[0]), here[0].get("star_system_name")
    by_id = {t["id"]: t for t in terminals}
    # an unknown commodity is left out: its legality is unknown
    names = {c.get("id"): c.get("name") for c in commodities
             if c.get("is_illegal") == 0 and c.get("name")}
    buys, sells = [], {}
    for row in prices:
        terminal = by_id.get(row.get("id_terminal"))
        commodity = row.get("id_commodity")
        age = _age_days(row, now)
        if terminal is None or commodity not in names or age is None or age > MAX_AGE_DAYS:
            continue
        price = _number(row.get("price_buy"))
        stock = _number(row.get("scu_buy"))
        if price and stock and terminal["id"] in here_ids and row.get("status_buy") != _EMPTY_STATUS:
            buys.append((commodity, terminal["id"], price, stock, age,
                         boxes.parse(row.get("container_sizes"))))
        price = _number(row.get("price_sell"))
        site = site_key(terminal)
        if (price and row.get("status_sell") != _NO_DEMAND_STATUS and site != here_site
                and system and terminal.get("star_system_name") == system
                and (allowed is None or site in allowed)):
            sells.setdefault(commodity, []).append(
                (terminal, site, price, _sale_room(row), age, boxes.parse(row.get("container_sizes"))))

    best: dict[tuple, Offer] = {}
    for commodity, origin, price_buy, stock, buy_age, sold_in in buys:
        for terminal, site, price_sell, sale_room, sell_age, taken_in in sells.get(commodity, ()):
            sizes = boxes.usable(sold_in, taken_in)
            if price_sell <= price_buy or sizes == ():
                continue
            limits = [("room", room_scu), ("budget", None if budget is None else budget / price_buy),
                      ("stock", stock), ("sell_room", sale_room)]
            limited_by, limit = min((entry for entry in limits if entry[1] is not None),
                                    key=lambda entry: math.floor(entry[1]))     # ties: first wins
            quantity = boxes.fit(sizes, limit)      # after every limit, whole boxes, never up
            if quantity <= 0:
                continue
            age = max(buy_age, sell_age)
            offer = Offer(origin, terminal["id"], site, {
                "commodity": names[commodity], "sell_place": _place(terminal),
                "sell_system": terminal.get("star_system_name"), "quantity_scu": quantity,
                "price_buy": price_buy, "price_sell": price_sell,
                "cost_auec": round(quantity * price_buy),
                "profit_auec": round(quantity * (price_sell - price_buy)),
                "stock_scu": stock, "sell_room_scu": sale_room, "age_days": round(age, 1),
                "stale": age > STALE_DAYS, "limited_by": limited_by,
                "boxes": boxes.boxes(sizes, quantity), "max_box": boxes.max_box(sold_in, sizes)})
            kept = best.get((commodity, site))
            if kept is None or _by_profit(offer) < _by_profit(kept):
                best[commodity, site] = offer
    return sorted(best.values(), key=_by_profit)


def _by_profit(offer: Offer) -> tuple:
    return -offer.row["profit_auec"], offer.row["age_days"], offer.row["cost_auec"]


def best_places(offers: list[Offer], limit: int = MAX_SALE_PLACES) -> list[Offer]:
    """The offers to the `limit` most profitable sale places; `offers` is sorted by profit."""
    sites = set(list(dict.fromkeys(o.site for o in offers))[:limit])
    return [o for o in offers if o.site in sites]


def finish(offers: list[Offer], distances: dict[tuple[int, int], float | None],
           terminals: list[dict], rank: str) -> list[dict]:
    """The published rows, best first: one per commodity, at its best sale place under `rank`
    ("hour" or "run"), with up to MAX_OTHERS further places in `others`. `distances` holds the
    pairs that were looked up (Gm, None when UEX has none)."""
    by_id = {t["id"]: t for t in terminals}
    rows = []
    for offer in offers:
        pair = offer.origin, offer.destination
        distance, seconds, source = distances.get(pair), None, "unavailable"
        origin, destination = by_id[offer.origin], by_id[offer.destination]
        # 0 between two different places is a same-orbit pair too
        if pair in distances and (distance == 0
                                  or distance is None and _same_orbit(origin, destination)):
            distance, seconds, source = SAME_ORBIT_GM, SAME_ORBIT_SECONDS, "estimate"
        elif distance is not None:
            seconds, source = _flight_time(origin, destination, distance, False, None)
        per_hour = (None if seconds is None else
                    round(offer.row["profit_auec"] * 3600 / (seconds + 2 * HANDLING_SECONDS)))
        rows.append({**offer.row, "profit_per_hour": per_hour, "distance_gm": distance,
                     "flight_time_seconds": seconds, "flight_time_source": source})
    if rank == "hour":
        rows.sort(key=lambda r: (r["profit_per_hour"] is None, -(r["profit_per_hour"] or 0),
                                 -r["profit_auec"]))
    else:
        rows.sort(key=lambda r: -r["profit_auec"])
    best: dict[str, dict] = {}
    for row in rows:
        kept = best.setdefault(row["commodity"], {**row, "others": []})
        if kept["sell_place"] != row["sell_place"] and len(kept["others"]) < MAX_OTHERS:
            kept["others"].append({key: row[key] for key in _OTHER_FIELDS})
    return list(best.values())[:MAX_BUYS]
