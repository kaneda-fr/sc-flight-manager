"""Local status page: JSON snapshot + server-sent events. Design doc §11.

Binds 127.0.0.1 and refuses requests whose Host header is not a loopback name,
so a web page in a browser cannot reach it through DNS rebinding. The write
endpoints (page, identify, LED mapping, telemetry passphrase, actions, screen, version check, price reader and check-now) share one guard: they refuse a
non-loopback Origin and any body that is not application/json (CSRF: a foreign page can send a form POST to
127.0.0.1 without a CORS preflight, but it cannot make it JSON or hide its
Origin). That matters most once phase B adds endpoints that inject game input.
"""
from __future__ import annotations

import asyncio
import collections
import json
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

from scfm.auto_route import AutoRoute
from scfm.cargo import CargoUnavailable
from scfm.dev.mode import DevMode, DevUnavailable
from scfm.display.control import ControlUnavailable, XeneonControl
from scfm.haul_route import RouteUnavailable, UexDistances, uex_enabled
from scfm.mission import MissionUnavailable
from scfm.mission_route import MissionRoute
from scfm.price_reader import PriceReader
from scfm.ship_art import SLUGS
from scfm.telemetry.actions import ActionUnavailable
from scfm.trade.cargo import TradeCargo
from scfm.trade.loop_service import AutoLoops, trade_ops
from scfm.trade.service import AutoTrade
from scfm.uex_setting import UexSetting
from scfm.update_check import UpdateCheck

STATIC = Path(__file__).parent / "static"
PAGE_NAMES = {"cockpit"}            # what /api/events?page= may name
# Shortest time between two updates of a page. The game sends about 20 frames a second, and drawing
# each of them costs the computer the game runs on; a page always gets the latest state.
COCKPIT_GAP_S, PAGE_GAP_S = 0.1, 0.25
_LOOPBACK = {"127.0.0.1", "localhost", "[::1]"}
_LOOPBACK_NAMES = {"127.0.0.1", "localhost", "::1"}   # urlsplit strips the brackets


class StatusHub:
    """The app's current status, and its subscribers. Use from the loop thread."""

    def __init__(self) -> None:
        self._state: dict = {}
        self._subs: set[asyncio.Queue] = set()
        self.pages: collections.Counter[str] = collections.Counter()    # open pages, by name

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


async def _json_body(request: web.Request, wired: bool) -> dict:
    """The CSRF guard shared by every write endpoint: loopback Origin (when sent),
    application/json, a wired callback, then a JSON object body. The Host check
    is the app-wide middleware."""
    origin = request.headers.get("Origin")
    if origin is not None and not _origin_is_loopback(origin, request):
        raise web.HTTPForbidden(text="cross-origin request refused")
    if request.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType(text="send application/json")
    if not wired:
        raise web.HTTPNotFound()
    try:
        body = await request.json()
    except ValueError:
        raise web.HTTPBadRequest(text="body is not JSON") from None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected a JSON object")
    return body


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


log = logging.getLogger(__name__)

_SERVICES_RETRY_S = 60


async def _watch_location_services(hub: StatusHub, distances: UexDistances) -> None:
    """Publish `location_services` for wherever the player is, asking only when the place
    changes (or a minute after a failure). Any failure publishes None."""
    queue = hub.subscribe()
    hub.publish(location_services=None)
    asked: tuple = ()
    retry_at = None
    try:
        while True:
            try:
                snap = await asyncio.wait_for(queue.get(), _SERVICES_RETRY_S)
            except TimeoutError:
                snap = hub.snapshot()
            cockpit = snap.get("cockpit") or {}
            live = snap.get("link") == "live" and cockpit.get("status") == "live"
            place = tuple((cockpit.get("values") or {}).get("location_hierarchy") or ()) if live else ()
            place = place if uex_enabled(snap) else ()
            if place == asked and (retry_at is None or time.monotonic() < retry_at):
                continue
            asked, retry_at = place, None
            if hub.snapshot().get("location_services") is not None:
                hub.publish(location_services=None)     # never show the previous place's
            if not place:
                continue
            try:
                services = await distances.location_services(snap)
            except Exception as error:  # noqa: BLE001 - optional icons must not cost anything else
                log.debug("location services unavailable: %s", error)
                retry_at = time.monotonic() + _SERVICES_RETRY_S
                continue
            if services is not None:
                hub.publish(location_services=services)
    finally:
        hub.unsubscribe(queue)


