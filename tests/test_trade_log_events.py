"""Every line here is invented: no real trade log of ours exists yet (see the trading plan)."""
import dataclasses

import pytest

from scfm.trade.log_events import (
    AMOUNT_TOLERANCE_AUEC,
    CONFIRM_WINDOW_SECONDS,
    EARLY_BALANCE_SECONDS,
    REFUSAL_WINDOW_SECONDS,
    ConfirmedTrade,
    TradeMatcher,
    TradeRefusal,
    TradeRequest,
    parse_trade_line,
    parse_trade_refusal,
)

GUID = "1a2b3c4d-0000-4000-8000-abcdefabcdef"
IDS = "playerId[777000111] shopId[555666] shopName[SCShop_Invented] kioskId[888999]"
PROVIDER = "CEntityComponentCommodityUIProvider::"
BUY = (f"<2030-01-02T03:04:05.678Z> [Notice] <{PROVIDER}SendCommodityBuyRequest> Sending "
       f"SShopCommodityBuyRequest - {IDS} price[86400.000000] shopPricePerCentiSCU[13.500000] "
       f"resourceGUID[{GUID}] autoLoading[0] quantity[6400.000000 cSCU] Cargo Box Data: "
       "boxSize[32.000000] | unitAmount[2] [Team_Invented]")
SELL = (f"<2030-01-02T03:04:05Z> [Notice] <{PROVIDER}SendCommoditySellRequest> Sending "
        f"SShopCommoditySellRequest - {IDS} amount[105600.000000] resourceGUID[{GUID}] "
        "autoLoading[0] quantity[64] transactionMode[Location] Cargo Box Data:  "
        "[boxSize[32] | unitAmount[2]] [Team_Invented]")
REFUSAL = (f"<2030-01-02T03:04:06Z> [Error] <{PROVIDER}RmToken_CommodityTransactionResponse> "
           "Commodity Transaction Response Error - playerId[777000111] shopId[555666] "
           "shopName[SCShop_Invented] kioskId[888999] result[TransactionCostMismatch] type[Selling]")


def at(seconds: float) -> str:
    return f"2030-01-02T03:{int(seconds // 60):02d}:{seconds % 60:06.3f}Z"


def req(kind="buy", when=10.0, amount=1000.0, unit_price=None, quantity=5.0, certain=True):
    return TradeRequest(kind, at(when), GUID, quantity, amount, unit_price, None, certain)


def refusal(kind="buy", when=10.5):
    return TradeRefusal(kind, at(when), "Invented")


def test_parse_buy():
    r = parse_trade_line(BUY)
    assert (r.kind, r.at, r.guid) == ("buy", "2030-01-02T03:04:05.678Z", GUID)
    assert r.quantity_scu == 64 and r.quantity_certain is True
    assert r.amount_auec == 86400 and r.unit_price == 1350      # per SCU
    assert r.auto_loading is False and r.shop_name == "SCShop_Invented"


def test_parse_sell_is_in_scu():
    r = parse_trade_line(SELL)
    assert (r.kind, r.quantity_scu, r.amount_auec) == ("sell", 64.0, 105600.0)
    assert r.quantity_certain is True and r.unit_price is None


@pytest.mark.parametrize("boxes", [
    "", "[]", "[boxSize[32] | unitAmount[3]]", "[boxSize[32] | unitAmount[x]]",
    "[boxSize[32] | unitAmount[2]] [boxSize[1] |",
])
def test_sell_quantity_is_a_ceiling_without_matching_boxes(boxes):
    r = parse_trade_line(SELL.replace("[boxSize[32] | unitAmount[2]]", boxes))
    assert r.quantity_scu == 64 and r.quantity_certain is False


def test_sell_boxes_are_summed():
    boxes = "[boxSize[16] | unitAmount[3]] [boxSize[8] | unitAmount[2]]"
    r = parse_trade_line(SELL.replace("[boxSize[32] | unitAmount[2]]", boxes))
    assert r.quantity_certain is True


def test_suffix_on_a_sell_divides():
    r = parse_trade_line(SELL.replace("quantity[64]", "quantity[6400 cSCU]"))
    assert r.quantity_scu == 64 and r.quantity_certain is True


@pytest.mark.parametrize("quantity", ["6400", "64"])
def test_buy_without_suffix_checked_against_the_total(quantity):
    r = parse_trade_line(BUY.replace("6400.000000 cSCU", quantity))
    assert r.quantity_scu == 64 and r.quantity_certain is True


@pytest.mark.parametrize("old,new", [
    ("6400.000000 cSCU", "500"),
    ("6400.000000 cSCU", "64 SCU"),
    ("6400.000000 cSCU", "6400 uSCU"),
    ("6400.000000 cSCU", "0 cSCU"),
    ("6400.000000 cSCU", "1,000 cSCU"),
    ("6400.000000 cSCU", ""),
    ("quantity[", "qty["),
])
def test_unusable_quantity_keeps_the_trade(old, new):
    r = parse_trade_line(BUY.replace(old, new))
    assert (r.quantity_scu, r.quantity_certain, r.amount_auec) == (None, False, 86400)


