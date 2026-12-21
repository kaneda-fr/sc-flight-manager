"""The app's core loop: keep the schema check and device list current.

Each tick re-resolves the running StarCitizen.exe (the running process wins,
§10.3). It re-runs the preflight only when the exe's path, size or mtime
changed: the game started, switched channel, or was patched under an open app.
It also rescans the VKB devices. Blocking work (scanning a large exe,
enumerating HID) runs in worker threads, off the event loop.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections.abc import Callable
from pathlib import Path

from scfm import preflight
from scfm.schema.locate import running_exe
from scfm.display.xeneon import scan_xeneon
from scfm.ui.server import StatusHub
from scfm.ui.status import devices_status, overall, schema_status
from scfm.vkb.device import scan_devices

log = logging.getLogger(__name__)


class Supervisor:
    def __init__(self, hub: StatusHub, cache_dir: Path, reqs,
                 find_exe: Callable[[], Path | None] = running_exe,
                 scan: Callable[[], list] = scan_devices,
                 on_level: Callable[[str], None] | None = None,
                 on_report: Callable | None = None,
                 on_devices: Callable | None = None,
                 scan_xeneon: Callable[[], dict] = scan_xeneon,
                 on_check: Callable | None = None,
                 on_xeneon: Callable[[dict], None] | None = None,
                 clock: Callable[[], float] = time.time,
                 static_report=None) -> None:
        self._static_report, self._static_sent = static_report, False
        self._on_check, self._on_xeneon, self._clock = on_check, on_xeneon, clock
        self._requests = 0              # "Check now" presses
        self._notified = 0              # presses on_check has already been told about
        self._wake = asyncio.Event()
        self._tick_lock = asyncio.Lock()
        self._scan_xeneon = scan_xeneon
        self._on_report, self._on_devices = on_report, on_devices
        self.hub, self.cache_dir, self.reqs = hub, cache_dir, reqs
        self._find_exe, self._scan, self._on_level = find_exe, scan, on_level
        self._last_key: tuple | None = None
        self._force = False
        self.preflight_runs = 0

    def request_reprobe(self) -> None:
        self._force = True

    def check_now(self) -> int:
        """Run a tick at once instead of waiting for the interval. Call on the loop thread.
        Presses coalesce; returns the request number, which `checked.request` reaches
        once a tick that started after the press has finished."""
        self._requests += 1
        self._wake.set()
        return self._requests

    async def tick(self) -> None:
        async with self._tick_lock:      # never two ticks at once
            await self._tick()

    async def _check_exe(self) -> None:
        exe = await asyncio.to_thread(self._find_exe)
        if exe is None:
            self._last_key = None
            self.hub.publish(schema={"error": "StarCitizen.exe is not running "
                                              "(start the game, or pass --exe)"})
        else:
            try:
                st = Path(exe).stat()
                key = (str(exe), st.st_size, st.st_mtime_ns)
                if key != self._last_key or self._force:
                    self._force = False
                    report = await asyncio.to_thread(preflight.run, Path(exe), self.reqs, self.cache_dir)
                    self.preflight_runs += 1
                    self._last_key = key
                    self.hub.publish(schema=schema_status(report))
                    await self._notify(self._on_report, report)
            except Exception as e:  # noqa: BLE001 - shown on the status page, retried next tick
                self._last_key = None
                self.hub.publish(schema={"error": f"{type(e).__name__}: {e}"})

    async def _tick(self) -> None:
        handled = self._requests
        if self._static_report is not None:      # replaying a recording: the schema is in it
            if not self._static_sent:
                self._static_sent = True
                self.hub.publish(schema=schema_status(self._static_report))
                await self._notify(self._on_report, self._static_report)
        else:
            await self._check_exe()
        devices = await asyncio.to_thread(self._scan)
        self.hub.publish(devices=devices_status(devices))
        await self._notify(self._on_devices, devices)
        try:
            xeneon = await asyncio.to_thread(self._scan_xeneon)
            self.hub.publish(xeneon=xeneon)
            await self._notify(self._on_xeneon, xeneon)
        except Exception:  # noqa: BLE001 - optional hardware; retried next tick
            log.exception("xeneon scan failed")
        if self._on_level:
            self._on_level(overall(self.hub.snapshot()))
        self.hub.publish(checked={"at": self._clock(), "request": handled})

    @staticmethod
    async def _notify(callback, arg) -> None:
        """Call a sync or async callback; its failure must not stop the supervisor."""
        if callback is None:
            return
        try:
            result = callback(arg)
            if inspect.isawaitable(result):
                await result
        except Exception:  # noqa: BLE001
            log.exception("supervisor callback %s failed", getattr(callback, "__name__", callback))

    async def run_forever(self, interval: float = 5.0) -> None:
        while True:
            self._wake.clear()
            if self._requests != self._notified:
                self._notified = self._requests
                await self._notify(self._on_check, None)
            await self.tick()
            try:
                await asyncio.wait_for(self._wake.wait(), interval)
            except TimeoutError:
                pass
