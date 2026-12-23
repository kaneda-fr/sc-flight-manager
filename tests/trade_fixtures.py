"""Invented UEX rows for the trade tests. No game or UEX data."""
import contextlib

NOW = 1_800_000_000
DAY = 86_400


def terminal(identity, place, *, system="Sys", orbit=None, field="space_station_name", **extra):
    return {"id": identity, "type": "commodity", "is_available_live": 1, "name": f"Desk {identity}",
            field: place, "star_system_name": system, "orbit_name": orbit or f"Orbit {place}", **extra}


def commodity(identity, name, illegal=0):
    return {"id": identity, "name": name, "is_illegal": illegal}


def buy(commodity_id, terminal_id, price, stock=1000, *, status=4, age=0):
    return {"id_commodity": commodity_id, "id_terminal": terminal_id, "price_buy": price, "price_sell": 0,
            "scu_buy": stock, "status_buy": status, "scu_sell": 0, "scu_sell_stock": 0, "status_sell": 0,
            "date_modified": NOW - age * DAY}


def sell(commodity_id, terminal_id, price, capacity=0, stock=0, *, status=1, age=0):
    return {"id_commodity": commodity_id, "id_terminal": terminal_id, "price_buy": 0, "price_sell": price,
            "scu_buy": 0, "status_buy": 0, "scu_sell": capacity, "scu_sell_stock": stock,
            "status_sell": status, "date_modified": NOW - age * DAY}


class Uex:
    """The shared UEX client, faked: it is its own session."""

    def __init__(self, terminals, prices, commodities, distances=None):
        self.rows = {"commodities_prices_all": prices, "commodities": commodities}
        self._terminals, self.distances = terminals, distances or {}
        self.requests, self.tables, self.fail, self.sessions = [], [], None, 0

    @contextlib.asynccontextmanager
    async def session(self, timeout=None):
        self.sessions += 1
        yield self

    async def terminals(self):
        if self.fail:
            raise self.fail
        return self._terminals

    async def table(self, endpoint, seconds):
        self.tables.append((endpoint, seconds))
        return self.rows[endpoint]

    async def locations(self, endpoint):
        return []

    async def distance(self, origin, destination):
        self.requests.append((origin, destination))
        return self.distances.get((origin, destination))
