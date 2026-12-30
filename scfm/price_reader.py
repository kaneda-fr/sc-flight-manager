"""The price reader: the commodity terminal read from the player's own pictures, published as `price_reader`.

While on and its files are there, Windows watches the game's ScreenShots folder and only on a change is it listed (PictureWatch). A new picture (taken since
SCFM started, or since the reader was switched on) is read once its size stays the same, one at a time, in a child
process of low priority (scfm/ocr/worker.py), ended after two minutes without a picture. Pictures are never
copied or changed, and nothing of them is logged. One whose every row was read for sure and used goes to the Recycle
Bin; any other stays.

Sure rows go to the price book at once (scfm/trade/read_prices.py); doubtful ones wait in `check` for the player.
SCFM itself never imports numpy or onnxruntime.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from pathlib import Path

import aiohttp

from scfm.gamedata.files import PictureWatch
from scfm.gamedata.shell_folder import recycle
from scfm.haul_route import RouteUnavailable, _commodity_terminals, _current_hierarchy
from scfm.ocr import models, worker
from scfm.trade import advice
from scfm.trade.prices import PRICES_SECONDS, load_commodities
from scfm.trade.read_prices import PriceBook
from scfm.uex_setting import read_choice, write_choice

log = logging.getLogger(__name__)

INTERVAL_S = 2.0
FILES_S = 60                    # how often the model files are looked for
VISIT_S = 300                   # pictures of one terminal closer than this are counted together
IDLE_S = 120                    # without a picture, the reading process is ended
CANNOT_START = "The Price reader could not start on this PC."
_DAMAGED = "A Price reader file was damaged and has been deleted. Download it again."
_MAX_PRICE = 10**9
_UEX_ERRORS = (RouteUnavailable, TimeoutError, aiohttp.ClientError)


class PriceReader:
    def __init__(self, hub, path: Path | None, folder: Path, book: PriceBook, game=None, *, uex=None,
                 clock: Callable[[], float] = time.time, interval: float = INTERVAL_S,
                 child=None, discard: Callable[[Path], bool] = recycle, download: Callable = models.download, files: tuple = models.FILES) -> None:
        """`path`: the player's choice. `folder`: the model files. `game`: a GameFiles; None watches
        nothing (mock, replay). `uex`: the shared UEX client, else set by `attach`. `child`: reads the pictures."""
        self._hub, self._path, self._folder, self._book = hub, path, folder, book
        self._watch = PictureWatch(game, clock) if game is not None else None
        self._files_at: float | None = None
        self._visit: dict = {}                              # the terminal being read: its rows so far
        self._uex, self._clock, self._interval = uex, clock, interval
        self._download, self._files, self._discard = download, files, discard
        self._child = child or worker.Child(folder)
        self._closed = False
        self._since = clock()
        self._sizes: dict[str, tuple[int, list]] = {}       # pictures not read yet: size, where the player was
        self._done: set[tuple[str, float]] = set()
        self._used: float | None = None                     # last picture read by the running child
        self._verified = False
        self._downloading: asyncio.Task | None = None
        self._saving = asyncio.Lock()
        # downloading: percent or None. last: the last terminal picture; its `series` goes up with each, its `total` and
        # `doubtful` count the terminal's rows over the pictures of this visit. check: rows waiting for the player.
        self.state = {"installed": False, "enabled": False, "downloading": None, "busy": False, "message": None,
                      "last": None, "check": [], "revision": 0}

    def attach(self, uex) -> None:
        self._uex = uex

    async def load(self) -> None:
        await asyncio.to_thread(self._book.load)
        enabled = await asyncio.to_thread(read_choice, self._path, "the price reader")
        installed = await asyncio.to_thread(models.installed, self._folder, self._files)
        self._publish(enabled=enabled, installed=installed)

    def _active(self) -> bool:
        return self.state["installed"] and self.state["enabled"]

    def apply(self, rows: list[dict]) -> list[dict]:
        """For trade/prices.py: the read prices over UEX's rows, while the reader is on."""
        return self._book.apply(rows) if self._active() else rows

    async def run(self) -> None:
        """Watch the folder until cancelled."""
        try:
            while True:
                try:
                    await self.tick()
                except Exception as error:  # noqa: BLE001 - the reader must not cost anything else
                    log.warning("the price reader failed: %s", type(error).__name__)
                await asyncio.sleep(self._interval)
        finally:
            await self.close()

    async def close(self) -> None:
        """SCFM is closing: no more pictures, and the reading process has ended when this returns."""
        self._closed = True
        await self._end_child()
        if self._watch is not None:
            self._watch.close()

    async def _end_child(self) -> None:
        self._used = None
        await self._child.close()

    async def tick(self) -> None:
        """One look: read what is new and whole, end the reading process when nothing has come for a while."""
        if self._closed:
            return
        if self.state["downloading"] is None and (self._files_at is None or self._clock() - self._files_at >= FILES_S):
            self._files_at = self._clock()
            installed = await asyncio.to_thread(models.installed, self._folder, self._files)
            if installed != self.state["installed"]:
                self._since = self._clock()
                self._changed(installed=installed)
        if not self._active() or self._watch is None:
            if self._used is not None:
                await self._end_child()
            self._sizes.clear()
            return
        for path, size, at, place in await self._new_pictures():
            if not self._active() or self._closed:
                return
            await self._one(path, at, place)
        if self._used is not None and self._clock() - self._used >= IDLE_S:
            await self._end_child()

    async def _new_pictures(self) -> list[tuple[Path, int, float, list]]:
        """Those whose size has not changed since the last look, oldest first."""
        found = await asyncio.to_thread(self._watch.look, self._since, list(self._sizes))
        ready = []
        for path, st in found:
            key = (path.name, st.st_mtime)
            if key in self._done:
                continue
            seen = self._sizes.get(path.name)
            if seen is None:
                # where the player is when the picture appears
                self._sizes[path.name] = st.st_size, list(_current_hierarchy(self._hub.snapshot()))
            elif seen[0] != st.st_size or not st.st_size:
                self._sizes[path.name] = st.st_size, seen[1]
            else:
                del self._sizes[path.name]
                self._done.add(key)
                ready.append((path, st.st_size, st.st_mtime, seen[1]))
        return sorted(ready, key=lambda x: x[2])

    async def _one(self, path: Path, at: float, place: list) -> None:
        if not self._verified:
            if not await asyncio.to_thread(models.verify, self._folder, self._files):
                self._changed(installed=False, message=_DAMAGED)
                return
            self._verified = True
        self._publish(busy=True)
        try:
            commodities, problem = await self._commodities()
            self._used = self._clock()
            reading = await self._child.read(path, list(commodities))
            if reading.rows and self._active():         # no rows: not a terminal, nothing to say
                if await self._take(reading, int(at), place, commodities, problem):
                    await self._put_away(path, at)
        except worker.Closed:
            pass                                        # switched off or closing meanwhile
        except worker.EngineFailed as error:
            log.warning("the price reader did not start: %s", error)
            self._publish(message=CANNOT_START)
        except worker.ReadFailed as error:
            log.warning("a picture could not be read: %s", error)
            self._publish(message="A picture could not be read.")
        except Exception as error:  # noqa: BLE001 - the type only: a message may name the file
            log.warning("a picture could not be read: %s", type(error).__name__)
            self._publish(message="A picture could not be read.")
        finally:
            self._publish(busy=False)

    async def _put_away(self, path: Path, at: float) -> None:
        def go() -> bool:
            return path.lstat().st_mtime == at and self._discard(path)      # still the picture that was read
        try:
            if not await asyncio.to_thread(go):
                log.info("a picture that was read stays in its folder")
        except OSError as error:
            log.info("a picture that was read stays in its folder: %s", type(error).__name__)

    async def _commodities(self) -> tuple[dict[str, int], str | None]:
        """UEX's names and their ids; else none and why."""
        try:
            async with self._uex.session(timeout=20) as source:
                rows = await load_commodities(source)
        except _UEX_ERRORS as error:
            return {}, str(error) or "UEX did not answer."
        return {r["name"]: r["id"] for r in rows if r.get("name") and type(r.get("id")) is int}, None

    async def _take(self, reading, at: int, hierarchy: list, commodities: dict, problem: str | None) -> bool:
        """True when every row of the picture is now in the saved price book."""
        here, name, prices, reason = [], None, [], None
        if problem:
            reason = f"Nothing was used: {problem}"
        elif not hierarchy:
            reason = "Where you are is not known: nothing was used."
        else:
            try:
                async with self._uex.session(timeout=20) as source:
                    catalog = _commodity_terminals(await source.terminals())
                    name, here = next(((n, rows) for n in reversed(hierarchy)
                                       if (rows := advice.terminals_at(catalog, n))), (None, []))
                    if len(here) == 1:
                        prices = await source.table("commodities_prices_all", PRICES_SECONDS)
            except _UEX_ERRORS as error:
                here, reason = [], f"Nothing was used: {str(error) or 'UEX did not answer.'}"
            if reason is None and not here:
                reason = "No commodity terminal is known where you are: nothing was used."
            elif len(here) > 1:
                reason = f"{name} has several commodity terminals: nothing was used."
        last = {"at": at, "place": name, "side": reading.side, "used": 0, "check": 0, "missed": reading.missed,
                "reason": reason, "unused": [], "total": 0, "doubtful": 0,
                "series": ((self.state["last"] or {}).get("series") or 0) + 1}
        if reason:
            last["unused"] = [{"name": r.commodity or r.name, "price": r.price} for r in reading.rows if r.price]
            self._publish(last=last, message=None)
            return False
        terminal = here[0]["id"]
        uex = {r.get("id_commodity"): r for r in prices if r.get("id_terminal") == terminal}
        check = {(c["terminal"], c["commodity"], c["side"]): c for c in self.state["check"]}
        if self._visit.get("terminal") != terminal or self._clock() - self._visit["at"] > VISIT_S:
            self._visit = {"terminal": terminal, "rows": set()}
        self._visit["at"], rows = self._clock(), self._visit["rows"]
        for row in reading.rows:
            identity = commodities.get(row.commodity)
            if (identity is None or row.side not in ("buy", "sell") or type(row.price) is not int
                    or not 0 < row.price <= _MAX_PRICE or row.side == "buy" and type(row.scu) is not int):
                last["missed"] += 1
                continue
            key = (terminal, identity, row.side)
            check.pop(key, None)
            rows.add(key)
            theirs = uex.get(identity, {}).get(f"price_{row.side}")
            theirs = theirs if type(theirs) in (int, float) and theirs > 0 else None
            if row.sure and (theirs is None or theirs / 2 <= row.price <= theirs * 2):
                self._book.put(*key, row.price, row.scu, at)
                last["used"] += 1
            else:
                check[key] = {"id": uuid.uuid4().hex[:12], "terminal": terminal, "commodity": identity,
                              "name": row.commodity, "side": row.side, "price": row.price, "stock": row.scu,
                              "uex": theirs, "at": at, "place": name}
                last["check"] += 1
        last["doubtful"] = len(rows & check.keys())
        last["total"] = len(rows) - last["doubtful"]
        saved = await self._save()
        self._changed(last=last, check=list(check.values()), message=None)
        return saved and last["used"] == len(reading.rows) and not last["missed"]

    async def _save(self) -> bool:
        async with self._saving:
            try:
                await asyncio.to_thread(self._book.write, self._book.dump())
            except OSError as error:
                log.warning("the prices read are not saved: %s", type(error).__name__)
                return False
        return True

    async def op(self, op, value=None) -> dict:
        """What the page asks for: download, remove, enable (true or false), right (id), drop (id) or
        correct ({id, price}). ValueError when refused."""
        saved = True
        if op == "download":
            if not self.state["installed"] and self.state["downloading"] is None:
                if not self.state["enabled"]:           # asking for it is wanting it
                    await self.op("enable", True)
                self._publish(downloading=0, message=None)
                self._downloading = asyncio.create_task(self._fetch())
        elif op == "remove" and self.state["downloading"] is None:
            self._verified = False
            await self._end_child()                     # it may hold the files
            try:
                await asyncio.to_thread(models.remove, self._folder, self._files)
                message = None
            except OSError as error:
                log.warning("the price reader files stay: %s", type(error).__name__)
                message = "The files could not all be removed."
            installed = await asyncio.to_thread(models.installed, self._folder, self._files)
            self._changed(installed=installed, message=message)
        elif op == "enable" and isinstance(value, bool):
            if value and not self.state["enabled"]:
                self._since = self._clock()
            self._changed(enabled=value)        # applies at once, saved or not
            if not value:
                await self._end_child()
            if self._path is not None:
                try:
                    await asyncio.to_thread(write_choice, self._path, value)
                except OSError as error:
                    log.warning("the price reader setting is not saved: %s", type(error).__name__)
                    saved = False
        elif op in ("right", "drop", "correct"):
            await self._answer(op, value)
        else:
            raise ValueError("expected download, remove, enable with true|false, right, drop or correct")
        return {**self.state} if saved else {**self.state, "saved": False}

    async def _answer(self, op: str, value) -> None:
        identity = value.get("id") if op == "correct" and isinstance(value, dict) else value
        item = next((c for c in self.state["check"] if c["id"] == identity), None)
        if item is None:
            raise ValueError("unknown row")
        price = value.get("price") if op == "correct" else item["price"]
        if op != "drop":
            if type(price) is not int or not 0 < price <= _MAX_PRICE:
                raise ValueError("the price must be a whole number above 0")
            self._book.put(item["terminal"], item["commodity"], item["side"], price, item["stock"], item["at"])
        check = [c for c in self.state["check"] if c is not item]
        if op == "drop":
            self._publish(check=check)
        else:
            self._changed(check=check)
            await self._save()

    async def _fetch(self) -> None:
        try:
            await self._download(self._folder, lambda percent: self._publish(downloading=percent),
                                 files=self._files)
        except models.DownloadFailed as error:
            self._publish(downloading=None, message=str(error))
        except Exception as error:  # noqa: BLE001 - never stay on "downloading"
            log.warning("the price reader download failed: %s", type(error).__name__)
            self._publish(downloading=None, message="The download failed.")
        else:
            self._since, self._verified = self._clock(), True       # just checked
            self._changed(downloading=None, installed=True, message=None)

    def _changed(self, **changes) -> None:
        """What the trade advice is calculated from may have changed: it watches `revision`."""
        self._publish(revision=self.state["revision"] + 1, **changes)

    def _publish(self, **changes) -> None:
        self.state = {**self.state, **changes}
        self._hub.publish(price_reader=self.state)