def make_app(hub: StatusHub, on_page: Callable[[str], None] | None = None,
             on_identify: Callable[[str, int], None] | None = None,
             on_ledmap: Callable[[str, str, int | None], None] | None = None,
             on_passphrase: Callable[[str], None] | None = None,
             on_action: Callable[[str], Awaitable[str]] | None = None,
             on_check: Callable[[], int | None] | None = None,
             on_cargo: Callable[[str, object], Awaitable[dict]] | None = None,
             on_mission: Callable[[str | None], Awaitable[dict]] | None = None,
             on_missions_reset: Callable[[], Awaitable[dict]] | None = None,
             on_missions_clear: Callable[[str | None], Awaitable[dict]] | None = None,
             distances: UexDistances | None = None,
             on_trade: Callable[[object, object], Awaitable[dict]] | None = None,
             on_uex: Callable[[bool], Awaitable[dict]] | None = None,
             dev: DevMode | None = None,
             xeneon: XeneonControl | None = None,
             update: UpdateCheck | None = None,
             price_reader: PriceReader | None = None,
             on_base: Callable[[str], dict | None] | None = None) -> web.Application:
    haul_distances = distances or UexDistances()

    async def page(_request):
        return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    async def cockpit(_request):
        return web.FileResponse(STATIC / "cockpit.html", headers={"Cache-Control": "no-cache"})

    async def quiet(_request):
        return web.FileResponse(STATIC / "quiet.js", headers={"Content-Type": "text/javascript",
                                                              "Cache-Control": "no-cache"})

    async def ship_art(request):
        slug = request.match_info["slug"]
        if slug not in SLUGS:                        # never a path built from unchecked input
            raise web.HTTPNotFound()
        return web.FileResponse(STATIC / "ships" / f"{slug}.svg",
                                headers={"Content-Type": "image/svg+xml"})

    async def base(request):
        """The layout of the ground base `name`, for the 3D view (snap.quantum.base)."""
        found = on_base(request.query.get("name", "")) if on_base is not None else None
        if found is None:
            raise web.HTTPNotFound()
        return web.json_response(found, headers={"Cache-Control": "no-cache"})

    async def ship_model(request):
        slug = request.match_info["slug"]
        path = STATIC / "ships3d" / f"{slug}.glb"
        if slug not in SLUGS or not path.is_file():   # no model: the page draws the outline
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Content-Type": "model/gltf-binary"})

    async def status(_request):
        return web.json_response(hub.snapshot())

    async def events(request):
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream",
                                           "Cache-Control": "no-cache"})
        await resp.prepare(request)
        q = hub.subscribe()
        name = request.query.get("page")
        known = name in PAGE_NAMES
        if known:
            hub.pages[name] += 1
        try:
            while True:
                snap = await q.get()
                await resp.write(f"data: {json.dumps(snap)}\n\n".encode())
                await asyncio.sleep(COCKPIT_GAP_S if known else PAGE_GAP_S)     # the queue keeps the latest only
        except (ConnectionResetError, asyncio.CancelledError):
            pass
        finally:
            hub.unsubscribe(q)
            if known:
                hub.pages[name] -= 1
        return resp

    async def set_page(request):
        body = await _json_body(request, on_page is not None)
        page_name = body.get("page")
        try:
            if not isinstance(page_name, str):
                raise ValueError('expected {"page": "<name>"}')
            on_page(page_name)
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        return web.json_response({"page": page_name})

    async def identify(request):
        body = await _json_body(request, on_identify is not None)
        device, led, channel = body.get("device"), body.get("led"), body.get("channel", 1)
        try:
            if not isinstance(device, str) or not _is_int(led) or not _is_int(channel):
                raise ValueError('expected {"device": "<key>", "led": <int>, "channel": 1|2}')
            on_identify(device, led, channel=channel)
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        return web.json_response({"device": device, "led": led})

    async def set_ledmap(request):
        body = await _json_body(request, on_ledmap is not None)
        device, slot = body.get("device"), body.get("slot")
        try:
            if (not isinstance(device, str) or not isinstance(slot, str) or "id" not in body
                    or not (body["id"] is None or _is_int(body["id"]))):
                raise ValueError('expected {"device": "<key>", "slot": "<name>", "id": <int|null>}')
            on_ledmap(device, slot, body["id"])
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        return web.json_response({"device": device, "slot": slot, "id": body["id"]})

    async def set_passphrase(request):
        body = await _json_body(request, on_passphrase is not None)
        try:
            value = body.get("passphrase")
            if not isinstance(value, str):
                raise ValueError("expected a passphrase string")
            on_passphrase(value)
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        return web.json_response({"configured": True})

    async def trigger_action(request):
        body = await _json_body(request, on_action is not None)
        name = body.get("action")
        if not isinstance(name, str):
            raise web.HTTPBadRequest(text='expected {"action": "<name>"}')
        try:
            result = await on_action(name)
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        except ActionUnavailable as e:
            raise web.HTTPConflict(text=str(e)) from None
        return web.json_response({"result": result})

    async def cargo(request):
        body = await _json_body(request, on_cargo is not None)
        op = body.get("op")
        if not isinstance(op, str):
            raise web.HTTPBadRequest(text='expected {"op": "<name>", "scu": <number>}')
        try:
            result = await on_cargo(op, body.get("scu"))
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        except CargoUnavailable as e:
            raise web.HTTPConflict(text=str(e)) from None
        return web.json_response(result)

    async def mission(request):
        body = await _json_body(request, on_mission is not None)
        if "type" not in body or not (body["type"] is None or isinstance(body["type"], str)):
            raise web.HTTPBadRequest(text='expected {"type": "<mission type>" | null}')
        try:
            result = await on_mission(body["type"])
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        except MissionUnavailable as e:
            raise web.HTTPConflict(text=str(e)) from None
        return web.json_response(result)

    async def missions_reset(request):
        await _json_body(request, on_missions_reset is not None)
        return web.json_response(await on_missions_reset())

    async def missions_clear(request):
        body = await _json_body(request, on_missions_clear is not None)
        if "id" not in body or not (body["id"] is None or isinstance(body["id"], str)):
            raise web.HTTPBadRequest(text='expected {"id": "<mission id>" | null}')
        return web.json_response(await on_missions_clear(body["id"]))

    async def trade(request):
        body = await _json_body(request, on_trade is not None)
        try:
            result = await on_trade(body.get("op"), body.get("value"))
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        return web.json_response(result)

    async def uex(request):
        body = await _json_body(request, on_uex is not None)
        if not isinstance(body.get("enabled"), bool):
            raise web.HTTPBadRequest(text='expected {"enabled": true|false}')
        return web.json_response(await on_uex(body["enabled"]))

    async def xeneon_control(request):
        body = await _json_body(request, xeneon is not None)
        try:
            return web.json_response(await xeneon.op(body.get("op"), body.get("value")))
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None
        except ControlUnavailable as e:
            raise web.HTTPConflict(text=str(e)) from None

    async def update_op(request):
        body = await _json_body(request, update is not None)
        try:
            return web.json_response(await update.op(body.get("op"), body.get("value")))
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None

    async def price_reader_op(request):
        body = await _json_body(request, price_reader is not None)
        try:
            return web.json_response(await price_reader.op(body.get("op"), body.get("value")))
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e)) from None

    async def dev_mode(request):
        body = await _json_body(request, dev is not None)
        if not isinstance(body.get("enabled"), bool):
            raise web.HTTPBadRequest(text='expected {"enabled": true|false}')
        try:
            return web.json_response(await dev.set(body["enabled"]))
        except DevUnavailable as e:
            raise web.HTTPConflict(text=str(e)) from None

    async def dev_connection(request):
        await _json_body(request, dev is not None)
        try:
            return web.json_response(await dev.connection(), headers={"Cache-Control": "no-store"})
        except DevUnavailable as e:
            raise web.HTTPConflict(text=str(e)) from None

    async def haul_route(request):
        if await _json_body(request, True):
            raise web.HTTPBadRequest(text="expected an empty JSON object")
        try:
            result = await haul_distances.plan(hub.snapshot())
        except RouteUnavailable as e:
            raise web.HTTPConflict(text=str(e)) from None
        return web.json_response(result)

    async def check(request):
        await _json_body(request, on_check is not None)
        return web.json_response({"request": on_check()}, status=202)

    app = web.Application(middlewares=[_loopback_only])
    app.add_routes([web.get("/", page), web.get("/cockpit", cockpit),
                    web.get("/static/quiet.js", quiet),
                    web.get("/static/ships/{slug}.svg", ship_art),
                    web.get("/static/ships3d/{slug}.glb", ship_model),
                    web.get("/api/base", base),
                    web.get("/api/status", status),
                    web.get("/api/events", events), web.post("/api/page", set_page),
                    web.post("/api/identify", identify), web.post("/api/ledmap", set_ledmap),
                    web.post("/api/telemetry/passphrase", set_passphrase),
                    web.post("/api/action", trigger_action),
                    web.post("/api/cargo", cargo), web.post("/api/mission", mission),
                    web.post("/api/missions/reset", missions_reset),
                    web.post("/api/missions/clear", missions_clear),
                    web.post("/api/haul/route", haul_route),
                    web.post("/api/trade", trade), web.post("/api/uex", uex),
                    web.post("/api/xeneon", xeneon_control),
                    web.post("/api/update", update_op),
                    web.post("/api/price_reader", price_reader_op),
                    web.post("/api/dev", dev_mode), web.post("/api/dev/connection", dev_connection),
                    web.post("/api/check", check)])
    return app


