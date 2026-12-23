"""Multi-stop loops: the market, the allocation invariants and the bounded search."""
import time

from hypothesis import given, settings
from hypothesis import strategies as st

from scfm.trade import loops
from tests.trade_fixtures import NOW, buy, commodity, sell, terminal

GOODS = [commodity(1, "Tin"), commodity(2, "Salt"), commodity(3, "Gas"), commodity(9, "Contraband", illegal=1)]
NAMES = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot"]
TERMINALS = [terminal(i + 1, name) for i, name in enumerate(NAMES)]


def market(prices, terminals=TERMINALS, system="Sys"):
    return loops.build_market(prices, GOODS, terminals, system, NOW)


def at(m, name):
    return next(i for i, p in enumerate(m.places) if p.name == name)


def path(m, *names):
    return tuple(at(m, n) for n in names)


def test_the_market_applies_the_buy_here_exclusions():
    terminals = [*TERMINALS, terminal(7, "Away", system="Other")]
    m = market([buy(1, 1, 10), buy(9, 1, 10), buy(2, 1, 10, status=1), buy(3, 1, 10, age=8),
                sell(1, 2, 15), sell(2, 2, 15, status=7), sell(3, 2, 15, 30, 30), sell(1, 7, 99)], terminals)
    assert [p.name for p in m.places] == ["Alpha", "Bravo"]
    assert list(m.buys[0]) == ["Tin"] and list(m.sells[1]) == ["Tin"]


def test_cargo_may_be_sold_at_any_later_stop_and_shares_the_hold():
    m = market([buy(1, 1, 1000, 60), buy(2, 2, 1000, 100), sell(1, 3, 3000), sell(2, 3, 1500)])
    trades = loops.allocate(m, path(m, "Alpha", "Bravo", "Charlie"), 100, None)
    assert [(t.commodity, t.buy, t.sell, t.quantity) for t in trades] == [
        ("Tin", 0, 2, 60), ("Salt", 1, 2, 40)]


def test_purchases_may_use_what_the_lap_has_earned():
    m = market([buy(1, 1, 1000), sell(1, 2, 2000), buy(2, 2, 4000), sell(2, 1, 5000)])
    first, second = loops.allocate(m, path(m, "Alpha", "Bravo"), 100, 10_000)
    assert (first.quantity, second.quantity, second.sell) == (10, 5, 2)      # 100 -> 200 -> 5 x 40


def test_stock_and_sale_room_are_shared():
    m = market([buy(1, 1, 1000, 50), sell(1, 2, 3000, 30), sell(1, 3, 2500)])
    trades = loops.allocate(m, path(m, "Alpha", "Bravo", "Charlie"), 100, None)
    assert [(t.sell, t.quantity) for t in trades] == [(1, 30), (2, 20)]


def lines(trades):
    return sorted((t.commodity, t.quantity) for t in trades)


def many(*offers):
    """Alpha sells each (price, sale price, stock) to Bravo."""
    goods = [commodity(i, f"G{i}") for i in range(1, len(offers) + 1)]
    prices = [row for i, (cost, price, stock) in enumerate(offers, 1)
              for row in (buy(i, 1, cost, stock), sell(i, 2, price))]
    return loops.build_market(prices, goods, TERMINALS, "Sys", NOW)


def test_at_most_three_buy_lines_a_stop():
    m = many(*[(1000, 2000, 100)] * 5)
    assert len(loops.allocate(m, path(m, "Alpha", "Bravo"), 600, None)) == loops.MAX_BUYS_PER_STOP == 3


def test_scarce_goods_do_not_take_every_line_from_a_bulk_one():
    m = many((1000, 9000, 2), (1000, 8000, 2), (1000, 7000, 2), (1000, 3000, 900))
    trades = loops.allocate(m, path(m, "Alpha", "Bravo"), 600, None)
    assert dict(lines(trades))["G4"] >= 594 and len(trades) <= 3           # not 6 units and an empty hold


