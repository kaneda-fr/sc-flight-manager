"""Buys here: quantities, exclusions and ranking."""
import pytest

from scfm.haul_route import SAME_ORBIT_GM, SAME_ORBIT_SECONDS
from scfm.trade import advice
from tests.trade_fixtures import NOW, buy, commodity, sell, terminal

TERMINALS = [terminal(1, "Home"), terminal(2, "Home"), terminal(3, "Near"), terminal(4, "Far"),
             terminal(5, "Away", system="Other"), terminal(6, "Far")]
GOODS = [commodity(1, "Tin"), commodity(2, "Salt"), commodity(9, "Contraband", illegal=1)]


def offers(prices, *, room=100, budget=None, allowed=None, terminals=TERMINALS, place="Home"):
    return advice.buys_here(prices=prices, commodities=GOODS, terminals=terminals,
                            here=advice.terminals_at(terminals, place), allowed=allowed,
                            room_scu=room, budget=budget, now=NOW)


def rows(prices, **kw):
    return [o.row for o in offers(prices, **kw)]


def test_a_place_is_all_its_commodity_terminals():
    assert [t["id"] for t in advice.terminals_at(TERMINALS, "home")] == [1, 2]
    assert advice.terminals_at(TERMINALS, "Desk 3")[0]["id"] == 3
    assert advice.terminals_at(TERMINALS, "Nowhere") == []
    twins = [terminal(1, "Twin", orbit="A"), terminal(2, "Twin", orbit="B")]
    assert advice.terminals_at(twins, "Twin") == []          # ambiguous


@pytest.mark.parametrize(("kw", "quantity", "limit"), [
    (dict(room=50.9), 50, "room"),
    (dict(budget=305), 30, "budget"),
    (dict(stock=20.7), 20, "stock"),
    (dict(capacity=40, held=28), 12, "sell_room"),
])
def test_quantity_is_the_smallest_limit_in_whole_units(kw, quantity, limit):
    stock, capacity, held = kw.pop("stock", 1000), kw.pop("capacity", 0), kw.pop("held", 0)
    [row] = rows([buy(1, 1, 10, stock), sell(1, 3, 15, capacity, held)], **kw)
    assert (row["quantity_scu"], row["limited_by"]) == (quantity, limit)
    assert (row["cost_auec"], row["profit_auec"]) == (quantity * 10, quantity * 5)


def test_unknown_sale_room_is_none_and_no_limit():
    [row] = rows([buy(1, 1, 10), sell(1, 3, 15, 0, 500)])
    assert row["sell_room_scu"] is None and row["quantity_scu"] == 100


@pytest.mark.parametrize("prices", [
    [buy(9, 1, 10), sell(9, 3, 15)],                        # illegal
    [buy(7, 1, 10), sell(7, 3, 15)],                        # commodity unknown: legality unknown
    [buy(1, 1, 10), sell(1, 5, 15)],                        # other star system
    [buy(1, 1, 10, status=1), sell(1, 3, 15)],
    [buy(1, 1, 10, 0), sell(1, 3, 15)],
    [buy(1, 1, 10), sell(1, 3, 15, status=7)],
    [buy(1, 1, 10), sell(1, 3, 15, 30, 30)],                # no room left
    [buy(1, 1, 10, age=7.1), sell(1, 3, 15)],
    [buy(1, 1, 10), sell(1, 3, 15, age=7.1)],
    [buy(1, 1, 10), sell(1, 99, 15)],                       # terminal not in the live catalog
    [buy(1, 1, 10), sell(1, 2, 15)],                        # same place as here
    [buy(1, 1, 10), sell(1, 3, 10)],                        # no profit
    [buy(1, 3, 10), sell(1, 4, 15)],                        # not sold here
])
def test_exclusions(prices):
    assert rows(prices) == []


def test_nothing_affordable_or_no_room_gives_no_row():
    prices = [buy(1, 1, 10), sell(1, 3, 15)]
    assert rows(prices, budget=9) == []
    assert rows(prices, room=0.5) == []


def test_age_is_the_older_price_and_stale_over_three_days():
    [row] = rows([buy(1, 1, 10, age=1), sell(1, 3, 15, age=3.5)])
    assert (row["age_days"], row["stale"]) == (3.5, True)
    [row] = rows([buy(1, 1, 10, age=2.9), sell(1, 3, 15)])
    assert row["stale"] is False


def test_one_commodity_at_one_place_keeps_the_best_offer():
    [row] = rows([buy(1, 1, 10), buy(1, 2, 8), sell(1, 4, 15), sell(1, 6, 17)])
    assert (row["price_buy"], row["price_sell"], row["sell_place"], row["sell_system"]) == (8, 17, "Far", "Sys")