async def serve(hub: StatusHub, port: int = 0,
                on_page: Callable[[str], None] | None = None,
                on_identify: Callable[[str, int], None] | None = None,
                on_ledmap: Callable[[str, str, int | None], None] | None = None,
                on_passphrase: Callable[[str], None] | None = None,
                on_action: Callable[[str], Awaitable[str]] | None = None,
                on_check: Callable[[], int | None] | None = None,
                on_cargo: Callable[[str, object], Awaitable[dict]] | None = None,
                on_mission: Callable[[str | None], Awaitable[dict]] | None = None,
                on_missions_reset: Callable[[], Awaitable[dict]] | None = None,
                on_missions_clear: Callable[[str | None], Awaitable[dict]] | None = None,
                trade_path: Path | None = None,
                trade_log=None,
                uex_path: Path | None = None,
                dev: DevMode | None = None,
                xeneon: XeneonControl | None = None,
                update: UpdateCheck | None = None,
                price_reader: PriceReader | None = None,
                on_base: Callable[[str], dict | None] | None = None
                ) -> tuple[web.AppRunner, int]:
    """Start on 127.0.0.1; port 0 picks a free one. Returns (runner, port)."""
    distances = UexDistances()
    setting = UexSetting(hub, distances, uex_path)
    await setting.load()                    # before anything can ask UEX
    if price_reader is not None:
        price_reader.attach(distances)
        distances.read_prices = price_reader        # before the services ask for prices
        await price_reader.load()
    trade = AutoTrade(hub, distances, trade_path)
    def beside(name: str) -> Path | None:
        return None if trade_path is None else trade_path.with_name(name)

    trade_cargo = TradeCargo(hub, distances, beside("trade_cargo.json"))
    trade_loops = AutoLoops(hub, distances, beside("trade_loop.json"), cargo=trade_cargo)
    if trade_log is not None:
        trade_log.attach(trade_cargo)
    app = make_app(hub, on_page, on_identify, on_ledmap, on_passphrase, on_action,
                   on_check, on_cargo, on_mission, on_missions_reset, on_missions_clear, distances,
                   trade_ops(trade, trade_loops, trade_cargo), setting.set, dev, xeneon, update, price_reader, on_base)

    async def uex_watchers(_app):
        # here, not in make_app: only the running app may contact UEX on its own
        tasks = [asyncio.create_task(_watch_location_services(hub, distances)),
                 asyncio.create_task(AutoRoute(hub, distances.plan).run()),
                 asyncio.create_task(MissionRoute(hub, distances).run()),
                 asyncio.create_task(trade.run()),
                 asyncio.create_task(trade_loops.run()),
                 asyncio.create_task(trade_cargo.run())]
        if price_reader is not None:
            tasks.append(asyncio.create_task(price_reader.run()))
        yield
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    app.cleanup_ctx.append(uex_watchers)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    return runner, site._server.sockets[0].getsockname()[1]
