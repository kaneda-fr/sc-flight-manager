"""The Price reader service: made-up pictures (files of any bytes), a fake engine and a fake UEX."""
import asyncio
import hashlib
import json
import logging
import os
from dataclasses import dataclass

import pytest
from aiohttp.test_utils import TestClient, TestServer

from scfm.gamedata.files import NoGame
from scfm.haul_route import UEX_OFF, RouteUnavailable
from scfm.ocr import models, worker
from scfm.price_reader import CANNOT_START, PriceReader
from scfm.trade.prices import load_prices
from scfm.trade.read_prices import PriceBook
from scfm.ui.server import StatusHub, make_app
from tests.trade_fixtures import NOW, Uex, buy, commodity, sell, terminal

BODIES = {"det.onnx": b"d" * 10, "rec.onnx": b"r" * 20}
FILES = tuple(models.Model(n, len(b), hashlib.sha256(b).hexdigest()) for n, b in BODIES.items())


@dataclass
class Row:
    side: str | None
    name: str
    commodity: str | None
    scu: int | None
    price: int | None
    sure: bool


@dataclass
class Reading:
    side: str | None
    rows: tuple
    missed: int = 0


def row(name="Tin", price=12, sure=True, side="buy", scu=300, commodity_name=...):
    return Row(side, name.upper(), name if commodity_name is ... else commodity_name, scu, price, sure)


def uex(terminals=None):
    return Uex(terminals or [terminal(1, "Home")],
               [{**buy(1, 1, 10), "price_sell": 20}, buy(2, 1, 100)], [commodity(1, "Tin"), commodity(2, "Salt")])


class Game:
    def __init__(self, folder):
        self.folder, self.missing = folder, False

    def exe(self):
        return None if self.missing else "game"

    def path(self):
        if self.missing:
            raise NoGame
        return self.folder.parent / "Data.p4k"

    def shoot(self, name="a.jpg", at=NOW + 5, size=4):
        path = self.folder / name
        path.write_bytes(b"p" * size)
        os.utime(path, (at, at))
        return path


class FakeChild:
    def __init__(self, rig):
        self.rig, self.running, self.started = rig, False, 0

    async def read(self, path, commodities):
        self.started += not self.running
        self.running = True
        self.rig.read_of.append((path.name, sorted(commodities)))
        got = self.rig.readings.pop(0) if self.rig.readings else Reading(None, ())
        if isinstance(got, Exception):
            self.running = False
            raise got
        return got

    async def close(self):
        self.running = False


class Rig:
    def __init__(self, tmp_path, *, source=None, installed=True, readings=(), place="Home"):
        self.now = NOW
        self.hub, self.uex = StatusHub(), source or uex()
        self.models = tmp_path / "ocr"
        shots = tmp_path / "ScreenShots"
        shots.mkdir(exist_ok=True)
        self.game = Game(shots)
        if installed:
            self.models.mkdir()
            for name, body in BODIES.items():
                (self.models / name).write_bytes(body)
        self.readings, self.read_of, self.fetched = list(readings), [], []
        self.child, self.gone = FakeChild(self), []
        self.choice, self.saved = tmp_path / "price_reader.json", tmp_path / "prices_read.json"
        self.book = PriceBook(self.saved, clock=lambda: self.now)
        self.reader = PriceReader(self.hub, self.choice, self.models, self.book, self.game, uex=self.uex,
                                  clock=lambda: self.now, child=self.child,
                                  download=self.download, files=FILES, discard=self.discard)
        if place:
            self.at(place)

    def at(self, place):
        self.hub.publish(link="live", cockpit={"status": "live",
                                               "values": {"location_hierarchy": ["Sys", place]}})

    def discard(self, path):
        self.gone.append(path.name)
        path.unlink()
        return True

    async def download(self, folder, progress, *, files):
        self.fetched.append(folder)
        progress(50)
        folder.mkdir(exist_ok=True)
        for name, body in BODIES.items():
            (folder / name).write_bytes(body)

    @property
    def state(self):
        return self.hub.snapshot()["price_reader"]

    async def look(self):
        """Two looks: the first sees the picture, the second finds its size unchanged."""
        await self.reader.tick()
        await self.reader.tick()
        return self.state

    async def shoot(self, *rows, side="buy", missed=0, name="a.jpg", at=NOW + 5):
        self.readings.append(Reading(side, rows, missed))
        self.game.shoot(name, at)
        return await self.look()


