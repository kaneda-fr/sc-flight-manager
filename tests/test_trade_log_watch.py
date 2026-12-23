"""TradeLog: live Game.log lines and the wallet -> trades for the trade service. Ids invented."""
import asyncio
import datetime as dt
import json
from types import SimpleNamespace

import pytest

from gamelog_fixtures import M1, accepted
from scfm.core import Core
from scfm.telemetry.redact import Redactor
from scfm.trade.log_watch import TradeLog
from scfm.ui.server import StatusHub
from test_trade_log_events import BUY, REFUSAL, SELL

GUID = "1a2b3c4d-0000-4000-8000-abcdefabcdef"
T0 = dt.datetime(2030, 1, 2, 3, 0, 0, tzinfo=dt.UTC)
IDS = "playerId[777000111] shopId[555666] shopName[SCShop_Invented] kioskId[888999]"


def stamp(seconds):
    return (T0 + dt.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def buy(seconds=10, price=1000):
    return (f"<{stamp(seconds)}> [Notice] <X::SendCommodityBuyRequest> Sending - {IDS} "
            f"price[{price}] resourceGUID[{GUID}] autoLoading[0] quantity[500 cSCU]")


def refused(seconds=10):
    return (f"<{stamp(seconds)}> [Error] <X::RmToken_CommodityTransactionResponse> Error - {IDS} "
            "result[TransactionCostMismatch] type[Buying]")


class Clock:
    seconds = 0.0

    def __call__(self):
        return T0 + dt.timedelta(seconds=self.seconds)


class Service:
    def __init__(self):
        self.trades = []

    def log_trade(self, request, amount_auec, wallet_confirmed):
        self.trades.append((request.kind, amount_auec, wallet_confirmed))


def wallet(value, link="live", status="live"):
    return {"link": link, "cockpit": {"status": status, "values": {"uec_balance": value}}}


def make(tmp_path):
    clock, service = Clock(), Service()
    log = TradeLog(tmp_path / "trade_guids.json", clock=clock)
    log.attach(service)
    return log, service, clock


def test_wallet_move_confirms_a_request(tmp_path):
    log, service, clock = make(tmp_path)
    log.observe(wallet(5000))
    clock.seconds = 10
    log.line(buy())
    assert service.trades == []
    clock.seconds = 12
    log.observe(wallet(4000))
    log.observe(wallet(4000))
    assert service.trades == [("buy", 1000.0, True)]


def test_line_read_after_the_wallet_moved(tmp_path):
    log, service, clock = make(tmp_path)
    log.observe(wallet(5000))
    clock.seconds = 11
    log.observe(wallet(4000))
    log.line(buy())
    assert service.trades == [("buy", 1000.0, True)]


@pytest.mark.parametrize("snapshot", [
    {}, wallet(None), wallet(5000, link="down"), wallet(5000, status="stale"),
    wallet(True), wallet(-1),
])
def test_unknown_wallet_confirms_on_tick_without_refusal(tmp_path, snapshot):
    log, service, clock = make(tmp_path)
    log.observe(snapshot)
    clock.seconds = 10
    log.line(buy())
    clock.seconds = 15
    log.tick()
    assert service.trades == []
    clock.seconds = 21
    log.tick()
    log.tick()
    assert service.trades == [("buy", 1000.0, False)]


def test_refused_trade_is_never_delivered(tmp_path):
    log, service, clock = make(tmp_path)
    clock.seconds = 10
    log.line(buy())
    log.line(refused())
    clock.seconds = 30
    log.tick()
    assert service.trades == []


def test_reset_drops_pending_and_keeps_the_wallet(tmp_path):
    log, service, clock = make(tmp_path)
    log.observe(wallet(5000))
    clock.seconds = 10
    log.line(buy())
    log.reset()
    clock.seconds = 12
    log.observe(wallet(4000))
    assert service.trades == []
    clock.seconds = 20
    log.line(buy(20))
    clock.seconds = 22
    log.observe(wallet(3000))
    assert service.trades == [("buy", 1000.0, True)]


def test_reset_delivers_what_was_already_done(tmp_path):
    log, service, clock = make(tmp_path)
    clock.seconds = 10
    log.line(buy())
    clock.seconds = 25
    log.reset()
    assert service.trades == [("buy", 1000.0, False)]


def test_nothing_raises_and_nothing_private_is_logged(tmp_path, caplog):
    log, service, clock = make(tmp_path)

    def fail(*_):
        raise RuntimeError("777000111")
    service.log_trade = fail
    clock.seconds = 10
    log.line(buy())
    clock.seconds = 25
    log.tick()
    log.observe({"link": "live", "cockpit": 3})
    log.line(None)
    assert "failed" in caplog.text
    for secret in ("777000111", "888999", "555666"):
        assert secret not in caplog.text


def test_async_log_trade_is_awaited(tmp_path):
    async def run():
        log, service, clock = make(tmp_path)
        got = []

        async def log_trade(*args):
            got.append(args)
        service.log_trade = log_trade
        clock.seconds = 10
        log.line(buy())
        clock.seconds = 25
        log.tick()
        await asyncio.sleep(0)
        assert len(got) == 1
    asyncio.run(run())


def test_run_follows_the_hub_and_ticks(tmp_path):
    async def run():
        log, service, clock = make(tmp_path)
        hub = StatusHub()
        hub.publish(**wallet(5000))
        task = asyncio.create_task(log.run(hub, tick=0.01))
        await asyncio.sleep(0.02)
        clock.seconds = 10
        log.line(buy())
        hub.publish(**wallet(4000))
        await asyncio.sleep(0.02)
        assert service.trades == [("buy", 1000.0, True)]
        hub.publish(**wallet(None))
        await asyncio.sleep(0.02)
        clock.seconds = 20
        log.line(buy(20))
        clock.seconds = 40
        await asyncio.sleep(0.05)
        assert service.trades[-1] == ("buy", 1000.0, False)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(run())


def test_guids_are_saved_and_replaced(tmp_path):
    async def run():
        log, service, _ = make(tmp_path)
        assert service.name_of(GUID) is None
        service.guid_learned(GUID.upper(), "Inventium")
        service.guid_learned(GUID, "Fabricite")
        assert service.name_of(GUID) == "Fabricite" == service.name_of(GUID.upper())
        await log.flush()
        assert json.loads((tmp_path / "trade_guids.json").read_text()) == {GUID: "Fabricite"}
        again = TradeLog(tmp_path / "trade_guids.json")
        await again.load()
        assert again.name_of(GUID) == "Fabricite"
    asyncio.run(run())


def test_learning_before_the_load_keeps_the_file(tmp_path):
    other = "9f9f9f9f-0000-4000-8000-000000000001"
    (tmp_path / "trade_guids.json").write_text(json.dumps({other: "Old", GUID: "Older"}))

    async def run():
        log, service, _ = make(tmp_path)
        service.guid_learned(GUID, "New")
        await log.flush()
        assert json.loads((tmp_path / "trade_guids.json").read_text()) == {other: "Old", GUID: "New"}
    asyncio.run(run())


@pytest.mark.parametrize("content", ["{not json", "[1]", '{"a": 3}', ""])
def test_damaged_file_is_empty(tmp_path, content):
    (tmp_path / "trade_guids.json").write_text(content)

    async def run():
        log = TradeLog(tmp_path / "trade_guids.json")
        await log.load()
        assert log.name_of("a") is None
    asyncio.run(run())


def test_bad_learning_is_ignored(tmp_path):
    log, service, _ = make(tmp_path)
    for guid, name in ((None, "x"), (GUID, None), (GUID, "  ")):
        service.guid_learned(guid, name)
    assert service.name_of(GUID) is None and service.name_of(None) is None


# ---- the hook in the core ----

class Listener:
    def __init__(self):
        self.lines, self.resets = [], 0

    def line(self, text):
        self.lines.append(text)

    def reset(self):
        self.resets += 1


class Recording:
    def __init__(self):
        self.lines = []

    def gamelog_batch(self, pairs):
        self.lines += pairs

    def gamelog_reset(self):
        pass

    def on_link(self, state):
        pass

    def status(self):
        return {"state": "off", "file": None, "bytes": None}


def started(tmp_path, listener, **kw):
    exe = tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"
    exe.parent.mkdir(parents=True)
    core = Core(StatusHub(), cargo_table={}, log_listener=listener, **kw)
    report = SimpleNamespace(exe=exe, unsupported=set(), telemetry_ok=False, fingerprint=None,
                             pool=None)
    asyncio.run(core.on_report(report))
    return core, tmp_path / "LIVE" / "Game.log"


def test_core_passes_only_live_lines_and_resets(tmp_path):
    listener, recording = Listener(), Recording()
    core, path = started(tmp_path, listener, recording=recording)
    path.write_text(buy(1) + "\n")
    asyncio.run(core.poll_missions())
    assert listener.lines == []                 # history
    seen = listener.resets
    with open(path, "a") as f:
        f.write("\n".join([buy(), accepted(2, M1, "Haul A"), refused()]) + "\n")
    asyncio.run(core.poll_missions())
    assert listener.lines == [buy(), accepted(2, M1, "Haul A"), refused()]
    # every line goes to the recording, which redacts it; True marks the mission lines
    assert recording.lines == [(buy(1), False), (buy(), False), (accepted(2, M1, "Haul A"), True),
                               (refused(), False)]
    path.write_text("x\n")                      # the game restarted
    asyncio.run(core.poll_missions())
    assert listener.resets == seen + 1 and len(listener.lines) == 3


@pytest.mark.parametrize("line", [BUY, SELL, REFUSAL])
def test_a_recorded_trade_line_has_no_player_id(line):
    text = Redactor().text(line)
    assert "777000111" not in text and "playerId[-]" in text
    assert "resourceGUID" not in line or GUID in text      # what the parser needs is kept


def test_a_failing_listener_does_not_disturb_the_core(tmp_path):
    class Broken:
        def line(self, text):
            raise RuntimeError

        def reset(self):
            raise RuntimeError

    core, path = started(tmp_path, Broken())
    path.write_text("x\n")
    asyncio.run(core.poll_missions())
    with open(path, "a") as f:
        f.write(accepted(2, M1, "Haul A") + "\n")
    asyncio.run(core.poll_missions())
    assert len(core.hub.snapshot()["missions"]["active"]) == 1
