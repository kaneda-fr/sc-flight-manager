"""Box sizes: what can be bought, and in which boxes."""
import asyncio
import json
import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from scfm.trade import advice, boxes, loops
from tests.test_trade_advice import TERMINALS, offers, rows
from tests.test_trade_cargo import run
from tests.test_trade_loop_service import uex
from tests.test_trade_loops import NAMES, check, market, path, price_rows, rows_of
from tests.trade_fixtures import buy, sell


def sized(row, sizes):
    return {**row, "container_sizes": sizes}


@pytest.mark.parametrize(("text", "sizes"), [
    ("1,2,4,8,16,24,32", (1, 2, 4, 8, 16, 24, 32)), ("32, 24,24", (24, 32)), ("8", (8,)),
    ("0,-4,x,8,2.5,1e3,,16", (8, 16)), ("100000,4", (4,)), ("", None), ("0", None), (None, None), (8, None),
])
def test_parse_ignores_what_is_not_a_size(text, sizes):
    assert boxes.parse(text) == sizes


@pytest.mark.parametrize(("bought", "sold", "usable", "max_box"), [
    ("1,8,16,32", "1,8,16", (1, 8, 16), 16),
    ("8,16", "1,8,16,32", (8, 16), None),
    ("1,8,16,24", "1,8,24", (1, 8, 24), None),      # the refused 16 is not a larger box
    ("8,16", "", (8, 16), None),
    ("", "8,16", (8, 16), None),
    ("", "", None, None),
    ("24,32", "1,2,4", (), None),                   # no common size
])
def test_usable_sizes(bought, sold, usable, max_box):
    found = boxes.usable(boxes.parse(bought), boxes.parse(sold))
    assert found == usable and boxes.max_box(boxes.parse(bought), found) == max_box


@pytest.mark.parametrize(("sizes", "limit", "quantity"), [
    ((8, 16, 24, 32), 75, 72), ((24, 32), 75, 72), ((24, 32), 63, 56), ((16, 24, 32), 47, 40),
    ((24, 32), 23.9, 0), (None, 75.9, 75), ((32,), 1_000_000, 1_000_000), ((24, 32), 100_001, 100_000),
])
def test_largest_quantity_never_rounded_up(sizes, limit, quantity):
    assert boxes.fit(sizes, limit) == quantity


@pytest.mark.parametrize(("sizes", "quantity", "expected"), [
    ((1, 8, 32), 73, [(32, 2), (8, 1), (1, 1)]),
    ((16, 24, 32), 48, [(32, 1), (16, 1)]),         # two ways in two boxes: the larger one first
    ((1, 3, 4), 6, [(3, 2)]),                       # greedy would take three boxes
    ((24, 32), 80, [(32, 1), (24, 2)]),
    ((24, 32), 25, []), (None, 10, []), ((8,), 0, []), ((1, 2), 2.5, []),
])
def test_fewest_boxes(sizes, quantity, expected):
    assert [(b["size"], b["count"]) for b in boxes.boxes(sizes, quantity)] == expected


def reachable(sizes, top):
    """Brute force: the fewest boxes making each amount up to `top`."""
    best = {0: 0}
    for amount in range(1, top + 1):
        found = [best[amount - s] for s in sizes if amount - s in best]
        if found:
            best[amount] = min(found) + 1
    return best


@settings(max_examples=300, deadline=None)
@given(st.sets(st.integers(1, 40), min_size=1, max_size=6), st.integers(0, 2500))
def test_fit_and_boxes_match_brute_force(sizes, limit):
    sizes = tuple(sorted(sizes))
    expected = reachable(sizes, limit)
    quantity = boxes.fit(sizes, limit)
    assert quantity == max(expected) and quantity <= limit
    taken = boxes.boxes(sizes, quantity)
    assert sum(b["size"] * b["count"] for b in taken) == quantity
    assert sum(b["count"] for b in taken) == expected[quantity]
    assert [b["size"] for b in taken] == sorted({b["size"] for b in taken} & set(sizes), reverse=True)


# ---- buys here ----

def test_buys_here_rounds_after_every_limit_and_keeps_its_name():
    [row] = rows([sized(buy(1, 1, 10), "8,16,24,32"), sized(sell(1, 3, 15), "1,8,16,24")], room=75)
    assert (row["quantity_scu"], row["limited_by"], row["cost_auec"], row["profit_auec"]) == (72, "room", 720, 360)
    assert row["boxes"] == [{"size": 24, "count": 3}] and row["max_box"] == 24


def test_buys_here_leaves_out_what_no_box_allows():
    assert rows([sized(buy(1, 1, 10), "24,32"), sized(sell(1, 3, 15), "1,2")]) == []
    assert rows([sized(buy(1, 1, 10, 20), "24,32"), sell(1, 3, 15)]) == []
    [row] = rows([buy(1, 1, 10), sell(1, 3, 15)], room=75)
    assert (row["quantity_scu"], row["boxes"], row["max_box"]) == (75, [], None)


def test_the_sizes_are_those_of_the_terminal_whose_price_is_used():
    [row] = rows([sized(buy(1, 1, 10), "32"), sized(buy(1, 2, 9), "8"), sell(1, 3, 15)], room=75)
    assert (row["price_buy"], row["quantity_scu"], row["boxes"]) == (9, 72, [{"size": 8, "count": 9}])


def test_each_other_sale_place_has_its_own_quantity():
    found = offers([sized(buy(1, 1, 10), "8,16,32"), sized(sell(1, 3, 20), "32"), sized(sell(1, 4, 19), "8")],
                   room=75)
    [row] = advice.finish(found, {}, TERMINALS, "run")
    assert (row["quantity_scu"], row["profit_auec"]) == (72, 648)           # 72 x 9 beats 64 x 10
    assert [(o["quantity_scu"], o["profit_auec"]) for o in row["others"]] == [(64, 640)]


