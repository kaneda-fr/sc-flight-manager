"""Feeds the TradeMatcher with the live Game.log lines the core tails and with the wallet from
the hub, and hands confirmed trades to the trade service as hints. Keeps what the pilot taught:
GUID -> commodity, in trade_guids.json.

Privacy: lines hold player, shop and kiosk ids. They are parsed here and dropped: never stored,
never logged (a failure is reported by its type only).

Clocks: log lines are stamped by the game in UTC, wallet changes by us when the hub delivers
them, also in UTC. Game and app run on the same PC, so no offset is applied; the matcher's
windows cover the telemetry and tail delays.

Use from the loop thread.
"""
from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import inspect
import json
import logging
from collections.abc import Callable
from pathlib import Path

from .log_events import ConfirmedTrade, TradeMatcher, parse_trade_line, parse_trade_refusal

log = logging.getLogger(__name__)

TICK_SECONDS = 1.0


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _wallet(snapshot: dict) -> int | None:
    cockpit = snapshot.get("cockpit") or {}
    if snapshot.get("link") != "live" or cockpit.get("status") != "live":
        return None
    value = (cockpit.get("values") or {}).get("uec_balance")
    return value if type(value) is int and value >= 0 else None


def _failed(what: str, error: BaseException) -> None:
    log.warning("trade log: %s failed (%s)", what, type(error).__name__)


class TradeLog:
    def __init__(self, guids_path: Path | None, *,
                 clock: Callable[[], dt.datetime] = _utcnow) -> None:
        self._path, self._clock = guids_path, clock
        self._matcher = TradeMatcher()
        self._wallet: int | None = None
        self._service = None
        self._names: dict[str, str] = {}
        self._loaded = False
        self._lock = asyncio.Lock()             # the file: one load or save at a time
        self._tasks: set[asyncio.Task] = set()
        self._running = False

    def attach(self, service) -> None:
        """`service.log_trade(request, amount_auec, wallet_confirmed)` (plain or async) gets
        each confirmed trade; it is given `guid_learned(guid, commodity)` and
        `name_of(guid)`, both plain functions."""
        self._service = service
        service.guid_learned = self.guid_learned
        service.name_of = self.name_of

    # ---- from the core's tail ----

    def line(self, text: str) -> None:
        """One new Game.log line (never history)."""
        try:
            if request := parse_trade_line(text):
                if done := self._matcher.request(request):
                    self._deliver([done])
            elif refusal := parse_trade_refusal(text):
                self._matcher.refusal(refusal)
        except Exception as error:  # noqa: BLE001 - a hint must not cost the core
            _failed("reading a line", error)

    def reset(self) -> None:
        """The log restarted: pending requests belong to the past."""
        try:
            self.tick()                         # what was already done still counts
            self._matcher = TradeMatcher()
            if self._wallet is not None:
                self._matcher.balance(self._wallet, self._now())
        except Exception as error:  # noqa: BLE001
            _failed("reset", error)

    # ---- wallet and time ----

    def observe(self, snapshot: dict) -> None:
        try:
            value = _wallet(snapshot)
            if value == self._wallet:
                return
            self._wallet = value
            if done := self._matcher.balance(value, self._now()):
                self._deliver([done])
        except Exception as error:  # noqa: BLE001
            _failed("reading the wallet", error)

    def tick(self) -> None:
        try:
            self._deliver(self._matcher.tick(self._now()))
        except Exception as error:  # noqa: BLE001
            _failed("tick", error)

    async def run(self, hub, tick: float = TICK_SECONDS) -> None:
        """Follow the hub and tick until cancelled. A second call returns at once."""
        if self._running:
            return
        self._running = True
        queue = hub.subscribe()
        loop = asyncio.get_running_loop()
        try:
            await self.load()
            due = loop.time() + tick
            while True:
                with contextlib.suppress(TimeoutError):
                    self.observe(await asyncio.wait_for(queue.get(), max(due - loop.time(), 0)))
                if loop.time() >= due:
                    self.tick()
                    due = loop.time() + tick
        finally:
            self._running = False
            hub.unsubscribe(queue)

    def _now(self) -> str:
        return self._clock().isoformat()

    def _deliver(self, trades: list[ConfirmedTrade]) -> None:
        for trade in trades:
            if self._service is None:
                return
            try:
                result = self._service.log_trade(trade.request, trade.amount_auec,
                                                 trade.wallet_confirmed)
                if inspect.isawaitable(result):
                    self._spawn(result)
            except Exception as error:  # noqa: BLE001
                _failed("delivering a trade", error)

    def _spawn(self, awaitable) -> None:
        async def guarded():
            try:
                await awaitable
            except Exception as error:  # noqa: BLE001
                _failed("a background call", error)
        task = asyncio.get_running_loop().create_task(guarded())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ---- GUID -> commodity ----

    def name_of(self, guid: str) -> str | None:
        return self._names.get(guid.lower()) if isinstance(guid, str) else None

    def guid_learned(self, guid: str, commodity: str) -> None:
        """Remember what the pilot recorded for a GUID; a new name replaces the old one."""
        if not (isinstance(guid, str) and guid and isinstance(commodity, str)
                and commodity.strip()):
            return
        if self._names.get(guid.lower()) == commodity:
            return
        self._names[guid.lower()] = commodity
        try:
            asyncio.get_running_loop()
        except RuntimeError:                    # no loop: kept in memory until a flush
            return
        self._spawn(self._save())

    async def load(self) -> None:
        async with self._lock:
            await self._load()

    async def flush(self) -> None:
        await self._save()

    async def _load(self) -> None:
        if self._loaded:
            return
        if self._path is not None:
            saved = await asyncio.to_thread(_read, self._path)
            self._names = {**saved, **self._names}      # newer lessons win
        self._loaded = True

    async def _save(self) -> None:
        if self._path is None:
            return
        async with self._lock:
            await self._load()                  # never overwrite a file not read yet
            try:
                await asyncio.to_thread(_write, self._path, json.dumps(self._names, indent=1))
            except OSError as error:
                _failed("saving the commodity ids", error)


def _read(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k.lower(): v for k, v in data.items() if isinstance(v, str)}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
