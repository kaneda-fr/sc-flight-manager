"""`trade_loops`: proposals, the pinned loop and its progress."""
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from scfm.trade.loop_service import AutoLoops, trade_ops
from scfm.ui.server import StatusHub, make_app
from tests.trade_fixtures import NOW, Uex, buy, commodity, sell, terminal

DEBOUNCE, RETRY = 0, 0.1


async def inline(func, /, *args, **kwargs):
    return func(*args, **kwargs)


async def settle():
    """With no debounce and no threads, the services' work is only turns of the event loop."""
    for _ in range(200):
        await asyncio.sleep(0)


def uex():
    """Alpha -> Bravo -> Charlie -> Alpha, one commodity a leg."""
    terminals = [terminal(1, "Alpha"), terminal(2, "Bravo"), terminal(3, "Charlie")]
    prices = [buy(1, 1, 1000), sell(1, 2, 3000), buy(2, 2, 1000), sell(2, 3, 3000),
              buy(3, 3, 1000), sell(3, 1, 3000)]
    distances = {(a, b): 5 for a in (1, 2, 3) for b in (1, 2, 3) if a != b}
    return Uex(terminals, prices, [commodity(1, "Tin"), commodity(2, "Salt"), commodity(3, "Gas")], distances)


def state(place="Alpha", wallet=10_000_000, capacity=100, contracts=False, link="live", share=0.5, rank="hour"):
    active = [{"id": "c", "kind": "cargo", "legs": [
        {"id": "p", "action": "pickup", "place": "Alpha", "done": False}]}] if contracts else []
    values = {"location_hierarchy": ["Sys", place]}
    if wallet is not None:
        values["uec_balance"] = wallet
    return {"link": link, "cockpit": {"status": "live", "values": values},
            "trade": {"budget_share": share, "rank": rank},
            "missions": {"status": "ok", "active": active,
                         "capacity": None if capacity is None else {"capacity_scu": capacity}}}


def drive(scenario, client=None, path=None, **kw):
    async def go():
        hub, source = StatusHub(), client or uex()
        service = AutoLoops(hub, source, path, debounce=DEBOUNCE, retry=RETRY, clock=lambda: NOW, **kw)
        task = asyncio.create_task(service.run())

        async def publish(snap=None, wait=None):               # a wait: for a timer under test
            if snap is not None:
                hub.publish(**snap)
            await (settle() if wait is None else asyncio.sleep(wait))
            return hub.snapshot()["trade_loops"]

        try:
            await scenario(publish, source, service)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(asyncio, "to_thread", inline)
        asyncio.run(go())


async def pin_the_triangle(publish, service):
    out = await publish(state())
    loop = next(x for x in out["loops"] if [s["place"] for s in x["stops"]] == ["Alpha", "Bravo", "Charlie"])
    await service.apply("pin", loop["id"])
    return await publish()


def test_proposals_from_a_station():
    async def scenario(publish, source, service):
        first = await publish()
        assert (first["status"], first["loops"], first["pinned"], first["current"], first["next"]) == (
            "none", [], None, None, None)
        out = await publish(state())
        assert out["status"] == "ok" and 1 <= len(out["loops"]) <= 5 and "message" not in out
        sets = [frozenset(s["place"] for s in x["stops"]) for x in out["loops"]]
        assert len(set(sets)) == len(sets)
        best = out["loops"][0]
        assert best["stops"][0]["place"] == "Alpha" and not best["losing"]
        rates = [x["profit_per_hour"] for x in out["loops"]]
        assert rates == sorted(rates, reverse=True)
        json.dumps(out)
        away = await publish(state("Deep space"))
        assert away["status"] == "none" and away["loops"] == []
    drive(scenario)


def test_contracts_stop_proposals_and_capacity_is_needed():
    async def scenario(publish, source, service):
        out = await publish(state(contracts=True))
        assert out["status"] == "paused" and out["loops"] == []
        out = await publish(state(capacity=None))
        assert out["status"] == "unavailable" and out["message"]
    drive(scenario)