# ---- loops ----

def test_freed_room_and_cash_go_to_other_lines():
    m = market([sized(buy(1, 1, 1000), "32"), sell(1, 2, 3000), buy(2, 1, 1000), sell(2, 2, 2000)])
    trades = loops.allocate(m, path(m, "Alpha", "Bravo"), 75, None)
    assert [(t.commodity, t.quantity, t.sizes) for t in trades] == [("Salt", 11, None), ("Tin", 64, (32,))]


def test_a_pair_with_no_common_size_is_not_traded():
    m = market([sized(buy(1, 1, 1000), "32"), sized(sell(1, 2, 3000), "1"), buy(2, 1, 1000), sell(2, 2, 2000)])
    assert [t.commodity for t in loops.allocate(m, path(m, "Alpha", "Bravo"), 75, None)] == ["Salt"]


def test_a_line_grows_by_what_makes_boxes_of_the_whole():
    # 24 first (cash), then the sale of the first leg pays for 8 more: 32 is one box, 8 alone is none
    m = market([sized(buy(1, 1, 100), "24,32"), sell(1, 3, 10_000), buy(2, 1, 100, 24), sell(2, 2, 10_000)])
    trades = loops.allocate(m, path(m, "Alpha", "Bravo", "Charlie"), 200, None)
    tin = next(t for t in trades if t.commodity == "Tin")
    assert tin.quantity % 8 == 0 and boxes.boxes(tin.sizes, tin.quantity)


SIZES = ["", "1,2,4,8", "8,16", "24,32", "16,24,32", "4", "1,32"]


@settings(max_examples=300, deadline=None)
@given(price_rows, st.lists(st.sampled_from(SIZES), min_size=1, max_size=8), st.integers(0, 200),
       st.one_of(st.none(), st.integers(0, 300_000)), st.integers(2, 5), st.randoms())
def test_allocation_keeps_every_rule_with_boxes(data, sizes, capacity, budget, size, random):
    m = market([sized(row, sizes[i % len(sizes)]) for i, row in enumerate(rows_of(data))])
    if len(m.places) < size:
        return
    stops = tuple(random.sample(range(len(m.places)), size))
    for by_roi in (False, True):
        trades = loops.allocate(m, stops, capacity, budget, by_roi=by_roi)
        check(m, stops, trades, capacity, budget)
        for t in trades:
            expected = boxes.usable(m.buys[stops[t.buy]][t.commodity].sizes,
                                    m.sells[stops[t.sell % size]][t.commodity].sizes)
            assert t.sizes == expected and boxes.fit(t.sizes, t.quantity) == t.quantity


def test_render_gives_the_boxes():
    trades = (loops.Trade("Tin", 0, 1, 72, 10, 20, 1.0, (8, 16, 24), 24), loops.Trade("Salt", 1, 2, 5, 8, 10, 1.0))
    legs = [{"distance": 2, "seconds": 100, "source": "reference"}] * 2
    out = loops.render("x", NAMES[:2], trades, legs, [None, None], 100)
    first, second = out["stops"][0]["buys"][0], out["stops"][1]["buys"][0]
    assert (first["boxes"], first["max_box"]) == ([{"size": 24, "count": 3}], 24)
    assert (second["boxes"], second["max_box"]) == ([], None)


# ---- the pinned loop ----

def boxed_uex(sizes="8,16,24,32"):
    source = uex()
    source.rows["commodities_prices_all"] = [sized(r, sizes) for r in source.rows["commodities_prices_all"]]
    return source


def test_a_pinned_loop_advises_whole_boxes_and_the_wallet_hint_matches():
    async def scenario(w):
        await w.pin()
        line = w.stop(0)["buys"][0]
        assert (line["quantity_scu"], line["boxes"]) == (96, [{"size": 32, "count": 3}])
        await w.at("Alpha", wallet=10_000_000 - 96_000)
        assert (w.block["hint"]["commodity"], w.block["hint"]["scu"]) == ("Tin", 96)
        await w.bought("Tin", 50)                               # the ledger takes what is said
        assert w.lines(0, "buys") == [("Tin", 50, True)] and "boxes" not in w.stop(0)["buys"][0]
    run(scenario, source=boxed_uex())


def test_a_smaller_hold_is_rounded_down_again():
    async def scenario(w):
        await w.pin()
        await w.bought("Salt", 30, 1)                           # sold further on: 70 left
        await w.at("Alpha")
        lines = [b for b in w.stop(0)["buys"] if not b["recorded"]]
        assert [(b["quantity_scu"], b["boxes"]) for b in lines] == [(64, [{"size": 32, "count": 2}])]
    run(scenario, source=boxed_uex())


def test_boxes_survive_a_restart_and_an_old_plan_still_loads(tmp_path):
    paths = {"path": tmp_path / "trade_cargo.json", "loop_path": tmp_path / "trade_loop.json"}

    async def first(w):
        await w.pin()

    async def second(w):
        await w.at("Alpha")
        assert w.stop(0)["buys"][0]["boxes"] == [{"size": 32, "count": 3}]

    run(first, source=boxed_uex(), **paths)
    run(second, source=boxed_uex(), **paths)
    saved = json.loads(paths["loop_path"].read_text())
    saved["plan"] = [row[:7] for row in saved["plan"]]          # as the committed version wrote it
    paths["loop_path"].write_text(json.dumps(saved))

    async def old(w):
        await w.at("Alpha")
        for _ in range(20):
            await w.pause()
        assert w.stop(0)["buys"][0]["quantity_scu"] == 96       # recalculated with the sizes

    run(old, source=boxed_uex(), **paths)
