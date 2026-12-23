"""`trade_cargo`: the ledger the pilot writes, its hints, and the pinned loop around it."""
import asyncio
import datetime as dt
import json
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from scfm.trade.cargo import Ledger, TradeCargo
from scfm.trade.log_watch import TradeLog
from scfm.trade.loop_service import AutoLoops, trade_ops
from scfm.trade.service import AutoTrade
from scfm.ui.server import StatusHub, make_app, serve
from tests.test_trade_loop_service import state, uex
from tests.trade_fixtures import NOW, sell

GUID = "1a2b3c4d-0000-4000-8000-abcdefabcdef"


class Clock:
    now = NOW

    def __call__(self):
        return self.now


async def inline(func, /, *args, **kwargs):
    return func(*args, **kwargs)


async def settle():
    """With no debounce and no threads, the services' work is only turns of the event loop."""
    for _ in range(200):
        await asyncio.sleep(0)


class World:
    """Cargo and loop services on one hub, as serve() wires them."""

    def __init__(self, path=None, source=None, loop_path=None):
        self.hub, self.clock, self.source = StatusHub(), Clock(), source or uex()
        self.cargo = TradeCargo(self.hub, self.source, path, clock=self.clock, debounce=0)
        self.loops = AutoLoops(self.hub, self.source, loop_path, debounce=0, clock=self.clock,
                               cargo=self.cargo)

    async def pause(self, seconds=None):
        await (settle() if seconds is None else asyncio.sleep(seconds))

    async def __aenter__(self):
        self.tasks = [asyncio.create_task(self.cargo.run()), asyncio.create_task(self.loops.run())]
        await settle()
        return self

    async def __aexit__(self, *_):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    async def at(self, place="Alpha", wait=None, **kw):
        self.hub.publish(**{k: v for k, v in state(place, **kw).items() if k != "trade"})
        await self.pause(wait)

    async def op(self, name, value=None, wait=None):
        self.clock.now += 5                                     # not a double press
        out = await self.cargo.apply(name, value)
        await self.pause(wait)
        return out

    async def bought(self, commodity, scu, amount=None, **kw):
        value = {"commodity": commodity, "scu": scu, **({} if amount is None else {"amount_auec": amount})}
        return await self.op("bought", value, **kw)

    async def sold(self, commodity, scu, amount=None, **kw):
        value = {"commodity": commodity, "scu": scu, **({} if amount is None else {"amount_auec": amount})}
        return await self.op("sold", value, **kw)

    async def pin(self, place="Alpha"):
        await self.at(place)
        loop = next(x for x in self.hub.snapshot()["trade_loops"]["loops"]
                    if [s["place"] for s in x["stops"]] == ["Alpha", "Bravo", "Charlie"])
        await self.loops.apply("pin", loop["id"])
        await settle()

    @property
    def block(self):
        return self.hub.snapshot()["trade_cargo"]

    @property
    def aboard(self):
        return {x["commodity"]: x["scu"] for x in self.block["aboard"]}

    def stop(self, index):
        return self.hub.snapshot()["trade_loops"]["pinned"]["stops"][index]

    def lines(self, index, side):
        return [(x["commodity"], x["quantity_scu"], x["recorded"]) for x in self.stop(index)[side]]


def run(scenario, **kw):
    async def go():
        async with World(**kw) as world:
            await scenario(world)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(asyncio, "to_thread", inline)
        asyncio.run(go())


# ---- the ledger ----

def test_sales_take_the_oldest_lots_and_count_profit():
    ledger = Ledger()
    ledger.add("buy", commodity="Tin", scu=10, amount=1000, place="A")
    ledger.add("buy", commodity="Tin", scu=10, amount=2000, place="B")
    ledger.add("sell", commodity="Tin", scu=15, amount=4500)
    lots, profit, _ = ledger.state()
    assert [(x["scu"], x["cost"], x["place"]) for x in lots] == [(5, 1000, "B")]
    assert profit == 4500 - 2000


def test_undo_takes_back_ten_records_and_skips_what_was_assumed():
    ledger = Ledger()
    for _ in range(12):
        ledger.add("buy", commodity="Tin", scu=1, amount=1, place="A")
    for _ in range(10):
        ledger.undo()
    with pytest.raises(ValueError):
        ledger.undo()
    assert [x["commodity"] for x in ledger.lots] == ["Tin", "Tin"]


