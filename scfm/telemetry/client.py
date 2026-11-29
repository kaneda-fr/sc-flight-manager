"""gRPC client for the game's local telemetry stream.

The game only serves frames while a ship or character is active, so silence is
normal (menus, loading screens, §2.1). The client therefore reports a link
state, not just frames: "down" (no stream), "waiting" (stream open but no recent
frame) and "live". Staleness is judged by a timer, so "live" decays to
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

PKG = "sc.game.telemetry.v1"
METHOD = f"/{PKG}.GameTelemetryService/TelemetryStream"
BACKOFF_MIN, BACKOFF_MAX = 0.5, 10.0
log = logging.getLogger(__name__)


class TelemetryClient:
    def __init__(self, pool, on_frame: Callable, on_link: Callable[[str], None],
                 target: str = "127.0.0.1:2942", *, sleep=asyncio.sleep,
                 clock=time.monotonic, stale_after: float = 1.5) -> None:
        self._req = message_class(pool, f"{PKG}.TelemetryStreamRequest")
        self._resp = message_class(pool, f"{PKG}.TelemetryStreamResponse")
        self._on_frame, self._on_link, self._target = on_frame, on_link, target
        self._sleep, self._clock, self._stale_after = sleep, clock, stale_after
        self._link: str | None = None
        self._task: asyncio.Task | None = None

    def _set_link(self, state: str) -> None:
        if state != self._link:
            self._link = state
            self._on_link(state)

    async def run(self) -> None:
        """Connect, stream and reconnect forever. Only cancellation escapes."""
        self._task = asyncio.current_task()
        delay = BACKOFF_MIN
        while True:
            self._set_link("down")
            try:
                if await self._stream_once():
                    delay = BACKOFF_MIN
            except asyncio.CancelledError:
                raise
            except grpc.aio.AioRpcError as e:   # game not running, or stream dropped
                log.debug("telemetry stream: %s", e.code())
            except Exception:  # noqa: BLE001 - retried, never fatal; but a bug must leave a trace
                log.exception("telemetry stream failed")
            self._set_link("down")
            await self._sleep(delay)
            delay = min(delay * 2, BACKOFF_MAX)

    async def _stream_once(self) -> bool:
        """Run one connection; True if at least one frame arrived."""
        got_frame = False
        async with grpc.aio.insecure_channel(self._target) as channel:
            call = channel.unary_stream(
                METHOD, request_serializer=self._req.SerializeToString,
                response_deserializer=self._resp.FromString)(self._req())
            nxt: asyncio.Future | None = None
            try:
                await call.wait_for_connection()
                self._set_link("waiting")
                last = None                      # clock() of the latest frame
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
                    got_frame, last = True, self._clock()
                    self._set_link("live")
                    self._on_frame(msg)
                    nxt = asyncio.ensure_future(call.__aiter__().__anext__())
            finally:
                if nxt is not None:
                    nxt.cancel()
                call.cancel()

    async def stop(self) -> None:
        """Cancel `run()` and wait for it to unwind."""
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