def test_a_trivial_line_is_dropped_and_its_room_and_cash_are_used():
    m = many((1000, 3000, 500), (100, 600, 1))              # 1 unit earning 500
    assert lines(loops.allocate(m, path(m, "Alpha", "Bravo"), 100, None)) == [("G1", 100)]
    assert lines(loops.allocate(m, path(m, "Alpha", "Bravo"), 600, 100_000)) == [("G1", 100)]


def test_a_line_under_one_percent_of_the_lap_is_dropped():
    m = many((1000, 9000, 500), (1000, 21_000, 0.5), (1000, 3000, 1))     # 2000 of 4 000 000
    assert lines(loops.allocate(m, path(m, "Alpha", "Bravo"), 600, None)) == [("G1", 500)]


def check(m, stops, trades, capacity, budget, held=(), used=None, start=0):
    """Flies the lap: sell then buy at each stop."""
    n = len(stops)
    everything = [*held, *trades]
    assert len({(t.commodity, t.buy, t.sell) for t in trades}) == len(trades)     # one line each
    need = max(loops.MIN_LINE_AUEC, loops.MIN_LINE_SHARE * loops.profit_of(everything, n))
    for t in trades:
        assert start <= t.buy < t.sell <= n and t.quantity > 0 and t.quantity == int(t.quantity)
        assert t.quantity * (t.price_sell - t.price_buy) >= need                 # no trivial line
    for k in range(n):
        assert sum(t.buy == k for t in trades) <= loops.MAX_BUYS_PER_STOP
    cash, load = budget, sum(t.quantity for t in held if t.buy < start)
    for k in range(start, n + 1):
        for t in everything:
            if t.sell == k:
                load -= t.quantity
                cash = None if cash is None else cash + t.quantity * t.price_sell
        for t in trades:
            if t.buy == k:
                load += t.quantity
                cash = None if cash is None else cash - t.quantity * t.price_buy
        assert load >= 0 and (load <= capacity or all(t.buy != k for t in trades))
        assert cash is None or cash >= 0
    assert load == sum(t.quantity for t in held if t.sell > n)     # all else sold within the lap
    bought, sold = {}, dict(used or {})
    for t in trades:
        a, b = stops[t.buy], stops[t.sell % n]
        bought[a, t.commodity] = bought.get((a, t.commodity), 0) + t.quantity
        sold[b, t.commodity] = sold.get((b, t.commodity), 0) + t.quantity
        assert t.price_buy == m.buys[a][t.commodity].price and t.price_sell == m.sells[b][t.commodity].price
        assert t.price_sell > t.price_buy
    for (place, goods), quantity in bought.items():
        assert quantity <= m.buys[place][goods].limit
    for (place, goods), quantity in sold.items():
        if (place, goods) in bought or any(stops[t.sell % n] == place and t.commodity == goods for t in trades):
            assert quantity <= max(m.sells[place][goods].limit, (used or {}).get((place, goods), 0))


quote = st.tuples(st.integers(1, 40), st.integers(1, 120))
price_rows = st.lists(st.tuples(st.integers(1, 5), st.integers(1, 3), st.booleans(), quote),
                      min_size=4, max_size=40, unique_by=lambda r: r[:3])


def rows_of(data):
    return [buy(c, t, price * 100, amount) if is_buy else sell(c, t, (price + 15) * 100, amount)
            for t, c, is_buy, (price, amount) in data]


@settings(max_examples=300, deadline=None)
@given(price_rows, st.integers(0, 200), st.one_of(st.none(), st.integers(0, 300_000)), st.integers(2, 5),
       st.randoms())
def test_allocation_invariants(data, capacity, budget, size, random):
    m = market(rows_of(data))
    if len(m.places) < size:
        return
    stops = tuple(random.sample(range(len(m.places)), size))
    for by_roi in (False, True):
        check(m, stops, loops.allocate(m, stops, capacity, budget, by_roi=by_roi), capacity, budget)


@settings(max_examples=150, deadline=None)
@given(price_rows, st.integers(20, 200), st.one_of(st.none(), st.integers(0, 300_000)), st.integers(1, 4),
       st.randoms())