def test_what_a_departure_assumed_is_one_step():
    ledger = Ledger()
    ledger.add("buy", commodity="Tin", scu=10, amount=100, place="A")
    lot = ledger.lots[0]["id"]
    ledger.add("sell", commodity="Tin", scu=10, amount=300, lot=lot, departure="d1")
    ledger.add("buy", commodity="Gas", scu=5, amount=50, place="B", confirmed=False, departure="d1")
    ledger.add("buy", commodity="Salt", scu=5, amount=50, place="B", confirmed=False, departure="d1")
    assert ledger.last_record() == {"kind": "assumed", "commodity": None, "scu": None}
    assert ledger.state()[1] == 200
    again = Ledger.from_json(json.loads(json.dumps(ledger.to_json())))
    removed = again.undo()
    assert len(removed) == 3
    lots, profit, _ = again.state()
    assert [(x["commodity"], x["scu"], x["cost"], x["confirmed"]) for x in lots] == [("Tin", 10, 100, True)]
    assert profit == 0 and again.last_record()["kind"] == "buy"


def test_a_departure_step_counts_once_and_leaves_whole():
    ledger = Ledger()
    for commodity in ("Gas", "Salt", "Tin"):
        ledger.add("buy", commodity=commodity, scu=1, amount=1, place="A", departure="d1")
    for _ in range(9):
        ledger.add("buy", commodity="Tin", scu=1, amount=1, place="A")
    for _ in range(10):                                         # nine records and the departure
        ledger.undo()
    assert ledger.lots == []
    for commodity in ("Gas", "Salt"):
        ledger.add("buy", commodity=commodity, scu=1, amount=1, place="A", departure="d1")
    for _ in range(10):
        ledger.add("buy", commodity="Tin", scu=1, amount=1, place="A")
    for _ in range(10):
        ledger.undo()
    with pytest.raises(ValueError):                             # out of reach, both lots of it
        ledger.undo()
    assert [x["commodity"] for x in ledger.lots] == ["Gas", "Salt"]


def test_taking_back_an_assumed_sale_is_refused_above_the_hold():
    ledger = Ledger()
    ledger.add("buy", commodity="Tin", scu=80, amount=80, place="A")
    ledger.add("sell", commodity="Tin", scu=80, amount=90, lot="1", departure="d1")
    with pytest.raises(ValueError):
        ledger.undo(50)                                         # a smaller ship by now
    assert ledger.lots == []


def test_a_long_history_is_folded_without_losing_anything():
    ledger = Ledger()
    for _ in range(150):
        ledger.add("buy", commodity="Tin", scu=2, amount=20, place="A")
        ledger.add("sell", commodity="Tin", scu=1, amount=15)
    assert len(ledger.events) <= 101
    assert (ledger.loaded, ledger.state()[1]) == (150, 150 * 5)
    again = Ledger.from_json(json.loads(json.dumps(ledger.to_json())))
    assert again.state()[:2] == ledger.state()[:2]


# ---- records ----

def test_bought_sold_and_what_is_published():
    async def scenario(w):
        await w.at("Alpha")
        await w.bought("Tin", 10, 5000)
        await w.bought("Tin", 5)                                    # prefill: the station's price
        assert w.block["cost_auec"] == 10_000 and w.aboard == {"Tin": 15}
        assert [x["place"] for x in w.block["lots"]] == ["Alpha", "Alpha"]
        assert w.block["undo"] == {"kind": "buy", "commodity": "Tin", "scu": 5}
        await w.at("Bravo")
        assert w.block["aboard"][0]["price_here"] == 3000
        await w.sold("Tin", 15)
        assert (w.block["loaded_scu"], w.block["profit_auec"], w.block["lots"]) == (0, 35_000, [])
    run(scenario)


