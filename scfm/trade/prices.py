"""UEX commodity prices, through the shared UEX client and its rate limit (trading plan).

Fetched live and cached in memory only: nothing from UEX is committed or shipped.
"""
from __future__ import annotations

PRICES_SECONDS = 30 * 60
COMMODITIES_SECONDS = 12 * 60 * 60


async def load_prices(session) -> list[dict]:
    """Every price of every terminal. RouteUnavailable when UEX cannot be read."""
    return await session.table("commodities_prices_all", PRICES_SECONDS)


async def load_commodities(session) -> list[dict]:
    return await session.table("commodities", COMMODITIES_SECONDS)
