"""gRPC client for the game's local telemetry stream.

5.0 sends game/header frames even in menus. Silence means waiting or stale.
The client reports link state: "down" (no stream), "waiting" (no fresh frame),
"auth_required" (credentials rejected) and "live". Staleness is judged by a timer,
so "live" decays to
"waiting" even when nothing arrives. No generated code: the message classes
come from the schema read out of the exe.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

import grpc

from scfm.schema.pool import message_class
from scfm.schema.requirements import FRAME_SEQUENCE
from scfm.schema.verify import verify

PKG = "sc.game.telemetry.v1"
METHOD = f"/{PKG}.GameTelemetryService/TelemetryStream"
BACKOFF_MIN, BACKOFF_MAX = 0.5, 10.0
log = logging.getLogger(__name__)


class TelemetryClient:
    def __init__(self, pool, on_frame: Callable, on_link: Callable[[str], None],
                 target: str = "127.0.0.1:2942", *, sleep=asyncio.sleep,
                 clock=time.monotonic, stale_after: float = 1.5, passphrase: str = "") -> None:
        self._req = message_class(pool, f"{PKG}.TelemetryStreamRequest")
        self._resp = message_class(pool, f"{PKG}.TelemetryStreamResponse")
        self._has_sequence = all(c.ok for c in verify(pool, FRAME_SEQUENCE))
        self._on_frame, self._on_link, self._target = on_frame, on_link, target
        self._sleep, self._clock, self._stale_after = sleep, clock, stale_after
        self._link: str | None = None
        self._task: asyncio.Task | None = None
        self._passphrase = passphrase
        self._credentials_changed = asyncio.Event()
        self._retry = asyncio.Event()
        self._call = None

    def retry_now(self) -> None:
        """Skip the backoff, or the wait for new credentials, and reconnect now (the
        "Check now" button). Harmless while streaming."""
        self._retry.set()

    async def _pause(self, delay: float | None) -> None:
        """Wait `delay` s (forever if None), or until retry_now / new credentials."""
        waits = [asyncio.ensure_future(self._retry.wait()),
                 asyncio.ensure_future(self._credentials_changed.wait())]
        sleeper = asyncio.ensure_future(self._sleep(delay)) if delay is not None else None
        pending = waits + ([sleeper] if sleeper else [])
        try:
            await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            if sleeper is not None and sleeper.done():
                sleeper.result()          # a cancellation raised by the sleep still escapes
        finally:
            for t in pending:
                t.cancel()

    def set_passphrase(self, passphrase: str) -> None:
        """Keep credentials in memory, and reconnect on an explicit user update."""
        self._passphrase = passphrase
        self._credentials_changed.set()
        if self._call is not None:
            self._call.cancel()

    def _set_link(self, state: str) -> None:
        if state != self._link:
            self._link = state
            self._on_link(state)

    async def run(self) -> None:
        """Connect, stream and reconnect forever. Only cancellation escapes."""
        self._task = asyncio.current_task()
        delay = BACKOFF_MIN
        while True:
            self._credentials_changed.clear()
            self._retry.clear()
            self._set_link("down")
            try:
                if await self._stream_once():
                    delay = BACKOFF_MIN
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
                if self._credentials_changed.is_set():
                    continue
                raise
            except grpc.aio.AioRpcError as e:   # game not running, or stream dropped
                log.debug("telemetry stream: %s", e.code())
                if e.code() == grpc.StatusCode.UNAUTHENTICATED:
                    self._set_link("auth_required")
                    await self._pause(None)
                    delay = BACKOFF_MIN
                    continue
            except Exception:  # noqa: BLE001 - retried, never fatal; but a bug must leave a trace
                log.exception("telemetry stream failed")
            self._set_link("down")
            await self._pause(delay)
            delay = min(delay * 2, BACKOFF_MAX)

    async def _stream_once(self) -> bool:
        """Run one connection; True if at least one frame arrived."""
        got_frame = False
        async with grpc.aio.insecure_channel(self._target) as channel:
            call = channel.unary_stream(
                METHOD, request_serializer=self._req.SerializeToString,
                response_deserializer=self._resp.FromString)(
                    self._req(), metadata=(("authorization", f"Bearer {self._passphrase}"),)
                    if self._passphrase else ())
            self._call = call
            nxt: asyncio.Future | None = None
            try:
                await call.wait_for_connection()
                self._set_link("waiting")
                last = None                      # clock() of the latest frame
                sequence = None                  # scoped to this game connection
                nxt = asyncio.ensure_future(call.__aiter__().__anext__())
                while True:
                    timeout = None if last is None else max(0.0, last + self._stale_after - self._clock())
                    done, _ = await asyncio.wait({nxt}, timeout=timeout)
                    if not done:                 # silent for stale_after
                        self._set_link("waiting")
                        last = None
                        continue
                    try:
                        msg = nxt.result()
                    except StopAsyncIteration:
                        return got_frame
                    nxt = asyncio.ensure_future(call.__aiter__().__anext__())
                    if self._has_sequence:
                        current = msg.header.sequence if msg.HasField("header") else None
                        if current is None or (sequence is not None and current <= sequence):
                            if last is not None and self._clock() - last >= self._stale_after:
                                self._set_link("waiting")
                                last = None
                            continue
                        sequence = current
                    got_frame, last = True, self._clock()
                    self._set_link("live")
                    self._on_frame(msg)
            finally:
                if nxt is not None:
                    nxt.cancel()
                call.cancel()
                self._call = None

    async def stop(self) -> None:
        """Cancel `run()` and wait for it to unwind."""
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