@pytest.mark.parametrize(("op", "value"), [
    ("bought", None), ("bought", {"commodity": "", "scu": 1}), ("bought", {"commodity": "Tin", "scu": 0}),
    ("bought", {"commodity": "Tin", "scu": -1}), ("bought", {"commodity": "Tin", "scu": True}),
    ("bought", {"commodity": "Tin", "scu": float("nan")}), ("bought", {"commodity": "Tin", "scu": 101}),
    ("bought", {"commodity": "Tin", "scu": 1, "amount_auec": -1}),
    ("bought", {"commodity": "Tin", "scu": 1, "amount_auec": 1.5}),
    ("bought", {"commodity": "Nowhere", "scu": 1}),                 # no price to prefill
    ("sold", {"commodity": "Tin", "scu": 1}), ("set", {"id": "9", "scu": 1}), ("set", 4),
    ("undo", None), ("dismiss", "x"),
])
def test_bad_values_are_refused(op, value):
    async def scenario(w):
        await w.at("Alpha")
        with pytest.raises(ValueError):
            await w.op(op, value)
        assert w.block["loaded_scu"] == 0
    run(scenario)


def test_the_hold_limits_and_overselling_is_refused():
    async def scenario(w):
        await w.at("Alpha")
        await w.bought("Tin", 60)
        with pytest.raises(ValueError):
            await w.bought("Tin", 41)
        with pytest.raises(ValueError):
            await w.sold("Tin", 61)
        await w.sold("Tin", 60, 1)
        await w.bought("Tin", 100)
        with pytest.raises(ValueError):
            await w.op("set", {"id": w.block["lots"][0]["id"], "scu": 101})
        await w.op("undo")                                          # the purchase of 100
        await w.op("undo")                                          # the sale: 60 back
        assert w.aboard == {"Tin": 60}
    run(scenario)


def test_a_double_press_records_once():
    async def scenario(w):
        await w.at("Alpha")
        value = {"commodity": "Tin", "scu": 10}
        await asyncio.gather(w.cargo.apply("bought", value), w.cargo.apply("bought", value))
        assert w.cargo.ledger.loaded == 10
        w.clock.now += 2
        await w.cargo.apply("bought", value)                        # meant twice
        assert w.cargo.ledger.loaded == 20
        await w.cargo.apply("undo", None)
        await w.cargo.apply("bought", value)                        # again after UNDO: not a double
        assert w.cargo.ledger.loaded == 20
    run(scenario)


def test_set_clear_and_undo():
    async def scenario(w):
        await w.at("Alpha")
        await w.bought("Tin", 10, 1000)
        lot = w.block["lots"][0]["id"]
        await w.op("set", {"id": lot, "scu": 4})
        assert (w.aboard, w.block["cost_auec"]) == ({"Tin": 4}, 400)
        await w.op("set", {"id": lot, "scu": 0})
        assert w.aboard == {} and w.block["undo"]["kind"] == "set"
        await w.op("undo")
        await w.op("clear")
        assert (w.aboard, w.block["undo"]["kind"], w.block["profit_auec"]) == ({}, "clear", 0)
        await w.op("undo")
        assert w.aboard == {"Tin": 4}
    run(scenario)


def test_the_ledger_survives_a_restart(tmp_path):
    path = tmp_path / "trade_cargo.json"
    seen = []

    async def first(w):
        await w.at("Alpha")
        await w.bought("Tin", 10, 1000)
        await w.sold("Tin", 4, 900)
        seen.append(w.block)

    async def second(w):
        assert w.block["lots"] == seen[0]["lots"] and w.block["profit_auec"] == seen[0]["profit_auec"]
        assert w.block["undo"] == seen[0]["undo"]
        await w.op("undo")
        assert w.aboard == {"Tin": 10}

    run(first, path=path)
    run(second, path=path)


def test_an_unreadable_file_is_set_aside(tmp_path):
    path = tmp_path / "trade_cargo.json"
    path.write_text('{"seq": "no"}')

    async def scenario(w):
        await w.at("Alpha")
        assert w.block["lots"] == [] and (tmp_path / "trade_cargo.bad").exists()
    run(scenario, path=path)


# ---- room ----

def test_cargo_aboard_takes_room_from_buy_here_and_new_loops():
    async def scenario(w):
        trade = AutoTrade(w.hub, w.source, None, debounce=0)
        task = asyncio.create_task(trade.run())
        await w.at("Alpha")
        await w.bought("Gas", 70, 100)
        await settle()
        assert w.hub.snapshot()["trade"]["room_scu"] == 30
        loops = w.hub.snapshot()["trade_loops"]["loops"]
        assert loops and all(s["load_after_scu"] <= 100 for x in loops for s in x["stops"])
        assert all(b["quantity_scu"] <= 30 for x in loops for s in x["stops"] for b in s["buys"])
        task.cancel()
    run(scenario)


