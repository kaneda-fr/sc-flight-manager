"""The trading mock: a round trip between two stations, priced from UEX rows (invented here)."""
import asyncio
import datetime as dt
from dataclasses import replace
from pathlib import Path

import pytest
from trade_fixtures import NOW, Uex, buy, commodity, sell, terminal

from scfm.app import mock_kind
from scfm.core import Core
from scfm.haul_route import RouteUnavailable
from scfm.mock import scenario, trading
from scfm.telemetry.recording import replay_events
from scfm.telemetry.session import decode_schema, read_header
from scfm.trade.log_watch import TradeLog
from scfm.ui.server import StatusHub

STARTED = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.timezone.utc)
TERMINALS = [terminal(1, "Alpha", system="Stanton"), terminal(2, "Beta", system="Stanton"),
             terminal(3, "Gamma", system="Stanton"), terminal(4, "Far", system="Pyro")]
GOODS = [commodity(1, "Iron"), commodity(2, "Silk"), commodity(3, "Dust")]
PRICES = [buy(1, 1, 1_000), sell(1, 2, 1_500), buy(2, 2, 2_000), sell(2, 1, 2_600),
          buy(3, 1, 100), sell(3, 3, 101), sell(1, 4, 9_000)]


def find(prices=PRICES):
    uex = Uex(TERMINALS, prices, GOODS, {(1, 2): 30.0})
    return asyncio.run(trading.find_run(uex, now=NOW))


@pytest.fixture(scope="module")
def run():
    return find()


@pytest.fixture(scope="module")
def events(run, tmp_path_factory):
    path = trading.write(tmp_path_factory.mktemp("t") / "s.jsonl", run, started_at=STARTED)
    return list(replay_events(path, decode_schema(read_header(path)["schema"])))


def test_the_run_is_the_best_round_trip_of_the_real_prices(run):
    assert {leg.place for leg in run.legs} == {"Alpha", "Beta"}
    assert {leg.commodity for leg in run.legs} == {"Iron", "Silk"}
    for leg in run.legs:
        assert 0 < leg.scu <= trading.HOLD_SCU and leg.earned > leg.cost
    assert run.distance_m == 30e9


def test_no_round_trip_is_an_error_never_invented_prices():
    with pytest.raises(RouteUnavailable):
        find([buy(1, 1, 1_000), sell(1, 2, 1_500)])


def test_the_ship_goes_there_and_back_and_the_lap_closes(run, events):
    frames = [(t, p) for t, kind, p in events if kind == "frame"]
    places, wallets = [], []
    for _, p in frames:
        state = p.actor.state
        place = state.location.hierarchy[-1].display_name
        if not places or places[-1] != place:
            places.append(place)
        if not wallets or wallets[-1] != state.uec_balance:
            wallets.append(state.uec_balance)
    a, b = (leg.place for leg in run.legs)
    assert places == [a, "Stanton", b, "Stanton", a]
    out, back = run.legs
    assert wallets[0] == wallets[-1] == trading.WALLET
    assert wallets[1] == trading.WALLET - out.cost
    assert wallets[2] - wallets[1] == out.earned
    assert wallets[2] - wallets[3] == back.cost
    assert min(wallets) >= 0
    assert max(y - x for (x, _), (y, _) in zip(frames, frames[1:])) <= 0.25


def test_the_only_change_no_trade_explains_happens_in_flight(events):
    previous, moves = None, []
    for _, kind, p in events:
        if kind == "frame":
            wallet = p.actor.state.uec_balance
            if previous not in (None, wallet):
                moves.append(p.vehicle.state.flight.state.is_landed)
            previous = wallet
    assert moves == [True, True, True, False, True]


def test_log_lines_hold_no_player(events):
    lines = [p for _, kind, p in events if kind == "gamelog"]
    assert len(lines) == 4 and not any("layer" in line for line in lines)


class Cargo:
    def __init__(self):
        self.trades = []

    def log_trade(self, request, amount_auec, wallet_confirmed):
        self.trades.append((request.kind, request.quantity_scu, amount_auec, wallet_confirmed))


def test_every_trade_reaches_the_trade_log_on_each_lap(run, events):
    """The recording's stamps are old, above all from the second lap on."""
    now, hub, cargo = [0.0], StatusHub(), Cargo()
    clock = lambda: STARTED + dt.timedelta(days=3, seconds=now[0])  # noqa: E731
    log = TradeLog(None, clock=clock)
    log.attach(cargo)
    core = Core(hub, clock=lambda: now[0], wall_clock=clock, cargo_table={scenario.SHIP_CLASS: 696},
                replay_file=Path("s.jsonl"), mock=True, log_listener=log)
    core.on_link("live")
    out, back = run.legs
    lap = [("buy", out.scu, out.cost, True), ("sell", out.scu, out.earned, True),
           ("buy", back.scu, back.cost, True), ("sell", back.scu, back.earned, True)]
    for n in range(2):
        core.replay_loop()
        for t, kind, payload in events:
            now[0] = n * 1000 + t
            (core.on_frame if kind == "frame" else core.replay_gamelog)(payload)
            log.observe(hub.snapshot())
            log.tick()
    assert cargo.trades == lap * 2


@pytest.mark.parametrize("argument, expected", [(None, "haul"), ("haul", "haul"), ("trade", "trade")])
def test_mock_kind(argument, expected):
    assert mock_kind(argument) == expected


def test_a_station_is_reached_without_an_altitude_and_a_city_with_one(run, tmp_path):
    out, back = run.legs                                        # from the city to the station, and back
    mixed = replace(run, legs=(replace(out, in_space=False), replace(back, in_space=True)))
    path = trading.write(tmp_path / "s.jsonl", mixed, started_at=STARTED)
    hub, now = StatusHub(), [0.0]
    core = Core(hub, clock=lambda: now[0], cargo_table={}, replay_file=path, mock=True)
    core.on_link("live")
    seen = []
    for t, kind, payload in replay_events(path, decode_schema(read_header(path)["schema"])):
        now[0] = t
        if kind == "frame":
            core.on_frame(payload)
            if hub.snapshot()["landing"]:
                seen.append((t, hub.snapshot()["landing"]))
    first = [x for t, x in seen if t < trading.LEG_S]
    second = [x for t, x in seen if t >= trading.LEG_S]
    assert {x["mode"] for x in first} == {"station"} and {x["mode"] for x in second} == {"ground"}
    assert not any(x["pull_up"] for x in first) and any(x["pull_up"] for x in second)
    assert first[-1]["stop_m"] < 20 and "distance_m" not in first[0]          # never seen before