def test_buy_without_suffix_or_unit_price_has_no_quantity():
    line = BUY.replace(" cSCU", "").replace("shopPricePerCentiSCU[13.500000]", "")
    assert parse_trade_line(line).quantity_scu is None


@pytest.mark.parametrize("old,new", [
    (GUID, "not-a-guid"), ("resourceGUID[", "guid["),
    (GUID, "00000000-0000-0000-0000-000000000000"),
    ("<2030-01-02T03:04:05Z> ", ""), ("2030-01-02T03:04:05Z", "2030-99-99T03:04:05Z"),
    ("SendCommoditySellRequest>", "SendSomethingElse>"),
])
def test_rejected(old, new):
    assert old in SELL
    assert parse_trade_line(SELL.replace(old, new)) is None


def test_neither_quantity_nor_total_is_rejected():
    line = SELL.replace("quantity[64]", "").replace("amount[105600.000000]", "")
    assert parse_trade_line(line) is None


@pytest.mark.parametrize("value", ["", "abc", "nan", "inf", "-1", "0"])
def test_bad_optional_values_become_none(value):
    line = BUY.replace("price[86400.000000]", f"price[{value}]") \
        .replace("shopPricePerCentiSCU[13.500000]", f"shopPricePerCentiSCU[{value}]") \
        .replace("autoLoading[0]", "autoLoading[maybe]")
    r = parse_trade_line(line)
    assert (r.amount_auec, r.unit_price, r.auto_loading) == (None, None, None)


@pytest.mark.parametrize("line", ["", "noise", "<2030-01-02T03:04:05Z> <SendCommodityBuyRequest>",
                                  "<2030-01-02T03:04:05Z> <SendCommodityBuyRequest> quantity["])
def test_garbage(line):
    assert parse_trade_line(line) is None and parse_trade_refusal(line) is None


def test_parse_refusal():
    assert parse_trade_refusal(REFUSAL) == TradeRefusal(
        "sell", "2030-01-02T03:04:06Z", "TransactionCostMismatch")
    assert parse_trade_line(REFUSAL) is None
    assert parse_trade_refusal(SELL) is None


@pytest.mark.parametrize("word,kind", [("Buying", "buy"), ("Purchasing", "buy"),
                                       ("Other", None), ("", None)])
def test_refusal_direction(word, kind):
    assert parse_trade_refusal(REFUSAL.replace("Selling", word)).kind == kind


def test_refusal_without_result():
    assert parse_trade_refusal(REFUSAL.replace("result[", "why[")) is None


@pytest.mark.parametrize("line,parse", [(BUY, parse_trade_line), (SELL, parse_trade_line),
                                        (REFUSAL, parse_trade_refusal)])
def test_no_player_data_kept(line, parse):
    text = repr(parse(line + " Player[Zorblax_Test] PlayerId[424242424242]"))
    for secret in ("Zorblax", "424242424242", "777000111", "555666", "888999", "Team_"):
        assert secret not in text


def test_request_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        req().guid = "x"


def test_buy_confirmed_by_drop():
    m = TradeMatcher()
    m.balance(5000, at(0))
    assert m.request(req()) is None
    assert m.pending(at(11)) == [req()]
    done = m.balance(4000, at(12))
    assert done == ConfirmedTrade(req(), 1000.0, at(12))
    assert m.pending(at(13)) == [] and m.expired(at(99)) == []


def test_sell_needs_a_rise():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.request(req("sell"))
    assert m.balance(4000, at(11)) is None
    assert m.balance(5000, at(12)).request.kind == "sell"


def test_tolerance():
    for off, ok in ((AMOUNT_TOLERANCE_AUEC, True), (AMOUNT_TOLERANCE_AUEC + 0.5, False)):
        m = TradeMatcher()
        m.balance(5000, at(0))
        m.request(req())
        assert (m.balance(4000 - off, at(12)) is not None) is ok


def test_balance_slightly_before_request():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.balance(4000, at(10 - EARLY_BALANCE_SECONDS))
    assert m.request(req()) is not None


def test_balance_too_early_is_ignored():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.balance(4000, at(9 - EARLY_BALANCE_SECONDS))
    assert m.request(req()) is None


def test_request_line_read_late():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.balance(4000, at(12))
    m.balance(4000, at(20))
    assert m.request(req()) is not None


def test_several_pending_matched_by_amount():
    m = TradeMatcher()
    m.balance(5000, at(0))
    small, big = req(amount=100.0), req(when=11, amount=700.0)
    m.request(small)
    m.request(big)
    assert m.balance(4300, at(12)).request == big
    assert m.pending(at(13)) == [small]


def test_one_movement_confirms_only_one_of_two_equal_requests():
    m = TradeMatcher()
    m.balance(5000, at(0))
    first, second = req(when=10), req(when=11)
    m.request(first)
    m.request(second)
    assert m.balance(4000, at(12)).request == first
    assert m.balance(4000, at(13)) is None
    assert m.pending(at(14)) == [second]
    assert m.balance(3000, at(15)).request == second