# ---- with a pinned loop ----

def test_a_recorded_line_replaces_the_advice():
    async def scenario(w):
        await w.pin()
        assert w.lines(0, "buys") == [("Tin", 100, False)]
        await w.bought("Tin", 40)
        assert w.lines(0, "buys") == [("Tin", 40, True)]            # not advised again
        assert w.stop(0)["buys"][0]["cost_auec"] == 40_000
        assert w.lines(1, "sells") == [("Tin", 40, False)]
        assert w.stop(0)["load_after_scu"] == 40
        await w.at("Deep space")
        assert w.aboard == {"Tin": 40}                              # only what was recorded
        assert w.block["lots"][0]["confirmed"]
    run(scenario)


def test_nothing_recorded_takes_the_advice_as_unconfirmed():
    async def scenario(w):
        await w.pin()
        await w.at("Deep space")
        assert [(x["commodity"], x["scu"], x["confirmed"]) for x in w.block["lots"]] == [("Tin", 100, False)]
        assert w.block["undo"] == {"kind": "assumed", "commodity": None, "scu": None}
        await w.at("Alpha")
        await w.bought("Tin", 80)                                   # BOUGHT corrects the lot
        assert [(x["scu"], x["cost_auec"], x["confirmed"]) for x in w.block["lots"]] == [(80, 80_000, True)]
        assert w.lines(0, "buys") == [("Tin", 80, True)]
        await w.op("undo")
        assert w.aboard == {"Tin": 100} and not w.block["lots"][0]["confirmed"]
        await w.bought("Tin", 0)                                    # never bought
        assert w.aboard == {} and w.lines(0, "buys") == []
    run(scenario)


def test_leaving_after_a_sale_only_leaves_the_rest_aboard():
    async def scenario(w):
        await w.pin()
        await w.at("Deep space")
        await w.at("Bravo")
        await w.sold("Tin", 30)
        await w.at("Deep space")
        assert w.aboard == {"Tin": 70}                              # no Salt: it was not recorded
    run(scenario)


def test_an_assumed_sale_and_undo_after_leaving():
    async def scenario(w):
        await w.pin()
        await w.at("Deep space")
        await w.at("Bravo")
        await w.at("Deep space")
        assert w.aboard == {"Salt": 100}                            # Tin sold, Salt bought
        assert w.block["profit_auec"] == 200_000
        await w.at("Bravo")
        await w.sold("Salt", 25, 80_000)
        await w.at("Deep space")
        await w.op("undo")                                          # after leaving the stop
        assert w.aboard == {"Salt": 100}
        assert all(not x["recorded"] for x in w.stop(1)["sells"])
        assert w.hub.snapshot()["trade_loops"]["current"] is None
    run(scenario)


def test_undoing_what_was_assumed_puts_back_what_was_really_aboard():
    async def scenario(w):
        await w.pin()
        await w.bought("Tin", 100, 90_000)
        await w.at("Deep space")                                    # recorded: nothing assumed
        assert w.block["undo"]["kind"] == "buy"
        await w.at("Bravo")
        await w.at("Deep space")                                    # Tin sold, Salt bought: assumed
        assert w.aboard == {"Salt": 100} and w.block["profit_auec"] == 210_000
        assert w.block["undo"]["kind"] == "assumed"
        await w.op("undo")
        assert [(x["commodity"], x["scu"], x["cost_auec"], x["confirmed"]) for x in w.block["lots"]] == [
            ("Tin", 100, 90_000, True)]
        assert w.block["profit_auec"] == 0 and w.block["undo"]["kind"] == "buy"
        pinned = w.hub.snapshot()["trade_loops"]["pinned"]
        assert pinned["unsold"] == [{"commodity": "Tin", "scu": 100, "cost_auec": 90_000}]
        assert pinned["stops"][1]["buys"] == []
        assert pinned["stops"][1]["load_by_commodity"] == [{"commodity": "Tin", "scu": 100}]
    run(scenario)


def test_a_sale_taken_back_finds_a_later_buyer():
    source = uex()
    source.rows["commodities_prices_all"].append(sell(1, 3, 2500))  # Charlie buys Tin too

    async def scenario(w):
        await w.pin()
        for place in ("Deep space", "Bravo", "Deep space"):
            await w.at(place)
        await w.op("undo")
        assert ("Tin", 100, False) in w.lines(2, "sells")
        assert w.aboard == {"Tin": 100} and not w.block["lots"][0]["confirmed"]
    run(scenario, source=source)


