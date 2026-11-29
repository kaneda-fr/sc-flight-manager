"""Local status page: JSON snapshot + server-sent events. Design doc §11.

Binds 127.0.0.1 and refuses requests whose Host header is not a loopback name,
so a web page in a browser cannot reach it through DNS rebinding. The one write
endpoint, POST /api/page, also refuses a non-loopback Origin and any body that
is not application/json (CSRF: a foreign page can send a form POST to
127.0.0.1 without a CORS preflight, but it cannot make it JSON or hide its
Origin). That matters most once phase B adds endpoints that inject game input.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

STATIC = Path(__file__).parent / "static"
_LOOPBACK = {"127.0.0.1", "localhost", "[::1]"}
_LOOPBACK_NAMES = {"127.0.0.1", "localhost", "::1"}   # urlsplit strips the brackets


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


def _origin_is_loopback(origin: str, request: web.Request) -> bool:
    """http://<loopback name>:<this server's port>. "null" and anything else fail."""
    try:
        u = urlsplit(origin)
        return (u.scheme == "http" and u.hostname in _LOOPBACK_NAMES
                and not u.path.strip("/") and u.port == request.url.port)
    except ValueError:
        return False


def make_app(hub: StatusHub, on_page: Callable[[str], None] | None = None) -> web.Application:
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

    async def set_page(request):
        origin = request.headers.get("Origin")
        if origin is not None and not _origin_is_loopback(origin, request):
            raise web.HTTPForbidden(text="cross-origin request refused")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType(text="send application/json")
        if on_page is None:
            raise web.HTTPNotFound()
        try:
            page_name = (await request.json()).get("page")
        except (ValueError, AttributeError):
            raise web.HTTPBadRequest(text='expected {"page": "<name>"}') from None
        try:
            if not isinstance(page_name, str):
                raise ValueError("page must be a string")
            on_page(page_name)
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        return web.json_response({"page": page_name})

    app = web.Application(middlewares=[_loopback_only])
    app.add_routes([web.get("/", page), web.get("/api/status", status),
                    web.get("/api/events", events), web.post("/api/page", set_page)])
    return app


async def serve(hub: StatusHub, port: int = 0,
                on_page: Callable[[str], None] | None = None) -> tuple[web.AppRunner, int]:
    """Start on 127.0.0.1; port 0 picks a free one. Returns (runner, port)."""
    runner = web.AppRunner(make_app(hub, on_page))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    return runner, site._server.sockets[0].getsockname()[1]