def run(tmp_path, scenario, **kw):
    async def go():
        rig = Rig(tmp_path, **kw)
        await rig.reader.load()
        await scenario(rig)
    asyncio.run(go())


def test_a_sure_row_is_used_at_once(tmp_path):
    async def go(rig):
        assert rig.state["installed"] and rig.state["enabled"] and rig.state["last"] is None
        before = rig.state["revision"]
        out = await rig.shoot(row(price=12), row("Salt", 90, scu=5), missed=1)
        assert out["last"] == {"at": NOW + 5, "place": "Home", "side": "buy", "used": 2, "check": 0, "missed": 1,
                               "reason": None, "unused": [], "total": 2, "doubtful": 0, "series": 1}
        assert out["check"] == [] and out["revision"] > before and not out["busy"] and out["message"] is None
        rows = await load_prices(Session(rig))
        assert {(r["id_commodity"], r["price_buy"], r["scu_buy"]) for r in rows if r["price_buy"]} == {
            (1, 12, 300), (2, 90, 5)}
        assert json.loads(rig.saved.read_text())[0]["at"] == NOW + 5
        assert rig.read_of == [("a.jpg", ["Salt", "Tin"])] and rig.child.started == 1
    run(tmp_path, go)


class Session:
    """What load_prices gets: the UEX session with the reader on it."""

    def __init__(self, rig):
        self.read_prices, self.table = rig.reader, rig.uex.table


def test_the_picture_is_read_once_and_only_when_its_size_stays(tmp_path):
    async def go(rig):
        rig.game.shoot(size=4)
        await rig.reader.tick()
        rig.game.shoot(size=8)          # still being written
        await rig.reader.tick()
        assert rig.read_of == []
        await rig.reader.tick()
        await rig.reader.tick()
        await rig.reader.tick()
        assert [n for n, _ in rig.read_of] == ["a.jpg"]
    run(tmp_path, go)


def test_pictures_from_before_scfm_started_are_left_alone(tmp_path):
    async def go(rig):
        rig.game.shoot("old.jpg", NOW - 100)
        rig.game.shoot("new.jpg", NOW + 1)
        await rig.look()
        assert [n for n, _ in rig.read_of] == ["new.jpg"]
    run(tmp_path, go)


def test_a_picture_that_is_no_terminal_changes_nothing_and_says_nothing(tmp_path):
    async def go(rig):
        await rig.shoot(row())
        before = dict(rig.state)
        out = await rig.shoot(side=None, missed=3, name="b.jpg")
        assert out == before
    run(tmp_path, go)


@pytest.mark.parametrize("price, sure", [(12, False), (21, True), (4, True)])
def test_a_doubtful_row_waits_for_the_player(tmp_path, price, sure):
    async def go(rig):
        out = await rig.shoot(row(price=price, sure=sure))
        (item,) = out["check"]
        assert (item["name"], item["price"], item["uex"], item["side"], item["place"]) == (
            "Tin", price, 10, "buy", "Home")
        assert (out["last"]["used"], out["last"]["check"]) == (0, 1) and rig.book.apply([]) == []
    run(tmp_path, go)


@pytest.mark.parametrize("price", [5, 20])
def test_twice_or_half_is_still_taken(tmp_path, price):
    async def go(rig):
        assert (await rig.shoot(row(price=price)))["last"]["used"] == 1
    run(tmp_path, go)


def test_the_sell_side_compares_with_uex_sell_price(tmp_path):
    async def go(rig):
        out = await rig.shoot(row(price=19, side="sell"), side="sell")
        assert out["last"]["used"] == 1
        (read,) = rig.book.apply([])
        assert (read["price_sell"], read["price_buy"], read["scu_buy"], read["scu_sell"]) == (19, 0, 0, 0)
    run(tmp_path, go)


