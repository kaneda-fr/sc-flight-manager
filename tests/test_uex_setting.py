"""The UEX setting: off, SCFM never contacts api.uexcorp.uk; the rest keeps working."""
import asyncio
import json
import time

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from scfm.auto_route import AutoRoute
from scfm.haul_route import UEX_OFF, RouteUnavailable, UexDistances, _UexSession
from scfm.trade.cargo import TradeCargo
from scfm.trade.loop_service import AutoLoops
from scfm.trade.service import AutoTrade
from scfm.ui.server import StatusHub, make_app, serve
from scfm.uex_setting import UexSetting
from tests.test_auto_route import Planner
from tests.test_auto_route import state as contracts_state
from tests.test_trade_loop_service import state as trading_state
from tests.test_trade_loop_service import uex as triangle
from tests.trade_fixtures import NOW


class Wire:
    """In place of the network: what was asked, answered by the triangle of the loop tests."""

    def __init__(self, monkeypatch):
        self.asked, source = [], triangle()

        async def get(_client, _session, endpoint, query=None):
            self.asked.append(endpoint)
            if endpoint == "terminals":
                return await source.terminals()
            if endpoint == "terminals_distances":
                return {"distance": 5}
            if endpoint.startswith("commodities"):
                return await source.table(endpoint, 0)
            return []
        monkeypatch.setattr(UexDistances, "_request", get)


async def until(condition):
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


# ---- the client ----

def test_off_refuses_every_lookup_cached_or_not_without_a_request(monkeypatch):
    wire = Wire(monkeypatch)

    async def go():
        client = UexDistances()
        source = _UexSession(client, None)
        lookups = (lambda: source.terminals(), lambda: source.locations("cities"),
                   lambda: source.table("commodities", 60), lambda: source.distance(1, 2))
        for look in lookups:
            await look()
        assert len(wire.asked) == 4
        client.enabled = False
        for look in lookups:
            with pytest.raises(RouteUnavailable, match="UEX is off"):
                await look()
        with pytest.raises(RouteUnavailable, match="UEX is off"):
            await client._get(None, "terminals")
        assert len(wire.asked) == 4
    asyncio.run(go())


# ---- the setting and its file ----

def load(path):
    async def go():
        hub, client = StatusHub(), UexDistances()
        await UexSetting(hub, client, path).load()
        assert hub.snapshot()["uex"] == {"enabled": client.enabled}
        return client.enabled
    return asyncio.run(go())


def test_on_by_default_and_remembered(tmp_path):
    path = tmp_path / "new" / "uex.json"
    assert load(None) is True and load(path) is True and not path.exists()

    async def turn(enabled):
        hub, client = StatusHub(), UexDistances()
        out = await UexSetting(hub, client, path).set(enabled)
        assert client.enabled is enabled and hub.snapshot()["uex"] == {"enabled": enabled}
        return out
    assert asyncio.run(turn(False)) == {"enabled": False, "saved": True}
    assert load(path) is False
    assert asyncio.run(turn(True)) == {"enabled": True, "saved": True}
    assert load(path) is True


@pytest.mark.parametrize("junk", ["", "{", "[]", "{}", '{"enabled": 1}', '{"enabled": "yes"}', "\udcff"])
def test_an_unreadable_choice_stays_off(tmp_path, junk):
    path = tmp_path / "uex.json"
    path.write_bytes(junk.encode("utf-8", "surrogateescape"))
    assert load(path) is False


def test_a_choice_that_cannot_be_saved_still_applies_and_says_so(tmp_path):
    (tmp_path / "file").write_text("x")

    async def go():
        client = UexDistances()
        out = await UexSetting(StatusHub(), client, tmp_path / "file" / "uex.json").set(False)
        assert out == {"enabled": False, "saved": False} and client.enabled is False
    asyncio.run(go())


# ---- the running app ----

