"""Cargo hold log. The telemetry carries no cargo data, so this is a manual book.

Capacity comes from a per-ship user override, else the packaged table (`data/ships.json`,
class_name -> SCU, built by `tools/build_ship_table.py`), else nothing. The SCU aboard is
what the pilot logged with load/unload. State is kept per ship class name and saved in
`<cache>/cargo.json`; file access goes through `asyncio.to_thread`.
"""
from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path

from .hull import hull_of
from .ship_art import art_of

MAX_SCU = 100_000
LOG_LENGTH = 10
TABLE_PATH = Path(__file__).parent / "data" / "ships.json"


class CargoUnavailable(RuntimeError):
    """No ship is known yet, so there is no hold to log against."""


def _scu(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("scu must be a number")
    if not math.isfinite(value) or not 0 <= value <= MAX_SCU:
        raise ValueError(f"scu must be between 0 and {MAX_SCU}")
    return value


def _round(value: float) -> float:
    r = round(value, 4)
    return int(r) if r == int(r) else r


class _Hold:
    def __init__(self, ship_name: str = "") -> None:
        self.ship_name = ship_name
        self.loaded = 0
        self.override: float | None = None
        self.log: list[dict] = []


class CargoBook:
    def __init__(self, table: dict[str, float] | None = None) -> None:
        self._table = table or {}
        self._holds: dict[str, _Hold] = {}
        self._current: str | None = None

    # ---- following the ship ----

    def follow(self, class_name: str, ship_name: str = "") -> bool:
        """Make `class_name` the current hold. True when anything the screen shows changed."""
        hold = self._holds.get(class_name)
        changed = class_name != self._current
        if hold is None:
            hold = self._holds[class_name] = _Hold(ship_name)
            changed = True
        if ship_name and ship_name != hold.ship_name:
            hold.ship_name, changed = ship_name, True
        self._current = class_name
        return changed

    def _hold(self) -> tuple[str, _Hold]:
        if self._current is None:
            raise CargoUnavailable("no ship known yet")
        return self._current, self._holds[self._current]

    # ---- operations: each returns the new status ----

    def _change(self, hold: _Hold, new: float, at: float, where: str | None) -> dict:
        new = _round(min(max(new, 0), MAX_SCU * 10))
        delta = _round(new - hold.loaded)
        hold.loaded = new
        hold.log = (hold.log + [{"at": at, "delta": delta, "loaded_scu": new, "where": where}]
                    )[-LOG_LENGTH:]
        return self.status()

    def load(self, scu, *, at: float, where: str | None = None) -> dict:
        _, hold = self._hold()
        return self._change(hold, hold.loaded + _scu(scu), at, where)

    def unload(self, scu, *, at: float, where: str | None = None) -> dict:
        _, hold = self._hold()
        return self._change(hold, hold.loaded - _scu(scu), at, where)

    def set_loaded(self, scu, *, at: float, where: str | None = None) -> dict:
        _, hold = self._hold()
        return self._change(hold, _scu(scu), at, where)

    def set_capacity(self, scu, *, at: float = 0, where: str | None = None) -> dict:
        _, hold = self._hold()
        hold.override = _scu(scu)
        return self.status()

    def clear_capacity(self, *, at: float = 0, where: str | None = None) -> dict:
        _, hold = self._hold()
        hold.override = None
        return self.status()

    def apply(self, op: str, scu, *, at: float, where: str | None = None) -> dict:
        """The /api/cargo operations by name. ValueError on an unknown op or a bad scu;
        clear_capacity takes no scu."""
        if op == "clear_capacity":
            return self.clear_capacity(at=at, where=where)
        fn = {"load": self.load, "unload": self.unload, "set_loaded": self.set_loaded,
              "set_capacity": self.set_capacity}.get(op)
        if fn is None:
            raise ValueError("op must be load, unload, set_loaded, set_capacity or clear_capacity")
        return fn(scu, at=at, where=where)

    # ---- reading ----

    def capacity(self, class_name: str) -> tuple[float | None, str | None]:
        hold = self._holds.get(class_name)
        if hold is not None and hold.override is not None:
            return hold.override, "override"
        if class_name in self._table:
            return self._table[class_name], "table"
        return None, None

    def status(self) -> dict | None:
        """The hub `cargo` value; None until a ship is known."""
        if self._current is None:
            return None
        hold = self._holds[self._current]
        capacity, source = self.capacity(self._current)
        return {"class_name": self._current, "ship_name": hold.ship_name,
                "capacity_scu": capacity, "capacity_source": source,
                "hull": hull_of(self._current, capacity),
                "art": art_of(self._current),
                "loaded_scu": hold.loaded,
                "over_capacity": capacity is not None and hold.loaded > capacity,
                "log": [dict(entry) for entry in hold.log]}

    # ---- persistence ----

    def to_json(self) -> dict:
        return {"last": self._current, "ships": {
            name: {"ship_name": h.ship_name, "loaded_scu": h.loaded,
                   "capacity_override": h.override, "log": h.log}
            for name, h in self._holds.items()}}

    @classmethod
    def from_json(cls, data, table: dict[str, float] | None = None) -> "CargoBook":
        book = cls(table)
        ships = data.get("ships") if isinstance(data, dict) else None
        if not isinstance(ships, dict):
            return book
        for name, raw in ships.items():
            if not isinstance(name, str) or not isinstance(raw, dict):
                continue
            hold = _Hold(raw["ship_name"] if isinstance(raw.get("ship_name"), str) else "")
            try:
                hold.loaded = _round(_scu(raw.get("loaded_scu", 0)))
            except ValueError:
                pass
            try:
                hold.override = _scu(raw["capacity_override"]) if raw.get("capacity_override") is not None else None
            except ValueError:
                pass
            for entry in raw.get("log") if isinstance(raw.get("log"), list) else ():
                clean = _entry(entry)
                if clean:
                    hold.log.append(clean)
            hold.log = hold.log[-LOG_LENGTH:]
            book._holds[name] = hold
        last = data.get("last")
        book._current = last if last in book._holds else None
        return book


def _entry(entry) -> dict | None:
    if not isinstance(entry, dict):
        return None
    at, delta, loaded, where = (entry.get(k) for k in ("at", "delta", "loaded_scu", "where"))
    numbers = (at, delta, loaded)
    if any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n)
           for n in numbers):
        return None
    return {"at": at, "delta": delta, "loaded_scu": loaded,
            "where": where if isinstance(where, str) else None}


# ---- files (blocking work stays off the event loop) ----

def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


async def load_table(path: Path | None = None) -> dict[str, float]:
    """class_name -> SCU from the packaged table; empty when the file is absent or bad."""
    return await _table("ships", path)


async def load_sizes(path: Path | None = None) -> dict[str, float]:
    """class_name -> the ship's longest side in metres, from the same table."""
    return await _table("longest_side_m", path)


async def _table(key: str, path: Path | None) -> dict[str, float]:
    data = await asyncio.to_thread(_read_json, path or TABLE_PATH)
    ships = data.get(key) if isinstance(data, dict) else None
    if not isinstance(ships, dict):
        return {}
    return {k: v for k, v in ships.items() if isinstance(k, str) and isinstance(v, (int, float))
            and not isinstance(v, bool) and math.isfinite(v) and v > 0}


async def load_book(path: Path | None, table: dict[str, float] | None = None) -> CargoBook:
    data = await asyncio.to_thread(_read_json, path) if path is not None else None
    return CargoBook.from_json(data, table)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


async def save_book(book: CargoBook, path: Path | None) -> None:
    if path is not None:
        await asyncio.to_thread(_write, path, json.dumps(book.to_json(), indent=1))
