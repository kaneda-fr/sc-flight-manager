"""The trading mock: buy, fly, sell, and back again with other goods.

Stations, goods, prices, stock and distance are the real ones, read from UEX at start (never committed or
shipped). Only the flight and the wallet are invented: the flight is the hauling mock's, once each way. The
trade lines have the shapes `scfm/trade/log_events.py` reads, which are themselves UNVERIFIED on 5.0.

At each stop the ship stays long enough to press SOLD, then BOUGHT.
"""
from __future__ import annotations

import datetime as dt
import math
import uuid
from dataclasses import dataclass
from pathlib import Path

from scfm.haul_route import RouteUnavailable, _commodity_terminals
from scfm.mock import scenario
from scfm.trade import advice
from scfm.trade.prices import load_commodities, load_prices

SYSTEM = "Stanton"
HOLD_SCU = 696                          # scenario.SHIP_CLASS
WALLET = 2_000_000
BUDGET_SHARE = 0.5                      # the app's default
PARKED_S = 45                           # added to the hauling flight's time on the ground
_PARKED_AT = 5.0                        # the moment of that flight which is held meanwhile
LEG_S = scenario.FLIGHT_S + PARKED_S
BUY_AT, SELL_AT = 28.0, 138.0 + PARKED_S            # seconds of a leg
_SPENT_AT = 80.0 + PARKED_S                         # in quantum travel
_SHOP = "Mock_Commodities"


@dataclass(frozen=True)
class Leg:
    place: str                          # where it is bought; sold at the other leg's place
    body: str                           # the planet or orbit around it
    commodity: str
    guid: str
    scu: float
    cost: int
    earned: int
    in_space: bool = False              # a station: no altitude there


@dataclass(frozen=True)
class Run:
    legs: tuple[Leg, Leg]
    distance_m: float


async def find_run(source, *, now: float) -> Run:
    """The most profitable round trip of two stations at today's prices; RouteUnavailable when
    UEX cannot be read or has none."""
    catalog = _commodity_terminals(await source.terminals())
    prices, commodities = await load_prices(source), await load_commodities(source)
    sites: dict[tuple, list[dict]] = {}
    for t in catalog:
        if t.get("star_system_name") == SYSTEM:
            sites.setdefault(advice.site_key(t), []).append(t)
    best: dict[tuple, advice.Offer] = {}            # (from, to) -> its best goods
    for site, here in sites.items():
        name = advice._place(here[0])
        if not name or not advice.terminals_at(catalog, name):
            continue                                # the app would not recognise the place
        offers = advice.buys_here(prices=prices, commodities=commodities, terminals=catalog, here=here,
                                  allowed=None, room_scu=HOLD_SCU, budget=WALLET * BUDGET_SHARE, now=now)
        for offer in advice.best_places(offers):    # most profitable first
            best.setdefault((site, offer.site), offer)

    def leg(site: tuple, offer: advice.Offer) -> Leg:
        row, here = offer.row, sites[site][0]
        return Leg(advice._place(here), here.get("planet_name") or here.get("orbit_name") or SYSTEM,
                   row["commodity"], str(uuid.uuid5(uuid.NAMESPACE_OID, "scfm-mock/" + row["commodity"])),
                   row["quantity_scu"], row["cost_auec"], round(row["quantity_scu"] * row["price_sell"]),
                   bool(here.get("space_station_name")))

    trips = []
    for (a, b), out in best.items():
        back = best.get((b, a))
        if back is None:
            continue
        legs = leg(a, out), leg(b, back)
        if legs[1].earned <= WALLET:                # see _wallet
            trips.append((-sum(x.earned - x.cost for x in legs), legs[0].place, legs, out))
    if not trips:
        raise RouteUnavailable("UEX has no round trip to simulate.")
    _, _, legs, out = min(trips, key=lambda trip: trip[:2])
    distance = await source.distance(out.origin, out.destination)
    return Run(legs, distance * 1e9 if distance else scenario.DISTANCE_M)


def _wallet(run: Run, t: float) -> int:
    """Each trade moves it by its amount. The lap's profit is spent on the way back, in flight, so that
    the next lap starts with the same wallet without a movement at a station."""
    out, back = run.legs
    value = WALLET
    for at, change in ((BUY_AT, -out.cost), (SELL_AT, out.earned), (LEG_S + BUY_AT, -back.cost),
                       (LEG_S + _SPENT_AT, out.cost - out.earned + back.cost - back.earned),
                       (LEG_S + SELL_AT, back.earned)):
        if t >= at + 0.4:                           # just after the log line
            value += change
    return value


def _gamelog(run: Run, started_at: dt.datetime) -> list[tuple[float, str]]:
    lines = []

    def add(t: float, tag: str, fields: str) -> None:
        stamp = (started_at + dt.timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
        lines.append((t, f"<{stamp}Z> [Notice] <CEntityComponentCommodityUIProvider::{tag}> {fields}"))

    for n, leg in enumerate(run.legs):
        start, unit = n * LEG_S, leg.cost / (leg.scu * 100)
        add(start + BUY_AT, "SendCommodityBuyRequest",
            f"shopName[{_SHOP}] price[{leg.cost:.6f}] shopPricePerCentiSCU[{unit:.6f}] "
            f"resourceGUID[{leg.guid}] autoLoading[1] quantity[{leg.scu * 100:.6f} cSCU]")
        add(start + SELL_AT, "SendCommoditySellRequest",
            f"shopName[{_SHOP}] amount[{leg.earned:.6f}] resourceGUID[{leg.guid}] autoLoading[1] "
            f"quantity[{leg.scu:g}]")
    return lines


def _frame(run: Run, t: float, sequence: int) -> dict:
    n, p = (0, t) if t < LEG_S else (1, t - LEG_S)
    at = p if p < _PARKED_AT else max(_PARKED_AT, p - PARKED_S)         # the hauling flight's time
    out = scenario._frame(at, sequence, 0, scenario._HAULS)
    state, quantum = out["actor"]["state"], out["vehicle"]["state"]["quantum_travel"]
    del state["tracked_contract"]
    state["uec_balance"] = _wallet(run, t)
    here, there = run.legs[n], run.legs[1 - n]
    if (here if at < scenario.TRAVEL[0] else there).in_space:
        scenario.in_space(out, at)
    hierarchy = scenario._location(at)
    if len(hierarchy) > 1:
        stop = here if at < 50 else there
        hierarchy = (SYSTEM, stop.body, stop.place)
    state["location"]["hierarchy"] = [{"display_name": name} for name in hierarchy]
    if "destination" in quantum:
        quantum["destination"] = {"id": f"mock-trade-{1 - n}", "display_name": there.place}
    if "remaining_distance_m" in quantum:
        quantum["remaining_distance_m"] *= run.distance_m / scenario.DISTANCE_M
    return out


def write(path: str | Path, run: Run, *, started_at: dt.datetime) -> Path:
    """Write one round trip to `path`. Blocking."""
    frames = ((i / scenario.HZ, _frame(run, i / scenario.HZ, i + 1))
              for i in range(math.ceil(2 * LEG_S * scenario.HZ)))
    return scenario.save(path, started_at, _gamelog(run, started_at), frames)