def test_orbit_pairs_are_looked_up_once_and_capped():
    client = uex()

    async def scenario(publish, source, service):
        await publish(state())
        assert len(source.requests) == 3                        # three orbits, both directions alike
        await publish(state(wallet=9_000_000))
        assert len(source.requests) == 3
    drive(scenario, client)

    async def capped(publish, source, service):
        out = await publish(state())
        assert len(source.requests) == 1
        missing = [x["profit_per_hour"] is None for x in out["loops"]]
        assert missing == sorted(missing)                       # ranked last
    drive(capped, uex(), lookups=1)


def test_progress_round_the_loop_and_skip():
    async def scenario(publish, source, service):
        out = await pin_the_triangle(publish, service)
        assert (out["current"], out["next"], out["lap"]) == (0, 1, 1)
        out = await publish(state("Deep space"))
        assert (out["current"], out["next"]) == (None, 1) and out["pinned"]
        out = await publish(state("Alpha"))                     # landed again where it was
        assert (out["current"], out["next"]) == (0, 1)
        await publish(state("Deep space"))
        out = await publish(state("Bravo"))
        assert (out["current"], out["next"], out["lap"]) == (1, 2, 1)
        await publish(state("Deep space"))
        await service.apply("skip", None)
        out = await publish()
        assert (out["current"], out["next"], out["lap"]) == (None, 0, 1)
        out = await publish(state("Alpha"))
        assert (out["current"], out["next"], out["lap"]) == (0, 1, 2)
        await publish(state("Deep space"))
        await service.apply("skip", None)
        await service.apply("skip", None)
        out = await service.apply("skip", None)                 # past the start: a new lap
        assert (out["next"], out["lap"]) == (1, 3)
    drive(scenario)


def test_link_loss_moves_nothing_and_contracts_pause():
    async def scenario(publish, source, service):
        await pin_the_triangle(publish, service)
        out = await publish(state("Alpha", link="waiting"))
        assert (out["current"], out["next"]) == (0, 1)
        out = await publish(state("Bravo", contracts=True))
        assert (out["status"], out["current"], out["next"]) == ("paused", 0, 1) and out["pinned"]
        out = await publish(state("Bravo"))
        assert (out["current"], out["next"]) == (1, 2)
    drive(scenario)


def test_prices_refresh_at_a_stop_keeping_the_order_and_flag_a_losing_lap():
    async def scenario(publish, source, service):
        out = await pin_the_triangle(publish, service)
        tin = out["pinned"]["stops"][0]["buys"][0]
        source.rows["commodities_prices_all"] = [sell(1, 2, 100), buy(2, 2, 1000, 7), sell(2, 3, 1200)]
        await publish(state("Deep space"))
        out = await publish(state("Bravo"))
        stops = out["pinned"]["stops"]
        assert [s["place"] for s in stops] == ["Alpha", "Bravo", "Charlie"]
        assert stops[0]["buys"][0]["quantity_scu"] == tin["quantity_scu"]       # aboard
        assert stops[1]["sells"][0]["price"] == 100                            # at the fresh price
        assert [(b["commodity"], b["quantity_scu"]) for b in stops[1]["buys"]] == [("Salt", 7)]
        assert stops[2]["buys"] == [] and out["pinned"]["losing"]
    drive(scenario)


def test_the_return_is_sold_on_arrival_of_the_next_lap():
    async def scenario(publish, source, service):
        await pin_the_triangle(publish, service)
        for place in ("Deep space", "Bravo", "Deep space", "Charlie", "Deep space"):
            await publish(state(place))
        source.rows["commodities_prices_all"] = [
            r if r["id_commodity"] != 3 else {**r, "scu_buy": 4} for r in source.rows["commodities_prices_all"]]
        source.tables.clear()
        out = await publish(state("Alpha"))
        assert (out["current"], out["lap"]) == (0, 2)
        assert [(s["commodity"], s["quantity_scu"]) for s in out["pinned"]["stops"][0]["sells"]] == [("Gas", 100)]
        out = await publish(state("Deep space"))
        assert out["pinned"]["stops"][0]["sells"][0]["quantity_scu"] == 4      # the new lap's return
    drive(scenario)