def test_used_movement_is_not_reused_by_a_later_request():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.request(req(when=10))
    m.balance(4000, at(11))
    assert m.request(req(when=12)) is None


def test_unrelated_change():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.request(req())
    assert m.balance(4750, at(12)) is None
    assert m.pending(at(13)) == [req()]


def test_no_comparison_across_an_unknown_balance():
    m = TradeMatcher()
    m.request(req())
    assert m.balance(4000, at(11)) is None            # nothing to compare with
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.request(req())
    assert m.balance(None, at(11)) is None
    assert m.balance(4000, at(12)) is None
    assert m.pending(at(13)) == [req()]


def test_amount_derived_from_explicit_units():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.request(req(amount=None, unit_price=200.0, quantity=5.0))
    assert m.balance(4000, at(12)).amount_auec == 1000


@pytest.mark.parametrize("kw", [dict(unit_price=None),
                                dict(unit_price=200.0, certain=False),
                                dict(unit_price=200.0, quantity=None)])
def test_no_amount_never_confirms(kw):
    m = TradeMatcher()
    m.balance(5000, at(0))
    r = req(amount=None, **kw)
    m.request(r)
    assert m.balance(4000, at(12)) is None
    assert m.expired(at(10 + CONFIRM_WINDOW_SECONDS + 1)) == [r]


def test_expiry():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.request(req())
    assert m.pending(at(10 + CONFIRM_WINDOW_SECONDS)) == [req()]
    late = at(10 + CONFIRM_WINDOW_SECONDS + 1)
    assert m.balance(4000, late) is None
    assert m.pending(late) == [] and m.expired(late) == [req()]
    m.discard(req())
    assert m.expired(late) == []


def test_refused_request_is_dropped_and_takes_no_movement():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.request(req())
    assert m.refusal(refusal()) == req()
    assert m.balance(4000, at(12)) is None
    later = at(10 + CONFIRM_WINDOW_SECONDS + 1)
    assert m.pending(later) == [] and m.expired(later) == [] and m.tick(later) == []
    # the movement stays free for another request
    assert m.request(req(when=12)) is not None


def test_refusal_takes_the_oldest_of_its_direction_made_before_it():
    m = TradeMatcher()
    m.balance(5000, at(0))
    sell, first, second, after = req("sell", 8), req(when=9), req(when=10), req(when=11)
    for r in (sell, first, second, after):
        m.request(r)
    assert m.refusal(refusal()) == first
    assert m.pending(at(12)) == [sell, second, after]


def test_refusal_spares_requests_older_than_its_window():
    m = TradeMatcher()
    m.balance(5000, at(0))
    old, new = req(when=10), req(when=25)
    m.request(old)
    m.request(new)
    assert m.refusal(refusal(when=25.5)) == new


def test_unknown_direction_needs_a_single_pending_request():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.request(req(when=9))
    m.request(req("sell", 10))
    assert m.refusal(refusal(kind=None)) is None
    m.discard(req(when=9))
    assert m.refusal(refusal(kind=None)) == req("sell", 10)


@pytest.mark.parametrize("never_reported", [True, False])
def test_wallet_unknown_confirms_without_refusal(never_reported):
    m = TradeMatcher()
    if not never_reported:
        m.balance(5000, at(0))
        m.balance(None, at(1))
    assert m.request(req()) is None
    assert m.tick(at(10 + REFUSAL_WINDOW_SECONDS)) == []
    done = m.tick(at(10 + REFUSAL_WINDOW_SECONDS + 1))
    assert done == [ConfirmedTrade(req(), 1000.0, at(10), False)]
    assert m.tick(at(30)) == [] and m.pending(at(30)) == [] and m.expired(at(99)) == []


def test_wallet_unknown_and_refused():
    m = TradeMatcher()
    m.request(req())
    m.refusal(refusal())
    assert m.tick(at(25)) == []


def test_due_blind_trade_is_not_lost_when_another_call_advances_time():
    m = TradeMatcher()
    m.request(req())
    m.balance(4000, at(25))
    assert [t.request for t in m.tick(at(26))] == [req()]


@pytest.mark.parametrize("calls", [
    [(5000, 0), (None, 12)],          # known at the request, unknown mid-window
    [(5000, 13)],                     # unknown at the request, known mid-window
    [(5000, 13), (None, 15)],         # and unknown again
])
def test_wallet_seen_during_the_window_needs_a_movement(calls):
    m = TradeMatcher()
    early = [c for c in calls if c[1] < 10]
    for value, when in early:
        m.balance(value, at(when))
    m.request(req())
    for value, when in calls[len(early):]:
        m.balance(value, at(when))
    assert m.tick(at(25)) == []
    assert m.expired(at(10 + CONFIRM_WINDOW_SECONDS + 1)) == [req()]


def test_late_read_request_uses_the_wallet_state_of_its_own_time():
    m = TradeMatcher()
    m.balance(5000, at(0))
    m.balance(None, at(12))
    m.request(req(when=10))           # the wallet was known at 10
    assert m.tick(at(25)) == []
