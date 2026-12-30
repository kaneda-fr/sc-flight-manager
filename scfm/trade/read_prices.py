"""Prices read from the commodity terminal (price reader design, "Using the prices"), laid over UEX's rows.

One entry per terminal, commodity and side ("buy": the player pays it, "sell": the shop pays it), dated with the
picture's time and dropped after 7 days.

A UEX row carries one date for both its sides. A picture shows one side only, so a row is split in two: the side
read, dated with the picture, and the other side as UEX has it, with UEX's date. Re-dating the whole row would make
an old price look fresh; keeping UEX's date on the whole row would make the price just read look old.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

KEEP_S = 7 * 86_400                     # as old as the advice accepts (advice.MAX_AGE_DAYS)
SIDES = ("buy", "sell")


def _count(value) -> bool:
    return type(value) is int and value >= 0


class PriceBook:
    """Use from the loop thread; `load` and `write` block."""

    def __init__(self, path: Path | None, *, clock: Callable[[], float] = time.time) -> None:
        self._path, self._clock = path, clock
        self._entries: dict[tuple[int, int, str], tuple[int, int | None, int]] = {}     # price, stock, at

    def put(self, terminal: int, commodity: int, side: str, price: int, stock: int | None, at: int) -> None:
        """`stock` is kept on the buy side only: the sell page's amount is not the room left."""
        key = (terminal, commodity, side)
        kept = self._entries.get(key)
        if kept is None or at >= kept[2]:
            self._entries[key] = (price, stock if side == "buy" else None, int(at))

    def apply(self, rows: list[dict]) -> list[dict]:
        """UEX's rows with the newer read prices laid over them. `rows` and its rows are not changed. A UEX row
        newer than the picture wins. scu_sell, scu_sell_stock and status_sell are never touched."""
        mine: dict[tuple, dict] = {}
        for (terminal, commodity, side), entry in self._entries.items():
            if self._clock() - entry[2] <= KEEP_S:
                mine.setdefault((terminal, commodity), {})[side] = entry
        if not mine:
            return rows
        out, seen = [], set()
        for row in rows:
            key = (row.get("id_terminal"), row.get("id_commodity"))
            stamp = row.get("date_modified")
            stamp = stamp if type(stamp) in (int, float) else 0
            newer = {side: e for side, e in mine.get(key, {}).items() if e[2] >= stamp}
            seen.add(key)
            if not newer:
                out.append(row)
                continue
            rest = {**row, **{f"price_{side}": 0 for side in newer}}
            if rest.get("price_buy") or rest.get("price_sell"):
                out.append(rest)
            out.extend(_overlaid(row, side, entry) for side, entry in newer.items())
        for key, sides in mine.items():
            if key not in seen:
                empty = {"id_terminal": key[0], "id_commodity": key[1], "price_buy": 0, "price_sell": 0,
                         "scu_buy": 0, "status_buy": None, "scu_sell": 0, "scu_sell_stock": 0, "status_sell": None}
                out.extend(_overlaid(empty, side, entry) for side, entry in sides.items())
        return out

    def load(self) -> None:
        if self._path is None:
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as error:
            log.warning("the prices read are not loaded: %s", type(error).__name__)
            return
        for e in data if isinstance(data, list) else ():
            if not isinstance(e, dict) or e.get("side") not in SIDES:
                continue
            values = [e.get(k) for k in ("terminal", "commodity", "price", "at")]
            stock = e.get("stock")
            if all(map(_count, values)) and (stock is None or _count(stock)):
                terminal, commodity, price, at = values
                if self._clock() - at <= KEEP_S:
                    self.put(terminal, commodity, e["side"], price, stock, at)

    def dump(self) -> str:
        """What `write` saves; taken on the loop thread, entries too old left out."""
        self._entries = {k: e for k, e in self._entries.items() if self._clock() - e[2] <= KEEP_S}
        return json.dumps([{"terminal": t, "commodity": c, "side": s, "price": p, "stock": q, "at": at}
                           for (t, c, s), (p, q, at) in self._entries.items()])

    def write(self, text: str) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        part = self._path.with_suffix(".tmp")
        part.write_text(text, encoding="utf-8")
        part.replace(self._path)

    def save(self) -> None:
        self.write(self.dump())


def _overlaid(row: dict, side: str, entry: tuple) -> dict:
    """A row that carries this side only, as the picture showed it."""
    price, stock, at = entry
    out = {**row, f"price_{side}": price, "price_sell" if side == "buy" else "price_buy": 0, "date_modified": at}
    if side == "buy":
        out["status_buy"] = None            # UEX's "empty" is older than the picture
        if stock is not None:
            out["scu_buy"] = stock
    return out