def test_cargo_nobody_buys_stays_aboard_until_somebody_does():
    async def scenario(publish, source, service):
        await pin_the_triangle(publish, service)
        full = list(source.rows["commodities_prices_all"])
        source.rows["commodities_prices_all"] = [r for r in full if not (r["id_commodity"] == 1
                                                                         and r["price_sell"])]
        source.tables.clear()
        await publish(state("Deep space"))
        out = await publish(state("Bravo"))
        stops = out["pinned"]["stops"]
        assert [x for stop in stops for x in stop["sells"] if x["commodity"] == "Tin"] == []
        assert {"commodity": "Tin", "scu": 100} not in stops[0]["sells"]
        assert all(b["commodity"] != "Tin" for stop in stops for b in stop["buys"])
        assert [x["commodity"] for x in stops[0]["load_by_commodity"]] == ["Tin"]
        assert not out["pinned"]["losing"]                      # the Salt and the Gas still earn
        assert out["pinned"]["unsold"] == [{"commodity": "Tin", "scu": 100, "cost_auec": 100_000}]
        source.rows["commodities_prices_all"] = [*full, sell(1, 3, 2000)]
        await publish(state("Deep space"))
        out = await publish(state("Charlie"))
        assert ("Tin", 100) in [(s["commodity"], s["quantity_scu"]) for s in out["pinned"]["stops"][2]["sells"]]
        assert out["pinned"]["unsold"] == []
    drive(scenario)


def test_a_skipped_return_keeps_its_cargo_without_asking_to_buy_it_again():
    async def scenario(publish, source, service):
        await pin_the_triangle(publish, service)
        for place in ("Deep space", "Bravo", "Deep space", "Charlie", "Deep space"):
            await publish(state(place))
        await service.apply("skip", None)                       # Alpha, where the Gas was to go
        out = await publish()
        stops = out["pinned"]["stops"]
        assert (out["next"], out["lap"]) == (1, 2)
        assert [b["commodity"] for b in stops[0]["buys"]] == []
        assert [s["commodity"] for s in stops[0]["sells"]] == ["Gas"]       # at the next return
        assert any(x["commodity"] == "Gas" for x in stops[1]["load_by_commodity"])
    drive(scenario)


def test_the_pinned_loop_survives_a_restart_and_unpin(tmp_path):
    path = tmp_path / "trade_loop.json"

    async def first(publish, source, service):
        await pin_the_triangle(publish, service)
        await publish(state("Deep space"))
        await publish(state("Bravo"))
    drive(first, path=path)

    async def second(publish, source, service):
        out = await publish()                                   # no telemetry yet: still published
        assert (out["current"], out["next"], out["lap"]) == (1, 2, 1) and out["pinned"]["stops"]
        await publish(state("Deep space"))
        out = await publish(state("Charlie"))
        assert out["current"] == 2
        await service.apply("unpin", None)
        out = await publish()
        assert (out["pinned"], out["current"], out["next"], out["lap"]) == (None, None, None, 0)
    drive(second, path=path)
    assert json.loads(path.read_text()) is None


@pytest.mark.parametrize("text", ["not json", "[1]", '{"id": "x"}', '{"id": "x", "stops": 3}',
                                  '{"id":"x","stops":[{},{}],"trades":[],"carried":[],"lap":1,'
                                  '"current":9,"next":0,"dirty":null,"capacity":1,"left":null}'])
def test_a_damaged_file_gives_no_pinned_loop(tmp_path, text):
    path = tmp_path / "trade_loop.json"
    path.write_text(text)

    async def scenario(publish, source, service):
        out = await publish(state())
        assert out["pinned"] is None and out["status"] == "ok"
    drive(scenario, path=path)


