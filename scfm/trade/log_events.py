"""Game.log trade lines -> TradeRequest / TradeRefusal, and requests -> confirmed trades. Pure.

UNVERIFIED on 5.0: no real log of ours has been seen. The shapes were measured by others up to
4.10 (see docs/plans/2026-12-23-commodity-trading-plan.md). A trade line is only a request: it
counts once the wallet moves by its amount or, wallet unknown, when no refusal follows. Success
logs nothing.

Privacy: the lines hold player, shop and kiosk ids. Only the fields named in the block below are
read, and nothing else is kept, logged or put in an exception.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

# --- UNVERIFIED log format: adjust here once there is a real Game.log --------------------
# Any class prefix ("<CEntityComponentCommodityUIProvider::...>") is accepted, or none.
TAGS = {"buy": "SendCommodityBuyRequest", "sell": "SendCommoditySellRequest"}
REFUSAL_TAG = "RmToken_CommodityTransactionResponse"    # assumed to be logged on failure only
FIELD_GUID = "resourceGUID"
FIELD_QUANTITY = "quantity"
FIELD_AMOUNT = {"buy": "price", "sell": "amount"}       # total aUEC of the trade
FIELD_UNIT_PRICE = "shopPricePerCentiSCU"               # aUEC per centi-SCU
FIELD_AUTO_LOADING = "autoLoading"
FIELD_SHOP = "shopName"
FIELD_BOX_SIZE = "boxSize"                              # SCU
FIELD_BOX_COUNT = "unitAmount"
FIELD_RESULT = "result"
FIELD_DIRECTION = "type"
# "Selling" was seen. The two buy words are ASSUMED.
DIRECTIONS = {"Selling": "sell", "Buying": "buy", "Purchasing": "buy"}
# Units: "cSCU" is centi-SCU. No suffix on a sell is SCU. No suffix on a buy is unknown and is
# only used when it agrees with total / unit price. Any other unit is unusable.
QUANTITY_SUFFIX = "cSCU"
CSCU_PER_SCU = 100
# -----------------------------------------------------------------------------------------

CONFIRM_WINDOW_SECONDS = 30.0   # placeholder: request -> wallet movement
REFUSAL_WINDOW_SECONDS = 10.0   # request -> refusal line (seen under 1 s)
EARLY_BALANCE_SECONDS = 5.0     # placeholder: wallet update seen before the log line's time
AMOUNT_TOLERANCE_AUEC = 1.0     # rounding between the line's amount and the wallet
_QUANTITY_TOLERANCE = 0.001     # relative, buy quantity against total / unit price
_KEPT_EXPIRED = 20


def _tag(name: str) -> re.Pattern:
    return re.compile(rf"<(?:\w+::)*{name}>")


_TIME = re.compile(r"^<(\d{4}-\d\d-\d\dT[\d:.]+Z?)>")   # as in scfm/gamelog/events.py
_TAG = {kind: _tag(name) for kind, name in TAGS.items()}
_REFUSAL = _tag(REFUSAL_TAG)
_FIELD = re.compile(r"(\w+)\[([^\[\]]*)\]")             # innermost brackets only
_BOXES = re.compile(rf"{FIELD_BOX_SIZE}\[([^\[\]]*)\]\s*\|\s*{FIELD_BOX_COUNT}\[([^\[\]]*)\]")
_GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_QUANTITY = re.compile(rf"(\d+(?:\.\d+)?)(\s*{QUANTITY_SUFFIX})?")
_WORD = re.compile(r"\w+")
_BOOL = {"1": True, "true": True, "0": False, "false": False}


@dataclass(frozen=True)
class TradeRequest:
    kind: Literal["buy", "sell"]
    at: str                             # log timestamp, ISO 8601 UTC
    guid: str                           # commodity
    quantity_scu: float | None
    amount_auec: float | None           # total
    unit_price: float | None            # aUEC per SCU
    auto_loading: bool | None
    quantity_certain: bool = False      # False: a ceiling (sell) or unknown
    shop_name: str | None = None


@dataclass(frozen=True)
class TradeRefusal:
    kind: Literal["buy", "sell"] | None
    at: str
    result: str


@dataclass(frozen=True)
class ConfirmedTrade:
    request: TradeRequest
    amount_auec: float | None           # wallet movement, else the request's total
    at: str                             # when the wallet moved, else the request's time
    wallet_confirmed: bool = True       # False: taken as done because no refusal came


@dataclass
class _Pending:
    request: TradeRequest
    blind: bool                         # the wallet has been unknown since the request


def _seconds(at: str) -> float:
    when = datetime.fromisoformat(at)
    return (when if when.tzinfo else when.replace(tzinfo=UTC)).timestamp()


def _positive(text: str | None) -> float | None:
    if text is None or not _NUMBER.fullmatch(text.strip()):
        return None
    value = float(text)
    return value if 0 < value < math.inf else None


def _read(line: str, tag: re.Pattern) -> tuple[str, dict[str, str]] | None:
    """(time, fields) of a line carrying `tag` and a valid timestamp."""
    time = _TIME.match(line)
    if time is None or not tag.search(line):
        return None
    try:
        _seconds(time.group(1))
    except ValueError:
        return None
    fields: dict[str, str] = {}
    for name, value in _FIELD.findall(line):
        fields.setdefault(name, value.strip())
    return time.group(1), fields


def _quantity(kind: str, text: str, total: float | None, per_centi: float | None) -> float | None:
    """SCU, or None when the value or its unit cannot be told."""
    m = _QUANTITY.fullmatch(text)
    number = _positive(m.group(1)) if m else None
    if number is None:
        return None
    if m.group(2):
        return number / CSCU_PER_SCU
    if kind == "sell":
        return number
    if total is None or per_centi is None:
        return None
    centi = total / per_centi
    for reading in (number, number * CSCU_PER_SCU):     # as cSCU, as SCU
        if math.isclose(reading, centi, rel_tol=_QUANTITY_TOLERANCE):
            return reading / CSCU_PER_SCU
    return None


def _boxes_add_up(line: str, quantity: float) -> bool:
    pairs = [(_positive(size), _positive(count)) for size, count in _BOXES.findall(line)]
    if not pairs or len(pairs) != line.count(f"{FIELD_BOX_SIZE}["):
        return False
    if any(size is None or count is None for size, count in pairs):
        return False
    return math.isclose(sum(size * count for size, count in pairs), quantity)


def parse_trade_line(line: str) -> TradeRequest | None:
    for kind, tag in _TAG.items():
        if read := _read(line, tag):
            break
    else:
        return None
    time, fields = read
    guid = fields.get(FIELD_GUID, "").lower()
    total = _positive(fields.get(FIELD_AMOUNT[kind]))
    per_centi = _positive(fields.get(FIELD_UNIT_PRICE))
    quantity = _quantity(kind, fields.get(FIELD_QUANTITY, ""), total, per_centi)
    if not _GUID.fullmatch(guid) or not guid.strip("0-") or (quantity is None and total is None):
        return None
    certain = quantity is not None and (kind == "buy" or _boxes_add_up(line, quantity))
    return TradeRequest(
        kind, time, guid, quantity, total,
        None if per_centi is None else per_centi * CSCU_PER_SCU,
        _BOOL.get(fields.get(FIELD_AUTO_LOADING, "").lower()),
        certain, fields.get(FIELD_SHOP) or None)


def parse_trade_refusal(line: str) -> TradeRefusal | None:
    read = _read(line, _REFUSAL)
    if read is None:
        return None
    time, fields = read
    result = fields.get(FIELD_RESULT, "")
    if not _WORD.fullmatch(result):
        return None
    return TradeRefusal(DIRECTIONS.get(fields.get(FIELD_DIRECTION, "")), time, result)


def _total(req: TradeRequest) -> float | None:
    """The line's total, else unit price x a certain quantity, else None."""
    if req.amount_auec is not None:
        return req.amount_auec
    if req.unit_price is None or req.quantity_scu is None or not req.quantity_certain:
        return None
    return req.unit_price * req.quantity_scu


