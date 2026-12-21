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
                 scan_xeneon: Callable[[], dict] = scan_xeneon) -> None:
        self._scan_xeneon = scan_xeneon
        self._on_report, self._on_devices = on_report, on_devices
        self.hub, self.cache_dir, self.reqs = hub, cache_dir, reqs
        self._find_exe, self._scan, self._on_level = find_exe, scan, on_level
        self._last_key: tuple | None = None
        self._force = False
        self.preflight_runs = 0

    def request_reprobe(self) -> None:
        self._force = True

    async def tick(self) -> None:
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
        devices = await asyncio.to_thread(self._scan)
        self.hub.publish(devices=devices_status(devices))
        await self._notify(self._on_devices, devices)
        try:
            self.hub.publish(xeneon=await asyncio.to_thread(self._scan_xeneon))
        except Exception:  # noqa: BLE001 - optional hardware; retried next tick
            log.exception("xeneon scan failed")
        if self._on_level:
            self._on_level(overall(self.hub.snapshot()))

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
            await self.tick()
            await asyncio.sleep(interval)