def test_a_correction_sits_on_top_of_the_assumed_step():
    async def scenario(w):
        await w.pin()
        await w.at("Deep space")
        await w.op("set", {"id": w.block["lots"][0]["id"], "scu": 60})
        assert (w.aboard, w.block["undo"]["kind"]) == ({"Tin": 60}, "set")
        await w.op("undo")
        assert (w.aboard, w.block["undo"]["kind"]) == ({"Tin": 100}, "assumed")
        await w.op("undo")
        assert (w.aboard, w.block["undo"]) == ({}, None)
    run(scenario)


def test_after_undoing_it_the_stop_advises_again_when_landed_back():
    async def scenario(w):
        await w.pin()
        await w.at("Deep space")
        await w.op("undo")
        await w.at("Alpha")
        assert w.lines(0, "buys") == [("Tin", 100, False)]
        await w.at("Deep space")                                    # left again: assumed again
        assert w.aboard == {"Tin": 100} and w.block["undo"]["kind"] == "assumed"
    run(scenario)


def test_the_assumed_step_survives_a_restart(tmp_path):
    paths = {"path": tmp_path / "trade_cargo.json", "loop_path": tmp_path / "trade_loop.json"}

    async def first(w):
        await w.pin()
        await w.at("Deep space")

    async def second(w):
        assert w.block["undo"]["kind"] == "assumed"
        await w.op("undo")
        assert w.block["lots"] == []

    run(first, **paths)
    run(second, **paths)


def test_cargo_from_before_the_pin_takes_room_and_is_offered_for_sale():
    source = uex()
    source.rows["commodities_prices_all"].append(sell(3, 2, 2000))  # Bravo buys Gas

    async def scenario(w):
        await w.at("Alpha")
        await w.bought("Gas", 60, 600)
        await w.pin()
        assert all(b["quantity_scu"] <= 40 for k in range(3) for b in w.stop(k)["buys"])
        assert ("Gas", 60, False) in w.lines(0, "sells")        # Alpha, here, buys it
        await w.at("Deep space")
        await w.at("Bravo")
        await w.at("Deep space")
        assert w.aboard["Gas"] == 60                                # not the loop's: not assumed sold
        await w.loops.apply("unpin", None)
        assert w.cargo.ledger.loaded >= 60
    run(scenario, source=source)


def test_records_and_progress_survive_a_restart(tmp_path):
    paths = {"path": tmp_path / "trade_cargo.json", "loop_path": tmp_path / "trade_loop.json"}

    async def first(w):
        await w.pin()
        await w.bought("Tin", 40)

    async def second(w):
        await w.at("Alpha")
        assert w.lines(0, "buys") == [("Tin", 40, True)] and w.aboard == {"Tin": 40}
        await w.at("Deep space")
        assert w.aboard == {"Tin": 40}

    run(first, **paths)
    run(second, **paths)


def test_a_step_2_pinned_loop_is_dropped_cleanly(tmp_path):
    path = tmp_path / "trade_loop.json"
    stop = {"key": ["Sys", "a", "", ""], "place": "Alpha", "names": ["Alpha"], "terminal": {"id": 1},
            "leg": {"distance": 1, "seconds": 1, "source": "reference"}, "services": None}
    path.write_text(json.dumps({"id": "x", "capacity": 100, "trades": [["Tin", 0, 1, 5, 1, 2, 0]],
                                "stops": [stop, stop], "current": 0, "next": 1, "lap": 1, "carried": None,
                                "dirty": None, "left": None}))

    async def scenario(w):
        await w.at("Alpha")
        out = w.hub.snapshot()["trade_loops"]
        assert out["pinned"] is None and out["status"] == "ok" and w.block["lots"] == []
    run(scenario, loop_path=path)


def test_a_record_during_a_recalculation_discards_the_old_answer():
    async def scenario(w):
        await w.pin()
        await w.at("Deep space")
        real = w.source.table

        async def slow(endpoint, seconds):
            await asyncio.sleep(0.15)
            return await real(endpoint, seconds)

        w.source.table = slow
        await w.at("Bravo", wait=0.05)                              # recalculating
        await w.sold("Tin", 100, wait=0)
        await w.op("bought", {"commodity": "Salt", "scu": 10, "amount_auec": 1}, wait=0.8)
        assert w.lines(1, "buys") == [("Salt", 10, True)] and w.aboard == {"Salt": 10}
    run(scenario)