def _expected_change(req: TradeRequest) -> float | None:
    """Signed wallet movement the request should cause, None when it cannot be told."""
    total = _total(req)
    if total is None:
        return None
    return -total if req.kind == "buy" else total


def _matches(req: TradeRequest, change: float, seconds: float) -> bool:
    expected = _expected_change(req)
    return (expected is not None
            and abs(change - expected) <= AMOUNT_TOLERANCE_AUEC
            and change * expected > 0
            and -EARLY_BALANCE_SECONDS <= seconds - _seconds(req.at) <= CONFIRM_WINDOW_SECONDS)


class TradeMatcher:
    """Pairs requests with wallet movements, one movement for one request, and drops refused
    requests. No I/O and no clock of its own: times come with the calls, in the same form as
    TradeRequest.at.

    A request is taken as done without the wallet only if the wallet was unknown when it was
    made AND stayed unknown for REFUSAL_WINDOW_SECONDS; `tick` hands those out. A wallet known
    at any moment of that window (it appears, or it disappears after the request) leaves the
    request needing a movement, else it expires into a prefill."""

    def __init__(self) -> None:
        self._balance: float | None = None
        self._unknown_since = -math.inf                 # meaningful while _balance is None
        self._pending: list[_Pending] = []
        self._expired: list[TradeRequest] = []
        self._assumed: list[ConfirmedTrade] = []        # waiting for tick()
        self._unused: list[tuple[str, float]] = []      # (at, change) no request has claimed

    def request(self, req: TradeRequest) -> ConfirmedTrade | None:
        for i, (at, change) in enumerate(self._unused):
            if _matches(req, change, _seconds(at)):
                del self._unused[i]
                return ConfirmedTrade(req, abs(change), at)
        blind = self._balance is None and self._unknown_since <= _seconds(req.at)
        self._pending.append(_Pending(req, blind))
        return None

    def refusal(self, refusal: TradeRefusal) -> TradeRequest | None:
        """Drop the request the refusal answers and return it."""
        now = _seconds(refusal.at)
        if refusal.kind is None and len(self._pending) != 1:
            return None
        for i, entry in enumerate(self._pending):        # oldest first
            req = entry.request
            if (refusal.kind in (None, req.kind)
                    and 0 <= now - _seconds(req.at) <= REFUSAL_WINDOW_SECONDS):
                del self._pending[i]
                return req
        return None

    def balance(self, value: float | None, at: str) -> ConfirmedTrade | None:
        now = _seconds(at)
        self._advance(now)
        # An unknown balance breaks the chain: a change across the gap is not attributed.
        previous, self._balance = self._balance, value
        if value is None:
            if previous is not None:
                self._unknown_since = now
            return None
        for entry in self._pending:
            entry.blind = False
        if previous is None or value == previous:
            return None
        change = value - previous
        for i, entry in enumerate(self._pending):        # oldest first
            if _matches(entry.request, change, now):
                del self._pending[i]
                return ConfirmedTrade(entry.request, abs(change), at)
        self._unused.append((at, change))
        return None

    def tick(self, now: str) -> list[ConfirmedTrade]:
        """Trades taken as done with the wallet unknown, each handed out once."""
        self._advance(_seconds(now))
        done, self._assumed = self._assumed, []
        return done

    def pending(self, now: str) -> list[TradeRequest]:
        self._advance(_seconds(now))
        return [entry.request for entry in self._pending]

    def expired(self, now: str) -> list[TradeRequest]:
        """Never confirmed: offered to the pilot as a BOUGHT / SOLD prefill."""
        self._advance(_seconds(now))
        return list(self._expired)

    def discard(self, req: TradeRequest) -> None:
        """Forget a request the pilot has dealt with."""
        for entry in self._pending:
            if entry.request == req:
                self._pending.remove(entry)
                return
        if req in self._expired:
            self._expired.remove(req)

    def _advance(self, now: float) -> None:
        waiting = []
        for entry in self._pending:
            req = entry.request
            age = now - _seconds(req.at)
            if entry.blind and age > REFUSAL_WINDOW_SECONDS:
                self._assumed.append(ConfirmedTrade(req, _total(req), req.at, False))
            elif age > CONFIRM_WINDOW_SECONDS:
                self._expired.append(req)
            else:
                waiting.append(entry)
        self._pending = waiting
        del self._expired[:-_KEPT_EXPIRED]
        # Kept long enough for a log line that is read after the wallet has moved.
        keep = CONFIRM_WINDOW_SECONDS + EARLY_BALANCE_SECONDS
        self._unused = [(at, c) for at, c in self._unused if now - _seconds(at) <= keep]
