"""UEX commodity prices, through the shared UEX client and its rate limit (trading plan).

Fetched live and cached in memory only: nothing from UEX is committed or shipped. Prices the player's own
pictures showed are laid over them (scfm/price_reader.py), for every user of `load_prices`.
"""
from __future__ import annotations

PRICES_SECONDS = 30 * 60
COMMODITIES_SECONDS = 12 * 60 * 60


async def load_prices(session) -> list[dict]:
    """Every price of every terminal. RouteUnavailable when UEX cannot be read."""
    rows = await session.table("commodities_prices_all", PRICES_SECONDS)
    reader = getattr(session, "read_prices", None)
    return rows if reader is None else reader.apply(rows)


async def load_commodities(session) -> list[dict]:
    return await session.table("commodities", COMMODITIES_SECONDS)
