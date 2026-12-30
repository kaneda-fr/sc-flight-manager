"""Dev mode, turned on and off while the app runs (`--dev` turns it on at start).

Off, nothing listens and nothing is collected. The choice is never saved: a port open to the
network must not come back on its own."""
from __future__ import annotations

import asyncio
import errno
import logging
import socket
from collections.abc import Callable
from pathlib import Path

from scfm.dev.server import PORT, allowed_peer, serve_dev
from scfm.dev.tap import DevTap, capture_app_log
from scfm.dev.token import load_or_create_token
from scfm.gamedata.files import GameFiles
from scfm.telemetry.redact import Redactor

log = logging.getLogger(__name__)


class DevUnavailable(Exception):
    """Dev mode cannot do this now; the text is for the player."""


def home_addresses(nics: dict, up: set[str], routed: str | None) -> list[str]:
    """The IPv4 addresses another computer at home may reach, likeliest first. Point-to-point
    links are VPNs; virtual machines' networks cannot be told apart, so they stay, later."""
    found = [a.address for name, addresses in nics.items() if name in up for a in addresses
             if a.family == socket.AF_INET and not a.ptp and allowed_peer(a.address)
             and not a.address.startswith(("127.", "169.254."))]
    return sorted(found, key=lambda a: (not a.startswith("192.168."), a != routed))


def lan_addresses() -> list[str]:
    import psutil
    try:
        # connecting a UDP socket sends nothing: it only asks which address the system would use
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 9))
            routed = probe.getsockname()[0]
    except OSError:
        routed = None
    try:
        up = {name for name, state in psutil.net_if_stats().items() if state.isup}
        return home_addresses(psutil.net_if_addrs(), up, routed)
    except (OSError, psutil.Error):
        return []


class DevMode:
    def __init__(self, hub, redactor: Redactor, token_file: Path, directory: Path, *, mode: str,
                 set_tap: Callable[[DevTap | None], None], port: int = PORT, host: str = "0.0.0.0",
                 recording_dropped: Callable[[], int] = lambda: 0, game: GameFiles | None = None,
                 addresses: Callable[[], list[str]] = lan_addresses) -> None:
        self._hub, self._redactor, self._set_tap = hub, redactor, set_tap
        self._token_file, self._directory, self._mode = token_file, directory, mode
        self._host, self._asked_port, self._recording_dropped = host, port, recording_dropped
        self._addresses, self._game = addresses, game
        self._lock = asyncio.Lock()
        self._tap: DevTap | None = None
        self._runner = self._release_log = self._perf_task = None
        self._port = port

    async def set(self, enabled: bool) -> dict:
        async with self._lock:
            if enabled and self._tap is None:
                await self._open()
            elif not enabled and self._tap is not None:
                await self._close()
            return {"enabled": enabled}

    async def connection(self) -> dict:
        """What the other computer needs. Only ever an answer to a request: the token is in
        neither the snapshot nor the log."""
        async with self._lock:
            if self._tap is None:
                raise DevUnavailable("Dev mode is off.")
            return {"addresses": await asyncio.to_thread(self._addresses), "port": self._port,
                    "token": await self._token()}

    async def _token(self) -> str:
        try:
            return await asyncio.to_thread(load_or_create_token, self._token_file)
        except OSError as error:
            raise DevUnavailable(f"The token cannot be saved: {error.strerror or error}") from error

    async def _open(self) -> None:
        await self._token()
        tap = DevTap(self._redactor)
        try:
            self._runner, self._port = await serve_dev(
                tap, self._hub, self._token_file, self._directory, mode=self._mode,
                port=self._asked_port, host=self._host, recording_dropped=self._recording_dropped,
                game=self._game)
        except OSError as error:
            why = ("is already in use" if error.errno == errno.EADDRINUSE
                   else f"cannot be opened: {error.strerror or error}")
            raise DevUnavailable(f"Port {self._asked_port} {why}.") from error
        self._tap, self._release_log = tap, capture_app_log(tap)
        self._set_tap(tap)
        self._perf_task = asyncio.create_task(tap.perf.run(
            self._hub.publish, cockpit_open=lambda: self._hub.pages["cockpit"] > 0))
        log.info("dev mode is on, port %s", self._port)

    async def _close(self) -> None:
        self._set_tap(None)
        self._release_log()
        self._perf_task.cancel()
        await asyncio.gather(self._perf_task, return_exceptions=True)
        self._tap.close()               # its streams end
        runner, self._runner, self._tap, self._release_log = self._runner, None, None, None
        try:
            await runner.cleanup()
        finally:
            self._hub.publish(dev=None, perf=None)     # after the last stream's own publish
        log.info("dev mode is off")