def test_right_correct_and_drop(tmp_path):
    async def go(rig):
        out = await rig.shoot(row(price=50), row("Salt", 7, sure=False), row("Zinc", 7))
        assert [i["name"] for i in out["check"]] == ["Tin", "Salt"]     # Zinc: UEX lists none
        tin, salt = out["check"]
        out = await rig.reader.op("right", tin["id"])
        assert [i["name"] for i in out["check"]] == ["Salt"]
        assert sorted(r["price_buy"] for r in rig.book.apply([])) == [7, 50]          # Zinc's 7 was sure
        await rig.reader.op("correct", {"id": salt["id"], "price": 101})
        assert rig.state["check"] == []
        assert sorted(r["price_buy"] for r in rig.book.apply([])) == [7, 50, 101]
        for bad in (("right", tin["id"]), ("drop", None), ("correct", {"id": "x", "price": 1}),
                    ("nope", None), ("enable", 1)):
            with pytest.raises(ValueError):
                await rig.reader.op(*bad)
        out = await rig.shoot(row(price=999), name="b.jpg", at=NOW + 9)
        (item,) = out["check"]
        for price in (0, -1, 1.5, True, "12", None):
            with pytest.raises(ValueError):
                await rig.reader.op("correct", {"id": item["id"], "price": price})
        assert (await rig.reader.op("drop", item["id"]))["check"] == []
        assert sorted(r["price_buy"] for r in rig.book.apply([])) == [7, 50, 101]
    source = uex()
    source.rows["commodities"].append(commodity(3, "Zinc"))
    run(tmp_path, go, source=source)


def test_a_newer_sure_reading_takes_the_row_off_the_list(tmp_path):
    async def go(rig):
        await rig.shoot(row(sure=False))
        out = await rig.shoot(row(), name="b.jpg", at=NOW + 9)
        assert out["check"] == [] and out["last"]["used"] == 1
    run(tmp_path, go)


def test_rows_without_name_price_or_stock_are_not_read(tmp_path):
    async def go(rig):
        out = await rig.shoot(row(commodity_name=None), row(price=None), row(side=None), row(scu=None),
                              row(price=0), missed=2)
        assert (out["last"]["used"], out["last"]["missed"], out["check"]) == (0, 7, [])
    run(tmp_path, go)


@pytest.mark.parametrize("place, terminals, words", [
    (None, None, "not known"), ("Nowhere", None, "No commodity terminal"),
    ("Home", [terminal(1, "Home"), terminal(2, "Home")], "several commodity terminals")])
def test_without_one_terminal_the_rows_are_only_shown(tmp_path, place, terminals, words):
    async def go(rig):
        out = await rig.shoot(row(price=12))
        assert words in out["last"]["reason"] and out["last"]["unused"] == [{"name": "Tin", "price": 12}]
        assert (out["last"]["used"], out["check"]) == (0, []) and rig.book.apply([]) == []
    run(tmp_path, go, place=place, source=uex(terminals))


def test_uex_off_or_unreachable_says_so(tmp_path):
    async def go(rig):
        rig.uex.fail = RouteUnavailable(UEX_OFF)
        out = await rig.shoot(row(commodity_name=None))
        assert UEX_OFF in out["last"]["reason"] and out["last"]["unused"] == [{"name": "TIN", "price": 12}]

    async def commodities_fail(rig):
        async def table(*_a):
            raise RouteUnavailable(UEX_OFF)
        rig.uex.table = table
        out = await rig.shoot(row(commodity_name=None))
        assert UEX_OFF in out["last"]["reason"] and rig.read_of == [("a.jpg", [])]
    for name, scenario in (("terminals", go), ("commodities", commodities_fail)):
        (tmp_path / name).mkdir()
        run(tmp_path / name, scenario)


def test_not_installed_or_off_looks_at_nothing_and_changes_no_price(tmp_path):
    async def go(rig):
        rig.book.put(1, 1, "buy", 12, 3, NOW)
        rows = [buy(1, 1, 10)]
        rig.game.shoot()
        await rig.look()
        assert rig.read_of == [] and rig.reader.apply(rows) is rows and not rig.state["installed"]
    run(tmp_path, go, installed=False)


def test_off_is_saved_and_pictures_taken_while_off_stay_unread(tmp_path):
    async def go(rig):
        rig.book.put(1, 1, "buy", 12, 3, NOW)
        out = await rig.reader.op("enable", False)
        assert out["enabled"] is False and json.loads(rig.choice.read_text()) == {"enabled": False}
        rows = [buy(1, 1, 10)]
        assert rig.reader.apply(rows) is rows
        rig.game.shoot("off.jpg", NOW + 1)
        await rig.look()
        rig.now = NOW + 10
        await rig.reader.op("enable", True)
        await rig.look()
        assert rig.read_of == [] and rig.reader.apply(rows) != rows
        again = PriceReader(StatusHub(), rig.choice, rig.models, rig.book, rig.game, uex=rig.uex, files=FILES)
        await again.load()
        assert again.state["enabled"] is True
    run(tmp_path, go)


