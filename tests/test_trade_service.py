"""The hub `trade` key, the shared UEX table cache and POST /api/trade."""
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from scfm.auto_route import route_key
from scfm.haul_route import RouteUnavailable, UexDistances, _UexSession
from scfm.trade import prices as trade_prices
from scfm.trade.service import AutoTrade
from scfm.ui.server import StatusHub, make_app
from tests.trade_fixtures import NOW, Uex, buy, commodity, sell, terminal

DEBOUNCE, RETRY = 0.01, 0.1


def uex():
    return Uex([terminal(1, "Home"), terminal(3, "Near"), terminal(4, "Far")],
               [buy(1, 1, 10), sell(1, 3, 15), sell(1, 4, 20)], [commodity(1, "Tin")],
               {(1, 3): 1, (1, 4): 500})


def state(place="Home", wallet=1000, capacity=80, loaded=0, contracts=False, link="live", ship=None):
    active = [{"id": "c", "kind": "cargo", "legs": [
        {"id": "p", "action": "pickup", "place": "Home", "done": False}]}] if contracts else []
    values = {"location_hierarchy": ["Sys", place]}
    if wallet is not None:
        values["uec_balance"] = wallet
    return {"link": link, "cockpit": {"status": "live", "values": values},
            "cargo": {"loaded_scu": loaded, "capacity_scu": ship},
            "missions": {"status": "ok", "active": active,
                         "capacity": None if capacity is None else {"capacity_scu": capacity}}}


def route(snap, *stops, peak=30, status="ok"):
    return {"haul_route": {"status": status, "key": route_key(snap),
                           "route": {"peak_scu": peak, "stops": [{"place": p} for p in stops]}}}


def drive(scenario, client=None, path=None, refresh=60):
    async def go():
        hub, source = StatusHub(), client or uex()
        service = AutoTrade(hub, source, path, debounce=DEBOUNCE, retry=RETRY, clock=lambda: NOW, refresh=refresh)
        task = asyncio.create_task(service.run())

        async def publish(snap=None, wait=0.05):
            if snap is not None:
                hub.publish(**snap)
            await asyncio.sleep(wait)
            return hub.snapshot()["trade"]

        try:
            await scenario(publish, source, service)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(go())


def test_buys_here_are_published():
    async def scenario(publish, source, service):
        assert (await publish())["status"] == "none"
        out = await publish(state())
        assert (out["status"], out["place"], out["rank"], out["budget_share"]) == ("ok", "Home", "hour", 0.5)
        assert (out["budget_auec"], out["room_scu"], out["on_route"]) == (500, 80, False)
        assert [r["sell_place"] for r in out["buys"]] == ["Near"]
        assert [r["sell_place"] for r in out["buys"][0]["others"]] == ["Far"]
        assert out["buys"][0]["quantity_scu"] == 50 and "message" not in out
        assert source.tables == [("commodities_prices_all", 1800), ("commodities", 43200)]
        json.dumps(out)
    drive(scenario)


@pytest.mark.parametrize("snap", [state(link="waiting"), state(place="Nowhere")])
def test_none_away_from_a_trading_station(snap):
    async def scenario(publish, source, service):
        await publish(state())
        out = await publish(snap)
        assert out["status"] == "none" and out["buys"] == []
    drive(scenario)


def test_wallet_and_capacity_recalculate():
    async def scenario(publish, source, service):
        assert (await publish(state()))["buys"][0]["quantity_scu"] == 50
        count = source.sessions
        await publish(state())
        assert source.sessions == count                     # nothing changed
        out = await publish(state(wallet=None))
        assert (out["budget_auec"], out["buys"][0]["quantity_scu"]) == (None, 80)
        assert (await publish(state(capacity=20)))["room_scu"] == 20
    drive(scenario)


def test_the_cargo_log_does_not_shrink_the_room():
    async def scenario(publish, source, service):
        assert (await publish(state(loaded=50)))["room_scu"] == 80
    drive(scenario)


def test_the_capacity_falls_back_to_the_ship_table():
    async def scenario(publish, source, service):
        assert (await publish(state(capacity=None, ship=46)))["room_scu"] == 46
        assert (await publish(state(capacity=20, ship=46)))["room_scu"] == 20
    drive(scenario)


def test_unknown_capacity_is_unavailable():
    async def scenario(publish, source, service):
        out = await publish(state(capacity=None))
        assert (out["status"], out["message"], out["buys"]) == ("unavailable", "Hold capacity unknown.", [])
    drive(scenario)


def test_the_advice_is_recalculated_while_shown_and_the_rows_stay_up():
    client = uex()

    async def scenario(publish, source, service):
        await publish()                                             # let the service start
        seen = []
        real = service._hub.publish
        service._hub.publish = lambda **parts: (seen.append(parts["trade"]) if "trade" in parts else None,
                                                real(**parts))
        await publish(state(), wait=0.2)
        assert source.sessions >= 3
        assert [b["status"] for b in seen] == ["loading", "ok"]     # unchanged advice is not republished
        source.fail = RouteUnavailable("down")
        out = await publish(wait=0.2)
        assert out["status"] == "ok" and out["buys"]                 # a failed refresh keeps them
        source.fail = None
        source.rows["commodities_prices_all"] = [buy(1, 1, 10), sell(1, 3, 40)]
        assert (await publish(wait=RETRY * 2))["buys"][0]["price_sell"] == 40
    drive(scenario, client, refresh=0.05)


def test_no_refresh_away_from_a_trading_station():
    async def scenario(publish, source, service):
        await publish(state(place="Nowhere"), wait=0.2)
        assert source.sessions == 1
    drive(scenario, refresh=0.05)


