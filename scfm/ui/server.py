"""Local status page: JSON snapshot + server-sent events. Design doc §11.

Read-only in phase A. Binds 127.0.0.1 and refuses requests whose Host header
is not a loopback name, so a web page in a browser cannot reach it through
DNS rebinding. That matters most once phase B adds endpoints that inject
game input.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from aiohttp import web

STATIC = Path(__file__).parent / "static"
_LOOPBACK = {"127.0.0.1", "localhost", "[::1]"}


class StatusHub:
    """The app's current status, and its subscribers. Use from the loop thread."""

    def __init__(self) -> None:
        self._state: dict = {}
        self._subs: set[asyncio.Queue] = set()

    def snapshot(self) -> dict:
        return dict(self._state)

    def publish(self, **parts) -> None:
        self._state.update(parts)
        snap = self.snapshot()
        for q in self._subs:
            if q.full():            # a snapshot: only the latest matters
                q.get_nowait()
            q.put_nowait(snap)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1)
        q.put_nowait(self.snapshot())
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)


@web.middleware
async def _loopback_only(request: web.Request, handler):
    host = request.host.rsplit(":", 1)[0] if not request.host.startswith("[") \
        else request.host.split("]")[0] + "]"
    if host not in _LOOPBACK:
        raise web.HTTPForbidden(text="local access only")
    return await handler(request)


def make_app(hub: StatusHub) -> web.Application:
    async def page(_request):
        return web.FileResponse(STATIC / "index.html")

    async def status(_request):
        return web.json_response(hub.snapshot())

    async def events(request):
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream",
                                           "Cache-Control": "no-cache"})
        await resp.prepare(request)
        q = hub.subscribe()
        try:
            while True:
                snap = await q.get()
                await resp.write(f"data: {json.dumps(snap)}\n\n".encode())
        except (ConnectionResetError, asyncio.CancelledError):
            pass
        finally:
            hub.unsubscribe(q)
        return resp

    app = web.Application(middlewares=[_loopback_only])
    app.add_routes([web.get("/", page), web.get("/api/status", status),
                    web.get("/api/events", events)])
    return app


async def serve(hub: StatusHub, port: int = 0) -> tuple[web.AppRunner, int]:
    """Start on 127.0.0.1; port 0 picks a free one. Returns (runner, port)."""
    runner = web.AppRunner(make_app(hub))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    return runner, site._server.sockets[0].getsockname()[1]