@pytest.mark.parametrize(("op", "value"), [("pin", "nope"), ("pin", None), ("pin", [1]), ("skip", None),
                                           ("hop", 1)])
def test_bad_operations_are_refused(op, value):
    async def scenario():
        with pytest.raises(ValueError):
            await AutoLoops(StatusHub(), uex(), None).apply(op, value)
    asyncio.run(scenario())


def test_a_failure_is_retried_and_an_old_result_is_not_published():
    client = uex()
    client.fail = KeyError("boom")

    async def scenario(publish, source, service):
        assert (await publish(state()))["status"] == "unavailable"
        source.fail = None
        assert (await publish(wait=RETRY * 2))["status"] == "ok"
        real = source.table

        async def slow(endpoint, seconds):
            await asyncio.sleep(0.2)
            return await real(endpoint, seconds)

        source.table = slow
        await publish(state(wallet=50_000), wait=0.05)
        out = await publish(state("Deep space"), wait=0.6)
        assert out["status"] == "none" and out["loops"] == []
    drive(scenario, client)


def test_the_endpoint_refuses_an_unknown_loop():
    async def scenario():
        hub = StatusHub()
        app = make_app(hub, on_trade=trade_ops(None, AutoLoops(hub, uex(), None)))
        async with TestClient(TestServer(app)) as c:
            assert (await c.post("/api/trade", json={"op": "pin", "value": "nope"})).status == 400
            assert (await c.post("/api/trade", json={"op": "skip"})).status == 400
            r = await c.post("/api/trade", json={"op": "unpin"})
            assert (r.status, (await r.json())["pinned"]) == (200, None)
    asyncio.run(scenario())


def test_ops_are_dispatched():
    class Target:
        def __init__(self, name):
            self.name = name

        async def apply(self, op, value):
            return self.name

    async def scenario():
        op = trade_ops(Target("trade"), Target("loops"))
        assert [await op(o, 1) for o in ("budget", "rank", "pin", "unpin", "skip", None)] == [
            "trade", "trade", "loops", "loops", "loops", "trade"]
    asyncio.run(scenario())


def test_skipping_the_last_stop_keeps_the_lap_going():
    async def scenario(publish, source, service):
        await pin_the_triangle(publish, service)
        await publish(state("Deep space"))
        await publish(state("Bravo"))
        await publish(state("Deep space"))                      # the Salt is taken as bought
        await publish(state("Bravo"))
        out = await service.apply("skip", None)                 # Charlie, while back at Bravo
        assert (out["current"], out["next"], out["lap"]) == (1, 0, 1)
        out = await publish()
        stops = out["pinned"]["stops"]
        assert [b["commodity"] for b in stops[0]["buys"]] == ["Tin"]    # the lap goes on
        # nobody left buys the Salt: aboard, with no line naming a station
        assert [x for stop in stops for x in stop["sells"] if x["commodity"] == "Salt"] == []
        assert [b["commodity"] for b in stops[1]["buys"]] == []
        assert [stop["load_by_commodity"] for stop in stops[1:]] == [[{"commodity": "Salt", "scu": 100}]] * 2
        assert out["pinned"]["profit_auec"] > 0 and not out["pinned"]["losing"]
        await publish(state("Deep space"))
        out = await publish(state("Bravo"))                     # came back to where it left from
        assert (out["current"], out["next"]) == (1, 0)
    drive(scenario)


def test_a_skipped_sale_moves_to_a_later_buyer():
    async def scenario(publish, source, service):
        await pin_the_triangle(publish, service)
        source.rows["commodities_prices_all"].append(sell(1, 3, 2500))
        source.tables.clear()
        await publish(state("Deep space"))
        await service.apply("skip", None)                       # Bravo, where the Tin was to go
        out = await publish()
        stops = out["pinned"]["stops"]
        assert [(s["commodity"], s["price"]) for s in stops[2]["sells"]] == [("Tin", 2500)]
        assert stops[1]["buys"] == [] and out["next"] == 2
        assert max(s["load_after_scu"] for s in stops) <= 100
    drive(scenario)