# ---- hints ----

def test_a_wallet_move_hints_the_one_line_that_fits():
    async def scenario(w):
        await w.pin()
        await w.at("Alpha", wallet=9_900_000)                       # 100 000: the Tin
        hint = w.block["hint"]
        assert {k: hint[k] for k in ("kind", "commodity", "scu", "amount_auec", "source")} == {
            "kind": "buy", "commodity": "Tin", "scu": 100, "amount_auec": 100_000, "source": "wallet"}
        await w.at("Alpha", wallet=9_899_000)                       # 1000: fits nothing
        assert w.block["hint"]["id"] == hint["id"]
        await w.op("dismiss", hint["id"])
        assert w.block["hint"] is None and w.block["lots"] == []
        await w.at("Alpha", wallet=9_800_000)
        assert w.block["hint"]
        await w.at("Deep space", wallet=9_800_000)                  # left the station
        assert w.block["hint"] is None
    run(scenario)


def test_two_lines_that_fit_give_no_hint():
    async def scenario(w):
        await w.at("Alpha")
        w.hub.publish(trade={"status": "ok", "place": "Alpha", "buys": [
            {"commodity": c, "quantity_scu": 10, "price_buy": 100} for c in ("Tin", "Gas")]})
        await w.at("Alpha", wallet=9_999_000)
        assert w.block["hint"] is None
    run(scenario)


def request(kind="sell", scu=100, amount=300_000):
    return SimpleNamespace(kind=kind, guid=GUID, quantity_scu=scu, amount_auec=amount)


def test_a_log_hint_wins_and_teaches_the_guid_when_recorded():
    learned = []

    async def scenario(w):
        w.cargo.guid_learned = lambda g, c: learned.append((g, c))
        await w.at("Alpha")
        await w.bought("Tin", 100)
        await w.at("Bravo")
        w.cargo.log_trade(request(), None, False)
        hint = w.block["hint"]
        assert (hint["source"], hint["commodity"], hint["amount_auec"]) == ("log", "Tin", 300_000)
        await w.at("Bravo", wallet=10_300_000)
        assert w.block["hint"]["id"] == hint["id"]                  # the wallet does not replace it
        await w.op("sold", {"commodity": "Tin", "scu": 100, "amount_auec": 300_000, "hint_id": hint["id"]})
        assert learned == [(GUID, "Tin")] and w.block["hint"] is None
    run(scenario)


def test_an_unknown_guid_with_no_fitting_line_has_no_commodity():
    async def scenario(w):
        await w.at("Bravo")
        w.cargo.log_trade(request(amount=1), 1.0, True)
        assert w.block["hint"]["commodity"] is None and w.block["hint"]["amount_auec"] == 1
    run(scenario)


@pytest.mark.parametrize("scu, expected", [
    (504, "Silicon"), (321, "Scrap"),
    (None, None),                       # the amounts alone fit both
    (400, None),                        # fits neither: no guess
])
def test_the_quantity_settles_lines_of_nearly_the_same_cost(scu, expected):
    async def scenario(w):
        await w.at("Alpha")
        w.hub.publish(trade={"status": "ok", "place": "Alpha", "buys": [
            {"commodity": "Silicon", "quantity_scu": 504, "price_buy": 1964},
            {"commodity": "Scrap", "quantity_scu": 321, "price_buy": 3109}]})
        w.cargo.log_trade(request("buy", amount=989_856, scu=scu), 989_856, True)
        assert w.block["hint"]["commodity"] == expected
    run(scenario)