def test_allowed_sites_limit_the_sale_places():
    prices = [buy(1, 1, 10), sell(1, 3, 20), sell(1, 4, 15)]
    far = advice.site_key(TERMINALS[3])
    assert [r["sell_place"] for r in rows(prices, allowed={far})] == ["Far"]


def test_best_places_keeps_every_offer_to_the_most_profitable_places():
    found = offers([buy(1, 1, 10), buy(2, 1, 10), sell(1, 3, 30), sell(2, 4, 20), sell(1, 4, 12)])
    kept = advice.best_places(found, 1)
    assert {o.row["sell_place"] for o in kept} == {"Near"}
    assert len(advice.best_places(found, 2)) == 3


def finish(distances, rank="hour", terminals=TERMINALS, prices=None):
    found = offers(prices or [buy(1, 1, 10), sell(1, 3, 20), sell(1, 4, 30)], terminals=terminals)
    return advice.finish(found, distances, terminals, rank)


def places(row):
    """The row and its alternatives, best first."""
    return [row, *row["others"]]


def test_profit_per_hour_uses_the_flight_and_two_handlings():
    [near] = finish({(1, 3): 1, (1, 4): 1000}, rank="hour")
    seconds = near["flight_time_seconds"]
    assert near["flight_time_source"] == "reference" and near["distance_gm"] == 1
    assert near["profit_per_hour"] == round(1000 * 3600 / (seconds + 2 * advice.HANDLING_SECONDS))
    assert [r["sell_place"] for r in places(near)] == ["Near", "Far"]
    [by_run] = finish({(1, 3): 1, (1, 4): 1000}, rank="run")
    assert [r["sell_place"] for r in places(by_run)] == ["Far", "Near"]


def test_without_a_distance_the_row_ranks_last_by_hour():
    [near] = finish({(1, 3): 50, (1, 4): None})
    assert near["sell_place"] == "Near"
    [far] = near["others"]
    assert (far["sell_place"], far["distance_gm"], far["profit_per_hour"]) == ("Far", None, None)
    [alone] = finish({(1, 4): None}, prices=[buy(1, 1, 10), sell(1, 4, 30)])
    assert (alone["flight_time_seconds"], alone["flight_time_source"]) == (None, "unavailable")


@pytest.mark.parametrize(("orbit", "value"), [("Orbit Home", None), ("Orbit Home", 0), ("Elsewhere", 0)])
def test_same_orbit_or_zero_distance_is_estimated(orbit, value):
    terminals = [terminal(1, "Home"), terminal(3, "Near", orbit=orbit)]
    [row] = finish({(1, 3): value}, terminals=terminals, prices=[buy(1, 1, 10), sell(1, 3, 20)])
    assert (row["distance_gm"], row["flight_time_seconds"], row["flight_time_source"]) == (
        SAME_ORBIT_GM, SAME_ORBIT_SECONDS, "estimate")


def test_one_row_per_commodity_with_up_to_three_other_places():
    terminals = [terminal(1, "Home"), *(terminal(i, f"P{i}") for i in range(2, 7))]
    prices = [buy(1, 1, 10), *(sell(1, i, 20 + i) for i in range(2, 7))]
    [row] = advice.finish(offers(prices, terminals=terminals), {(1, 5): 1}, terminals, "run")
    assert row["sell_place"] == "P6"
    assert [r["sell_place"] for r in row["others"]] == ["P5", "P4", "P3"]
    assert row["others"][0] == {
        "sell_place": "P5", "price_sell": 25, "profit_auec": 1500, "distance_gm": 1,
        "profit_per_hour": row["others"][0]["profit_per_hour"], "quantity_scu": 100}
    assert row["others"][0]["profit_per_hour"] > 0


def test_at_most_ten_commodities_best_first():
    goods = [commodity(i, f"Good {i}") for i in range(1, 13)]
    prices = [row for i in range(1, 13) for row in (buy(i, 1, 10), sell(i, 3, 10 + i), sell(i, 4, 11))]
    found = advice.buys_here(prices=prices, commodities=goods, terminals=TERMINALS,
                             here=advice.terminals_at(TERMINALS, "Home"), allowed=None,
                             room_scu=100, budget=None, now=NOW)
    rows_ = advice.finish(found, {}, TERMINALS, "run")
    assert [r["commodity"] for r in rows_] == [f"Good {i}" for i in range(12, 2, -1)]
    assert len(rows_) == advice.MAX_BUYS == 10