def test_allocation_invariants_with_cargo_aboard(data, capacity, budget, start, random):
    m = market(rows_of(data))
    if len(m.places) < 5:
        return
    stops = tuple(random.sample(range(len(m.places)), 5))
    held = (loops.Trade("Tin", random.choice((-1, 0)), random.randint(start, 6), 15, 500, 2000, 0),)
    used = {(stops[0], "Salt"): 10}
    trades = loops.allocate(m, stops, capacity, budget, start=start, held=held, used_room=used)
    check(m, stops, trades, capacity, budget, held, used, start)


@settings(max_examples=60, deadline=None)
@given(price_rows, st.integers(1, 200), st.one_of(st.none(), st.integers(1000, 300_000)))
def test_search_returns_valid_loops_with_distinct_stations(data, capacity, budget):
    m = market(rows_of(data))
    if not m.places:
        return
    found = loops.search(m, 0, capacity, budget)
    assert len({frozenset(stops) for stops, _ in found}) == len(found)
    for stops, trades in found:
        assert stops[0] == 0 and 2 <= len(stops) <= 5 and len(set(stops)) == len(stops)
        assert loops.every_stop_used(len(stops), trades) and loops.profit_of(trades, len(stops)) > 0
        check(m, stops, trades, capacity, budget)


def test_search_finds_a_chain_of_three():
    m = market([buy(1, 1, 1000), sell(1, 2, 3000), buy(2, 2, 1000), sell(2, 3, 3000),
                buy(3, 3, 1000), sell(3, 1, 3000)])
    found = loops.search(m, at(m, "Alpha"), 100, None)
    assert any([m.places[i].name for i in stops] == ["Alpha", "Bravo", "Charlie"]
               and loops.profit_of(trades, 3) == 600_000 for stops, trades in found)


def test_search_stays_fast_on_a_large_market():
    terminals = [terminal(i, f"P{i}") for i in range(1, 121)]
    goods = [commodity(i, f"G{i}") for i in range(1, 61)]
    prices = [buy(c, t, 1000 + 100 * ((c * t) % 7), 500) if (c + t) % 3 == 0
              else sell(c, t, 1400 + 100 * ((c * t) % 11), 900)
              for t in range(1, 121) for c in range(1, 61) if (c * 7 + t) % 3 == 0 or (c + t) % 5 == 0]
    m = loops.build_market(prices, goods, terminals, "Sys", NOW)
    started = time.perf_counter()
    assert loops.search(m, 0, 696, 91_200)
    assert time.perf_counter() - started < 1.5


def test_render_follows_the_published_format():
    trades = (loops.Trade("Tin", 0, 1, 10, 10, 20, 4.0), loops.Trade("Salt", 1, 2, 5, 8, 10, 1.0))
    legs = [{"distance": 2, "seconds": 100, "source": "reference"}] * 2
    out = loops.render("x", ["Alpha", "Bravo"], trades, legs, [None, None], 50)
    assert (out["profit_auec"], out["invest_auec"], out["peak_scu"], out["capacity_scu"]) == (110, 100, 10, 50)
    assert out["time_seconds"] == 200 + 2 * loops.HANDLING_SECONDS
    assert out["profit_per_hour"] == round(110 * 3600 / out["time_seconds"])
    assert (out["distance_gm"], out["stale"], out["losing"], out["unsold"]) == (4, True, False, [])
    first, second = out["stops"]
    assert first["buys"] == [{"commodity": "Tin", "quantity_scu": 10, "price": 10, "cost_auec": 100,
                              "sell_at": 1, "age_days": 4.0, "boxes": [], "max_box": None}]
    assert first["sells"] == [{"commodity": "Salt", "quantity_scu": 5, "price": 10, "amount_auec": 50,
                               "bought_at": 1}]
    assert second["buys"][0]["sell_at"] == 0
    assert (second["load_after_scu"], second["load_by_commodity"]) == (5, [{"commodity": "Salt", "scu": 5}])
    assert first["flight_time_source"] == "reference" and first["leg_distance_gm"] == 2
    unknown = loops.render("x", ["Alpha", "Bravo"], trades,
                           [legs[0], {"distance": None, "seconds": None, "source": "unavailable"}],
                           [None, None], 50)
    assert (unknown["profit_per_hour"], unknown["time_seconds"], unknown["distance_gm"]) == (None,) * 3