def test_off_at_the_start_nothing_is_asked_then_on_and_off_again(tmp_path, monkeypatch):
    wire = Wire(monkeypatch)
    path = tmp_path / "uex.json"
    path.write_text(json.dumps({"enabled": False}))

    async def go():
        hub = StatusHub()
        hub.publish(**trading_state())
        runner, port = await serve(hub, uex_path=path)
        def status(key):
            return (hub.snapshot().get(key) or {}).get("status")
        try:
            await until(lambda: status("trade") == status("trade_loops") == "unavailable")
            await asyncio.sleep(1.5)                       # past the services' own delay
            snap = hub.snapshot()
            assert snap["trade"]["message"] == snap["trade_loops"]["message"] == UEX_OFF
            assert snap["location_services"] is None and wire.asked == []

            async with aiohttp.ClientSession() as c:
                r = await c.post(f"http://127.0.0.1:{port}/api/uex", json={"enabled": True})
                assert await r.json() == {"enabled": True, "saved": True}
                await until(lambda: status("trade") == status("trade_loops") == "ok")
                assert "terminals" in wire.asked and json.loads(path.read_text()) == {"enabled": True}
                await c.post(f"http://127.0.0.1:{port}/api/uex", json={"enabled": False})
                await until(lambda: status("trade") == status("trade_loops") == "unavailable")
        finally:
            await runner.cleanup()
    asyncio.run(go())


def test_each_service_follows_the_setting_at_once(monkeypatch):
    wire = Wire(monkeypatch)

    async def go():
        hub, client = StatusHub(), UexDistances()
        setting = UexSetting(hub, client, None)
        await setting.load()
        trade = AutoTrade(hub, client, None, debounce=0, clock=lambda: NOW)
        cargo = TradeCargo(hub, client, None, debounce=0, clock=lambda: NOW)
        loops = AutoLoops(hub, client, None, debounce=0, cargo=cargo, clock=lambda: NOW)
        tasks = [asyncio.create_task(s.run()) for s in (trade, cargo, loops)]
        try:
            hub.publish(**trading_state())
            await until(lambda: cargo._station[0] == "Alpha")
            await until(lambda: (hub.snapshot().get("trade_loops") or {}).get("status") == "ok")
            await setting.set(False)
            await until(lambda: hub.snapshot()["trade_loops"]["status"] == "unavailable")
            await until(lambda: hub.snapshot()["trade"]["status"] == "unavailable")
            assert hub.snapshot()["trade_loops"]["loops"] == [] and hub.snapshot()["trade"]["buys"] == []
            assert cargo._station[0] is None
            asked = len(wire.asked)
            hub.publish(**trading_state("Bravo", wallet=5_000_000))
            await asyncio.sleep(0.2)
            assert len(wire.asked) == asked
            started = time.monotonic()
            await setting.set(True)
            await until(lambda: hub.snapshot()["trade_loops"]["status"] == "ok" and cargo._station[0] == "Bravo")
            assert time.monotonic() - started < 9          # not the retry a minute later
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(go())


def test_the_cargo_route_follows_the_setting():
    async def go():
        hub, planner = StatusHub(), Planner()
        task = asyncio.create_task(AutoRoute(hub, planner, debounce=0, retry=60).run())
        def status():
            return (hub.snapshot().get("haul_route") or {}).get("status")
        try:
            planner.fail = UEX_OFF
            hub.publish(uex={"enabled": False}, **contracts_state())
            await until(lambda: status() == "unavailable")
            assert hub.snapshot()["haul_route"]["message"] == UEX_OFF
            planner.fail = None
            hub.publish(uex={"enabled": True})
            await until(lambda: status() == "ok")
            planner.fail = UEX_OFF
            hub.publish(uex={"enabled": False})
            await until(lambda: status() == "unavailable")
            assert "route" not in hub.snapshot()["haul_route"]
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    asyncio.run(go())


# ---- POST /api/uex ----

def test_the_endpoint_checks_its_body_and_is_guarded():
    asked = []

    async def on_uex(enabled):
        asked.append(enabled)
        return {"enabled": enabled, "saved": True}

    async def go():
        async with TestClient(TestServer(make_app(StatusHub(), on_uex=on_uex))) as c:
            answers = [(await c.post("/api/uex", json=body)).status
                       for body in ({"enabled": False}, {"enabled": 0}, {"enabled": None}, {}, [])]
            assert answers == [200, 400, 400, 400, 400] and asked == [False]
            r = await c.post("/api/uex", json={"enabled": True}, headers={"Origin": "http://evil.example"})
            assert r.status == 403
            assert (await c.post("/api/uex", data="enabled=1")).status == 415
        async with TestClient(TestServer(make_app(StatusHub()))) as c:
            assert (await c.post("/api/uex", json={"enabled": False})).status == 404
    asyncio.run(go())
