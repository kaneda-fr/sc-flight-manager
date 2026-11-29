"""The app core: telemetry frames in, LEDs and status out. All on the asyncio loop.

    report ──► (re)start TelemetryClient ──frame──► translate ──► StateStore
                                                                     │ snapshot(now)
    status hub ◄── evaluate(state, page) ◄───────────────────────────┘
                          └── to_configs ──► LedWriter (one thread write at a time)

A 0.2 s tick re-evaluates so latches expire and the no-link signature shows
when no game is running. Nothing here blocks the loop: HID goes through
`asyncio.to_thread`, and writes are coalesced so a slow device only ever sees
the latest desired state.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable

from scfm.policy import POSITIONS, evaluate, to_configs
from scfm.policy.led import off
from scfm.policy.evaluate import PAGES
from scfm.state import StateStore, translate
from scfm.telemetry.client import TelemetryClient
from scfm.telemetry.recording import replay
from scfm.vkb.device import LedWriter, ScannedDevice, open_device
from scfm.vkb.inventory import KNOWN_PIDS, SEM_LEDS

log = logging.getLogger(__name__)

WAITING_CLEAR_AFTER = 5.0   # s without frames before stale state stops showing as live
# Bare EVO sticks never carry the SEM. The EVO+SEM composite PID is unknown (§2.7).
BARE_EVO_PIDS = frozenset(pid for pid, name in KNOWN_PIDS.items()
                          if "EVO" in name and "SEM" not in name)


def select_sem(devices: list[ScannedDevice], sem_pid: int | None = None
               ) -> tuple[ScannedDevice | None, str]:
    """Pick the device that carries the SEM's LEDs, and say why (or why not).

    Candidates have the LED interface and are not a known bare EVO. Exactly one
    is the SEM; zero or several drive nothing. `sem_pid` overrides the guess.
    """
    leds = [d for d in devices if d.led_interface]
    if sem_pid is not None:
        hits = [d for d in leds if d.info.pid == sem_pid]
        if len(hits) == 1:
            return hits[0], f"SEM: 0x{sem_pid:04X} (--sem-pid)"
        if not hits:
            return None, f"--sem-pid 0x{sem_pid:04X}: no such device with an LED interface"
        return None, f"--sem-pid 0x{sem_pid:04X} matches {len(hits)} interfaces"
    cands = [d for d in leds if d.info.pid not in BARE_EVO_PIDS]
    if len(cands) == 1:
        d = cands[0]
        return d, f"SEM: 0x{d.info.pid:04X} (only LED-capable device that is not a bare EVO)"
    if not cands:
        return None, "no SEM found: no VKB device exposes the LED interface"
    pids = ", ".join(f"0x{d.info.pid:04X}" for d in cands)
    return None, f"several candidates: {pids}, pass --sem-pid"


class ReplayClient:
    """Stands in for TelemetryClient: replays a recording in real time, looping."""

    def __init__(self, path, pool, on_frame, on_link) -> None:
        self._path, self._pool, self._on_frame, self._on_link = path, pool, on_frame, on_link
        self._task: asyncio.Task | None = None

    async def run(self) -> None:
        self._task = asyncio.current_task()
        frames = await asyncio.to_thread(lambda: list(replay(self._path, self._pool)))
        if not frames:
            log.warning("replay file %s has no frames", self._path)
            self._on_link("waiting")
            await asyncio.Event().wait()
        self._on_link("live")
        while True:
            prev = 0.0
            for t, msg in frames:
                await asyncio.sleep(max(0.0, t - prev))
                prev = t
                self._on_frame(msg)
            await asyncio.sleep(0.5)

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


class Core:
    def __init__(self, hub, *, clock: Callable[[], float] = time.monotonic,
                 client_factory=TelemetryClient, tick: float = 0.2,
                 writer_factory=LedWriter, open_device=open_device,
                 sem_pid: int | None = None, tap: Callable | None = None) -> None:
        self.hub, self._clock, self._factory, self._tick = hub, clock, client_factory, tick
        self._writer_factory, self._open, self._sem_pid, self._tap = (
            writer_factory, open_device, sem_pid, tap)
        self.store = StateStore()
        self.page = "combat"
        self._unsupported: set = set()
        self._link = "down"
        self._waiting_since: float | None = None
        self._fingerprint: str | None = None
        self._client = None
        self._client_task: asyncio.Task | None = None
        # LED output
        self.writer = None
        self._dev = None
        self._dev_path: bytes | None = None
        self._configs: list | None = None
        self._desired: list | None = None
        self._write_task: asyncio.Task | None = None
        self._published = None
        self._sem_base: dict = {"pid": None, "reason": "no device scan yet"}
        self._sem_error: str | None = None
        self._closed = False
        hub.publish(link=self._link)
        self._publish_sem()
        self.refresh()

    # ---- telemetry side ----

    async def on_report(self, report) -> None:
        if self._closed:
            return
        self._unsupported = set(report.unsupported)
        if not report.telemetry_ok:
            await self._stop_client()
            self._fingerprint = None
            self._set_link("down")
        elif report.fingerprint != self._fingerprint or self._client is None:
            await self._stop_client()
            self._fingerprint = report.fingerprint
            self._client = self._factory(report.pool, self.on_frame, self.on_link)
            self._client_task = asyncio.get_running_loop().create_task(self._client.run())
        self.refresh()

    async def _stop_client(self) -> None:
        client, task = self._client, self._client_task
        self._client = self._client_task = None
        if task is not None:
            task.cancel()          # also covers a task that has not started yet
        if client is not None:
            await client.stop()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    def on_frame(self, msg) -> None:
        """Called by the client per frame. Never raises: a bad frame must not
        kill the telemetry stream."""
        try:
            if self._tap is not None:
                try:
                    self._tap(msg)
                except Exception:  # noqa: BLE001 - a recorder failure must not cost the LEDs
                    log.exception("frame tap failed")
            state = translate(msg, self._unsupported)
            self.store.update(state, self._clock())
            self.refresh()
        except Exception:  # noqa: BLE001
            log.exception("frame handling failed")

    def on_link(self, state: str) -> None:
        try:
            self._set_link(state)
            self.refresh()
        except Exception:  # noqa: BLE001
            log.exception("link handling failed")

    def _set_link(self, state: str) -> None:
        if state != self._link:
            self._waiting_since = self._clock() if state == "waiting" else None
        self._link = state
        if state == "down":
            self.store.clear()
        self.hub.publish(link=state)

    # ---- policy side ----

    def set_page(self, page: str) -> None:
        if page not in PAGES:
            raise ValueError(f"unknown page {page!r}; expected one of {sorted(PAGES)}")
        self.page = page
        self.refresh()

    def refresh(self) -> None:
        if self._closed:
            return
        now = self._clock()
        if (self._link == "waiting" and self._waiting_since is not None
                and now - self._waiting_since > WAITING_CLEAR_AFTER):
            self.store.clear()     # menus for too long: stale state must not look live
        leds = evaluate(self.store.snapshot(now), self.page)
        payload = {SEM_LEDS[POSITIONS[pos]]: {"color": led.color, "pattern": led.pattern,
                                              "reason": led.reason, "position": pos}
                   for pos, led in leds.items()}
        if (payload, self.page) != self._published:
            self._published = (payload, self.page)
            self.hub.publish(leds=payload, page=self.page)
        configs = to_configs(leds)
        if configs != self._configs:
            self._configs = configs
            self._push()

    async def run_tick(self) -> None:
        while True:
            await asyncio.sleep(self._tick)
            try:
                self.refresh()
            except Exception:  # noqa: BLE001
                log.exception("tick failed")

    # ---- LED output ----

    async def on_devices(self, devices: list[ScannedDevice]) -> None:
        if self._closed:
            return
        chosen, reason = select_sem(devices, self._sem_pid)
        self._sem_base = {"pid": f"0x{chosen.info.pid:04X}" if chosen else None,
                          "reason": reason}
        await self.set_device(chosen)

    async def set_device(self, scanned: ScannedDevice | None) -> None:
        """Drive `scanned` (None: nobody). Reopens only when the device changed
        or its writer was dropped after a failure."""
        path = scanned.info.path if scanned else None
        if path == self._dev_path and (path is None or self.writer is not None):
            self._publish_sem()
            return
        await self._close_device()
        self._sem_error = None
        if scanned is not None:
            try:
                dev = await asyncio.to_thread(self._open, path)
            except Exception as e:  # noqa: BLE001 - retried on the next scan
                log.warning("could not open LED device: %s", e)
                self._sem_error = f"could not open device: {e}"
            else:
                writer = self._writer_factory(dev)
                writer.reset()      # a fresh connection: resend every LED
                self._dev, self.writer, self._dev_path = dev, writer, path
                self._push()
        self._publish_sem()

    async def _close_device(self) -> None:
        dev, task = self._dev, self._write_task
        self.writer = self._dev = self._dev_path = None
        self._desired = None
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        if dev is not None:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(dev.close)

    def _push(self) -> None:
        if self.writer is None or self._configs is None:
            return
        self._desired = self._configs
        if self._write_task is None:
            self._write_task = asyncio.get_running_loop().create_task(self._write_loop())

    async def _write_loop(self) -> None:
        """The only writer: always applies the latest desired configs."""
        try:
            while self._desired is not None:
                configs, self._desired = self._desired, None
                writer = self.writer
                if writer is None:
                    break
                try:
                    ok = await asyncio.to_thread(writer.apply, configs)
                except Exception:  # noqa: BLE001
                    log.exception("LED write failed")
                    ok = False
                if not ok and self.writer is writer:
                    self._sem_error = "LED write failed; reopening on the next scan"
                    await self._close_device_from_writer()
        finally:
            self._write_task = None

    async def _close_device_from_writer(self) -> None:
        dev = self._dev
        self.writer = self._dev = self._dev_path = None
        self._desired = None
        self._publish_sem()
        if dev is not None:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(dev.close)

    def _publish_sem(self) -> None:
        self.hub.publish(sem={**self._sem_base, "error": self._sem_error,
                              "driving": self.writer is not None})

    async def drain(self) -> None:
        """Wait for the pending LED write, if any (tests, shutdown)."""
        while self._write_task is not None:
            await asyncio.gather(self._write_task, return_exceptions=True)

    async def shutdown(self) -> None:
        """Quit: stop the stream, turn every LED dark, release the device.

        Dark means "app not running" (design doc §6.6); leaving the last state
        lit would show a frozen panel as if it were live. After this nothing
        relights the LEDs or reopens the device. Safe to call twice.
        """
        if self._closed:
            return
        self._closed = True
        await self._stop_client()
        self._configs = to_configs({pos: off("app stopped") for pos in POSITIONS})
        self._push()
        await self.drain()
        await self._close_device()

    async def aclose(self) -> None:
        await self.shutdown()