def test_a_download_also_activates(tmp_path):
    async def go(rig):
        await rig.reader.op("enable", False)
        assert (await rig.reader.op("download"))["enabled"] and json.loads(rig.choice.read_text()) == {"enabled": True}
        while rig.state["downloading"] is not None:
            await asyncio.sleep(.005)
        await rig.shoot(row(), at=rig.now + 5)
        assert rig.state["last"]["used"] == 1
    run(tmp_path, go, installed=False)


def test_download_then_remove(tmp_path):
    async def go(rig):
        out = await rig.reader.op("download")
        assert out["downloading"] == 0
        with pytest.raises(ValueError):
            await rig.reader.op("remove")
        await rig.reader.op("download")                 # a second press joins the first
        for _ in range(200):
            if rig.state["downloading"] is None:
                break
            await asyncio.sleep(.005)
        assert rig.state["installed"] and rig.fetched == [rig.models] and rig.state["message"] is None
        await rig.reader.op("download")
        assert len(rig.fetched) == 1                    # installed: nothing to fetch
        out = await rig.reader.op("remove")
        assert not out["installed"] and list(rig.models.iterdir()) == []
    run(tmp_path, go, installed=False)


def test_a_failed_download_says_why(tmp_path):
    async def go(rig):
        async def broken(*_a, **_k):
            raise models.DownloadFailed("The download stopped. Try again.")
        rig.reader._download = broken
        await rig.reader.op("download")
        for _ in range(200):
            if rig.state["downloading"] is None:
                break
            await asyncio.sleep(.005)
        assert not rig.state["installed"] and rig.state["message"] == "The download stopped. Try again."
    run(tmp_path, go, installed=False)


def test_a_damaged_file_is_deleted_before_first_use(tmp_path):
    async def go(rig):
        (rig.models / "rec.onnx").write_bytes(b"x" * 20)
        out = await rig.shoot(row())
        assert not out["installed"] and "damaged" in out["message"] and rig.child.started == 0
        assert not (rig.models / "rec.onnx").exists()
    run(tmp_path, go)


def test_one_reading_process_ended_after_two_quiet_minutes(tmp_path):
    async def go(rig):
        await rig.shoot(row())
        await rig.shoot(row(), name="b.jpg", at=NOW + 9)
        assert rig.child.started == 1 and rig.child.running
        rig.now = NOW + 121
        await rig.reader.tick()
        assert not rig.child.running
        await rig.shoot(row(), name="c.jpg", at=NOW + 122)
        assert rig.child.started == 2
    run(tmp_path, go)


@pytest.mark.parametrize("end", ["off", "remove", "close"])
def test_the_reading_process_ends_with_the_reader(tmp_path, end):
    async def go(rig):
        await rig.shoot(row())
        await {"off": lambda: rig.reader.op("enable", False), "remove": lambda: rig.reader.op("remove"),
               "close": rig.reader.close}[end]()
        assert not rig.child.running
        if end == "close":
            rig.game.shoot("b.jpg", NOW + 9)
            await rig.look()
            assert len(rig.read_of) == 1
    run(tmp_path, go)


def test_a_failure_is_said_and_nothing_of_the_picture_is_logged(tmp_path, caplog):
    async def go(rig):
        rig.readings.append(worker.ReadFailed("OSError"))
        rig.game.shoot()
        out = await rig.look()
        assert out["message"] == "A picture could not be read." and not out["busy"]
        rig.readings.append(RuntimeError("C:/Users/somebody/secret.jpg"))
        rig.game.shoot("d.jpg", NOW + 6)
        assert (await rig.look())["message"] == "A picture could not be read."
        rig.readings.append(worker.EngineFailed("ImportError"))
        rig.game.shoot("b.jpg", NOW + 9)
        assert (await rig.look())["message"] == CANNOT_START
        rig.readings.append(worker.Closed())
        rig.game.shoot("e.jpg", NOW + 10)
        assert (await rig.look())["message"] == CANNOT_START      # says nothing new
        await rig.shoot(row(), name="c.jpg", at=NOW + 11)
        assert rig.state["message"] is None
    with caplog.at_level(logging.DEBUG, logger="scfm"):
        run(tmp_path, go)
    assert not any(x in caplog.text for x in ("somebody", "Home", "Tin", "a.jpg"))