def test_the_real_trade_log_teaches_and_names(tmp_path):
    def line(second):
        return (f"<2030-01-02T03:00:{second:02d}Z> [Notice] <X::SendCommoditySellRequest> Sending - "
                f"amount[300000.000000] resourceGUID[{GUID}] autoLoading[0] quantity[100] "
                "transactionMode[Location]")

    clock = SimpleNamespace(second=0)
    log = TradeLog(tmp_path / "trade_guids.json",
                   clock=lambda: dt.datetime(2030, 1, 2, 3, 0, clock.second, tzinfo=dt.UTC))

    async def scenario(w):
        log.attach(w.cargo)
        task = asyncio.create_task(log.run(w.hub))
        await w.at("Alpha")
        await w.bought("Tin", 100)
        await w.at("Bravo", wallet=1000)
        clock.second = 10
        log.line(line(10))
        await w.at("Bravo", wallet=301_000)
        hint = w.block["hint"]
        assert (hint["source"], hint["kind"], hint["commodity"]) == ("log", "sell", "Tin")
        await w.op("sold", {"commodity": "Tin", "scu": 100, "hint_id": hint["id"]})
        assert log.name_of(GUID) == "Tin"
        await w.at("Alpha", wallet=301_000)                         # nothing aboard, nothing advised
        clock.second = 30
        log.line(line(30))
        await w.at("Alpha", wallet=601_000)
        assert w.block["hint"]["commodity"] == "Tin"
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await log.flush()
    run(scenario)
    assert json.loads((tmp_path / "trade_guids.json").read_text()) == {GUID: "Tin"}


# ---- wiring ----

def test_the_endpoint_records_and_refuses():
    async def go():
        hub = StatusHub()
        cargo = TradeCargo(hub, uex(), None)
        app = make_app(hub, on_trade=trade_ops(None, AutoLoops(hub, uex(), None, cargo=cargo), cargo))
        async with TestClient(TestServer(app)) as c:
            ok = await c.post("/api/trade", json={"op": "bought", "value": {
                "commodity": "Tin", "scu": 3, "amount_auec": 30}})
            assert (ok.status, (await ok.json())["loaded_scu"]) == (200, 3)
            bad = await c.post("/api/trade", json={"op": "sold", "value": {"commodity": "Tin", "scu": 4}})
            assert bad.status == 400
    asyncio.run(go())


def test_serve_attaches_the_trade_log():
    attached = []

    async def go():
        runner, _ = await serve(StatusHub(), port=0, trade_log=SimpleNamespace(attach=attached.append))
        await runner.cleanup()
    asyncio.run(go())
    assert [type(x) for x in attached] == [TradeCargo]


# ---- anything in any order ----

NAMES = st.sampled_from(["Tin", "Salt", "Gas"])
SCU = st.sampled_from([0, 1, 40, 100, 130])
OPS = st.one_of(
    st.tuples(st.just("go"), st.sampled_from(["Alpha", "Bravo", "Charlie", "Deep space"])),
    st.tuples(st.sampled_from(["bought", "sold"]), NAMES, SCU),
    st.tuples(st.just("set"), st.integers(0, 3), SCU),
    st.tuples(st.sampled_from(["undo", "clear", "skip"])),
)


def settled(w):
    loads = [lot["scu"] for lot in w.cargo.ledger.lots]
    assert all(x > 0 for x in loads) and sum(loads) <= 100
    assert all(lot["cost"] >= 0 for lot in w.cargo.ledger.lots)
    pinned = w.hub.snapshot()["trade_loops"]["pinned"]
    for stop in pinned["stops"] if pinned else []:
        assert 0 <= stop["load_after_scu"] <= 100
        assert all(x["scu"] >= 0 for x in stop["load_by_commodity"])


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(ops=st.lists(OPS, min_size=1, max_size=14))
def test_any_sequence_keeps_the_ledger_sound(tmp_path_factory, ops):
    path = tmp_path_factory.mktemp("cargo") / "trade_cargo.json"

    async def scenario(w):
        await w.pin()
        for op, *args in ops:
            try:
                if op == "go":
                    await w.at(args[0])
                elif op == "skip":
                    await w.loops.apply("skip", None)
                elif op in ("bought", "sold"):
                    await w.op(op, {"commodity": args[0], "scu": args[1]})
                elif op == "set":
                    lots = w.cargo.ledger.lots
                    if lots:
                        await w.op("set", {"id": lots[args[0] % len(lots)]["id"], "scu": args[1]})
                else:
                    await w.op(op)
            except ValueError:
                pass
            settled(w)
        await settle()
        settled(w)
        if path.exists():
            again = Ledger.from_json(json.loads(path.read_text()))
            assert again.state()[:2] == w.cargo.ledger.state()[:2]
            assert again.last_record() == w.cargo.ledger.last_record()

    run(scenario, path=path)
