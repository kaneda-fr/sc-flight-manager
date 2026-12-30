"""Prices read from the terminal, laid over UEX's rows. Invented values."""
import copy

from scfm.trade import advice, loops
from scfm.trade.read_prices import PriceBook
from tests.trade_fixtures import DAY, NOW, buy, commodity, sell, terminal

BOTH = {"id_commodity": 1, "id_terminal": 1, "price_buy": 10, "price_sell": 20, "scu_buy": 100, "status_buy": 4,
        "scu_sell": 500, "scu_sell_stock": 100, "status_sell": 2, "date_modified": NOW - 5 * DAY,
        "container_sizes": "1,2,4"}


def book(path=None, now=NOW):
    return PriceBook(path, clock=lambda: now)


def side(rows, field, terminal_id=1, commodity_id=1):
    return [r for r in rows if r.get(field) and (r["id_terminal"], r["id_commodity"]) == (terminal_id, commodity_id)]


def test_a_read_buy_price_replaces_uex_and_keeps_the_other_sides_age():
    b = book()
    b.put(1, 1, "buy", 12, 300, NOW - 60)
    rows = [dict(BOTH), dict(BOTH, id_commodity=2)]
    before = copy.deepcopy(rows)
    out = b.apply(rows)
    assert rows == before                                   # the cache is never touched
    assert out[-1] is rows[1] or rows[1] in out
    (bought,), (sold,) = side(out, "price_buy"), side(out, "price_sell")
    assert (bought["price_buy"], bought["scu_buy"], bought["status_buy"], bought["date_modified"]) == (
        12, 300, None, NOW - 60)
    assert (sold["price_sell"], sold["date_modified"]) == (20, NOW - 5 * DAY)
    assert (sold["scu_sell"], sold["scu_sell_stock"], sold["status_sell"]) == (500, 100, 2)
    assert bought["scu_sell"] == 500 and bought["container_sizes"] == "1,2,4"


def test_a_read_sell_price_never_touches_the_room():
    b = book()
    b.put(1, 1, "sell", 25, 7, NOW)                          # the amount is not stored on this side
    out = b.apply([dict(BOTH)])
    (sold,), (bought,) = side(out, "price_sell"), side(out, "price_buy")
    assert (sold["price_sell"], sold["scu_sell"], sold["scu_sell_stock"], sold["status_sell"]) == (25, 500, 100, 2)
    assert sold["date_modified"] == NOW and bought["date_modified"] == NOW - 5 * DAY


def test_both_sides_read_and_uex_wins_when_newer():
    b = book()
    b.put(1, 1, "buy", 12, 300, NOW - 100)
    b.put(1, 1, "sell", 25, None, NOW - 50)
    out = b.apply([dict(BOTH)])
    assert [r["date_modified"] for r in side(out, "price_buy")] == [NOW - 100]
    assert [r["date_modified"] for r in side(out, "price_sell")] == [NOW - 50] and len(out) == 2
    newer = dict(BOTH, date_modified=NOW)
    assert b.apply([newer]) == [newer]


def test_what_uex_has_no_row_for_gets_one():
    b = book()
    b.put(1, 9, "buy", 40, 50, NOW)
    b.put(1, 8, "sell", 70, None, NOW)
    out = b.apply([dict(BOTH)])
    (new,) = side(out, "price_buy", commodity_id=9)
    assert (new["price_sell"], new["scu_buy"], new["date_modified"]) == (0, 50, NOW)
    (other,) = side(out, "price_sell", commodity_id=8)
    assert (other["price_buy"], other["scu_sell"]) == (0, 0)


def test_read_prices_are_used_by_the_advice_and_the_loops():
    terminals = [terminal(1, "Home"), terminal(3, "Near")]
    goods = [commodity(1, "Tin")]
    b = book()
    b.put(1, 1, "buy", 5, 40, NOW)
    b.put(3, 1, "sell", 50, None, NOW)
    rows = b.apply([buy(1, 1, 10, age=10), sell(1, 3, 15, age=10)])       # UEX's are too old to use
    offers = advice.buys_here(prices=rows, commodities=goods, terminals=terminals, here=[terminals[0]],
                              allowed=None, room_scu=100, budget=None, now=NOW)
    assert [(o.row["price_buy"], o.row["price_sell"], o.row["quantity_scu"], o.row["age_days"]) for o in offers] == [
        (5, 50, 40, 0)]
    market = loops.build_market(rows, goods, terminals, "Sys", NOW)
    assert sorted(q.price for side_ in (market.buys, market.sells) for place in side_ for q in place.values()) == [5, 50]


def test_kept_on_disk_for_seven_days(tmp_path):
    path = tmp_path / "prices_read.json"
    b = book(path)
    b.put(1, 1, "buy", 12, 300, NOW - 8 * DAY)
    b.put(1, 2, "sell", 25, None, NOW - DAY)
    b.save()
    again = book(path)
    again.load()
    assert [(r["id_commodity"], r["price_sell"]) for r in again.apply([])] == [(2, 25)]
    later = book(path, NOW + 7 * DAY)
    later.load()
    assert later.apply([]) == []


def test_an_older_picture_does_not_replace_a_newer_one():
    b = book()
    b.put(1, 1, "buy", 12, 300, NOW)
    b.put(1, 1, "buy", 9, 300, NOW - 60)
    assert b.apply([])[0]["price_buy"] == 12


def test_a_broken_or_odd_file_is_ignored(tmp_path):
    path = tmp_path / "prices_read.json"
    for text in ("not json", "{}", '[null, 1, {"terminal": 1}]',
                 '[{"terminal": 1, "commodity": 1, "side": "x", "price": 1, "at": 1800000000}]'):
        path.write_text(text)
        b = book(path)
        b.load()
        assert b.apply([]) == []


def test_the_shared_uex_client_hands_the_read_prices_to_its_sessions():
    """The real client: the services ask a session, the server gives the reader to the client."""
    import asyncio
    import time

    from scfm.haul_route import UexDistances
    from scfm.trade.prices import load_prices

    class Reader:
        def apply(self, rows):
            return [{**row, "price_buy": 7} for row in rows]

    async def body():
        uex = UexDistances()
        uex._tables["commodities_prices_all"] = (time.monotonic() + 60, [{"price_buy": 5}])      # cached: no network
        async with uex.session() as before:
            plain = await load_prices(before)
            uex.read_prices = Reader()
            return plain, await load_prices(before)
    assert asyncio.run(body()) == ([{"price_buy": 5}], [{"price_buy": 7}])