def test_contracts_limit_the_sale_places_to_the_route():
    async def scenario(publish, source, service):
        snap = state(contracts=True, loaded=70)
        out = await publish(snap)
        assert out["status"] == "unavailable" and out["message"]
        out = await publish(route(snap, "Home", "Far"))
        assert (out["status"], out["on_route"], out["room_scu"]) == ("ok", True, 50)
        assert [r["sell_place"] for r in out["buys"]] == ["Far"]
        assert (await publish(route(snap, "Far", status="calculating")))["status"] == "unavailable"
        stale = route(snap, "Far")
        stale["haul_route"]["key"] = "older"
        assert (await publish(stale))["status"] == "unavailable"
    drive(scenario)


def test_a_failure_is_retried():
    client = uex()
    client.fail = RouteUnavailable("The UEX terminal catalog is unavailable.")

    async def scenario(publish, source, service):
        out = await publish(state())
        assert out["status"] == "unavailable" and "catalog" in out["message"]
        source.fail = None
        assert (await publish(wait=RETRY * 2))["status"] == "ok"
    drive(scenario, client)


def test_an_unexpected_error_does_not_end_the_service():
    client = uex()
    client.fail = KeyError("boom")

    async def scenario(publish, source, service):
        assert (await publish(state()))["status"] == "unavailable"
        source.fail = None
        assert (await publish(state(wallet=2000)))["status"] == "ok"
    drive(scenario, client)


def test_a_stale_calculation_is_cancelled():
    client = uex()
    started = []

    async def scenario(publish, source, service):
        real = source.distance

        async def slow(origin, destination):
            started.append(destination)
            if len(started) <= 2:
                await asyncio.sleep(10)
            return await real(origin, destination)

        source.distance = slow
        await publish(state(wallet=200))
        out = await publish(state(wallet=1000))
        assert (out["status"], out["budget_auec"]) == ("ok", 500)
    drive(scenario, client)


def test_settings_are_applied_saved_and_read_back(tmp_path):
    path = tmp_path / "trade.json"

    async def change(publish, source, service):
        await publish(state())
        assert await service.apply("budget", 1.0) == {"budget_share": 1.0, "rank": "hour"}
        await service.apply("rank", "run")
        out = await publish()
        assert (out["budget_share"], out["rank"], out["budget_auec"]) == (1.0, "run", 1000)
        assert out["buys"][0]["sell_place"] == "Far"
    drive(change, path=path)
    assert json.loads(path.read_text()) == {"budget_share": 1.0, "rank": "run"}

    async def read(publish, source, service):
        out = await publish(state())
        assert (out["budget_share"], out["rank"]) == (1.0, "run")
    drive(read, path=path)


@pytest.mark.parametrize("text", [None, "not json", "[1]", '{"budget_share": true, "rank": "best"}'])
def test_a_bad_settings_file_gives_the_defaults(tmp_path, text):
    path = tmp_path / "trade.json"
    if text is not None:
        path.write_text(text)

    async def scenario(publish, source, service):
        out = await publish(state())
        assert (out["budget_share"], out["rank"]) == (0.5, "hour")
    drive(scenario, path=path)


@pytest.mark.parametrize(("op", "value"), [("budget", 0.3), ("budget", True), ("budget", "0.5"),
                                           ("rank", "day"), ("rank", None), ("pin", 1), (None, 1)])
def test_bad_settings_are_refused(op, value):
    async def scenario():
        with pytest.raises(ValueError):
            await AutoTrade(StatusHub(), uex(), None).apply(op, value)
    asyncio.run(scenario())


def test_the_shared_client_caches_tables_and_keeps_the_rate_limit():
    provider, calls = UexDistances(), []

    async def get(session, endpoint, query=None):
        calls.append(endpoint)
        return [{"id": 1}]

    async def scenario():
        provider._get = get
        session = _UexSession(provider, None)
        for _ in range(2):
            assert await trade_prices.load_prices(session) == [{"id": 1}]
            assert await trade_prices.load_commodities(session) == [{"id": 1}]
        async with provider.session() as real:
            assert real.provider is provider
        assert calls == ["commodities_prices_all", "commodities"]

        async def down(session, endpoint, query=None):
            return None
        provider._get = down
        provider._tables.clear()
        with pytest.raises(RouteUnavailable):
            await trade_prices.load_prices(session)
    asyncio.run(scenario())


def test_trade_endpoint_is_guarded_and_validates():
    async def on_trade(op, value):
        if op != "rank":
            raise ValueError("bad op")
        return {"rank": value}

    async def scenario():
        async with TestClient(TestServer(make_app(StatusHub(), on_trade=on_trade))) as c:
            r = await c.post("/api/trade", json={"op": "rank", "value": "run"})
            assert (r.status, await r.json()) == (200, {"rank": "run"})
            assert (await c.post("/api/trade", json={"op": "x", "value": 1})).status == 400
            assert (await c.post("/api/trade", json={"value": 1})).status == 400
            assert (await c.post("/api/trade", data="op=rank")).status == 415
            r = await c.post("/api/trade", json={}, headers={"Origin": "http://evil.example"})
            assert r.status == 403
        async with TestClient(TestServer(make_app(StatusHub()))) as c:
            assert (await c.post("/api/trade", json={"op": "rank", "value": "run"})).status == 404
    asyncio.run(scenario())


def test_choosing_the_current_setting_again_keeps_the_advice():
    async def scenario(publish, source, service):
        await publish(state())
        await service.apply("rank", "hour")
        out = await publish()
        assert out["status"] == "ok" and out["buys"]
    drive(scenario)