def test_no_game_and_no_folder_to_watch(tmp_path):
    async def go(rig):
        rig.game.missing = True
        await rig.look()
        rig.reader._watch = None                         # the mock: no real folder
        await rig.look()
        assert rig.read_of == []
    run(tmp_path, go)


def test_post_price_reader(tmp_path):
    async def go(rig):
        async with TestClient(TestServer(make_app(rig.hub, price_reader=rig.reader))) as c:
            r = await c.post("/api/price_reader", json={"op": "enable", "value": False})
            assert r.status == 200 and (await r.json())["enabled"] is False
            assert (await c.post("/api/price_reader", json={"op": "nope"})).status == 400
            r = await c.post("/api/price_reader", json={"op": "remove"}, headers={"Origin": "http://evil.example"})
            assert r.status == 403 and rig.state["installed"]
            assert (await c.post("/api/price_reader", data="op=remove")).status == 415
        async with TestClient(TestServer(make_app(StatusHub()))) as c:
            assert (await c.post("/api/price_reader", json={"op": "remove"})).status == 404
    run(tmp_path, go)


def test_prices_read_change_the_advice_and_the_loops(tmp_path):
    from scfm.trade.loop_service import AutoLoops
    from scfm.trade.service import AutoTrade
    from tests.test_trade_service import state

    async def go():
        hub = StatusHub()
        source = Uex([terminal(1, "Home"), terminal(3, "Near")], [buy(1, 1, 10), sell(1, 3, 15)],
                     [commodity(1, "Tin")], {(1, 3): 1, (3, 1): 1})
        book = PriceBook(None, clock=lambda: NOW)
        reader = PriceReader(hub, None, tmp_path, book, uex=source, clock=lambda: NOW, files=())
        source.read_prices = reader
        await reader.load()                             # no files to have: installed and on
        services = [AutoTrade(hub, source, None, debounce=0, clock=lambda: NOW),
                    AutoLoops(hub, source, None, debounce=0, clock=lambda: NOW)]
        tasks = [asyncio.create_task(s.run()) for s in services]
        try:
            hub.publish(**state())
            await asyncio.sleep(.1)
            assert hub.snapshot()["trade"]["buys"][0]["price_buy"] == 10
            sessions = source.sessions
            book.put(1, 1, "buy", 11, 500, NOW)
            reader._changed()
            await asyncio.sleep(.1)
            assert hub.snapshot()["trade"]["buys"][0]["price_buy"] == 11
            assert source.sessions >= sessions + 2      # the loops were searched again too
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(go())


def test_only_a_picture_read_in_full_is_put_away(tmp_path):
    async def go(rig):
        await rig.shoot(row(), row("Salt", 90), name="full.jpg")
        await rig.shoot(row(), missed=1, name="cut.jpg")
        await rig.shoot(row(), row("Salt", 90, sure=False), name="doubt.jpg")
        await rig.shoot(row(), row("Smudge", 5, commodity_name=None), name="unknown.jpg")
        await rig.shoot(side=None, name="landscape.jpg")
        rig.at("Nowhere")
        await rig.shoot(row(), name="nowhere.jpg")
        assert rig.gone == ["full.jpg"] and len(rig.read_of) == 6
        assert sorted(p.name for p in rig.game.folder.iterdir()) == [
            "cut.jpg", "doubt.jpg", "landscape.jpg", "nowhere.jpg", "unknown.jpg"]
    run(tmp_path, go)


def test_prices_not_saved_or_a_picture_replaced_meanwhile_stay(tmp_path, monkeypatch):
    async def go(rig):
        def full(text):
            raise OSError
        monkeypatch.setattr(rig.book, "write", full)
        await rig.shoot(row())
        monkeypatch.undo()
        path = rig.game.shoot("b.jpg")
        await rig.reader._put_away(path, NOW)
        assert rig.gone == []
    run(tmp_path, go)


def test_the_pictures_of_one_visit_are_counted_together(tmp_path):
    async def go(rig):
        await rig.shoot(row(), name="a.jpg")
        out = await rig.shoot(row(), row("Salt", 90, sure=False), name="b.jpg")
        assert [out["last"][k] for k in ("total", "doubtful", "series")] == [1, 1, 2]
        rig.now += 301
        out = await rig.shoot(row("Salt", 90), name="c.jpg", at=rig.now)
        assert [out["last"][k] for k in ("total", "doubtful", "series")] == [1, 0, 3]
    run(tmp_path, go)
