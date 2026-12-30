"""The debug port: its own app and listener, read only (design doc §11.1).

GET routes only, and no callback that could press a key or change a setting is given to it.
Every request needs a private or loopback peer, no Origin header (no browser page may use
it) and the bearer token. Plain HTTP, as Node's inspector is: the data is redacted. `game/…` reads
the game's archive (public game data, no player in it) by entry name, one request at a time."""
from __future__ import annotations

import asyncio
import datetime as dt
import hmac
import importlib.metadata
import ipaddress
import json
import logging
import os
import platform
import stat
import time
from collections.abc import Callable
from pathlib import Path

from aiohttp import web

from scfm.dev.tap import KINDS, RINGS, DevTap
from scfm.dev.token import read_token
from scfm.gamedata import archive
from scfm.gamedata.files import GameFiles, NoGame
from scfm.telemetry.session import NAME_RE, read_header, recordings

log = logging.getLogger(__name__)
PORT = 9242
MAX_STREAMS = 4
MAX_LIMIT = 10_000
MAX_GREP = 200
MIN_FIND = 3                # characters of a file name to look for
MAX_FOUND = 1000
MAX_READERS = 8             # computers remembered, the latest ones
KEEPALIVE = 5.0             # s of silence before a stream comment (finds a gone client)
# called with the bound port once known (port 0)
ON_BOUND = web.AppKey("on_bound", Callable)
ADDRESS = web.RequestKey("address", str)


def allowed_peer(host: str | None) -> bool:
    """Loopback or private network addresses only."""
    try:
        ip = ipaddress.ip_address((host or "").split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_private


def app_version() -> str:
    try:
        return importlib.metadata.version("sc-flight-manager")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _bad(text: str):
    raise web.HTTPBadRequest(text=text)


def _query(request, default_kinds) -> tuple[set[str], str]:
    raw = request.query.get("kind")
    kinds = set(raw.split(",")) if raw else set(default_kinds)
    if not kinds <= set(KINDS):
        _bad(f"kind must be among {', '.join(KINDS)}")
    grep = request.query.get("grep", "")
    if len(grep) > MAX_GREP:
        _bad("grep is too long")
    return kinds, grep


def _listing(directory: Path) -> list[dict]:
    out = []
    for path in recordings(directory):
        try:
            st = path.lstat()
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            out.append(_entry(path, st))
    return out


def _entry(path: Path, st: os.stat_result) -> dict:
    return {"name": path.name, "size": st.st_size,
            "date": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).isoformat(timespec="seconds")}


def _inspect(path: Path) -> int:
    """The size to send. Raises the HTTP refusal. Blocking."""
    try:
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode):        # a link could point anywhere
            raise web.HTTPNotFound()
    except OSError:
        raise web.HTTPNotFound() from None
    try:
        header = read_header(path)
    except Exception:  # noqa: BLE001 - unreadable: not something to hand out
        header = None
    if not header or header.get("redacted") is not True:
        raise web.HTTPForbidden(text="recorded before redaction existed: not served")
    return st.st_size


def make_dev_app(tap: DevTap, hub, token_file: Path, directory: Path, *, mode: str,
                 port: int = PORT, recording_dropped: Callable[[], int] = lambda: 0,
                 game: GameFiles | None = None,
                 peer_allowed: Callable[[str | None], bool] = allowed_peer) -> web.Application:
    directory, token_file = Path(directory), Path(token_file)
    started = time.monotonic()
    listening = port

    readers: dict[str, float] = {}      # address -> when it last read, for the SCFM window

    def publish() -> None:
        hub.publish(dev={"port": listening, "clients": len(tap.streams),
                         "readers": [{"address": a, "at": at} for a, at in readers.items()]})

    def seen(address: str) -> None:
        """This computer is reading; said again every KEEPALIVE at most."""
        now = time.time()
        if 0 <= now - readers.get(address, float("-inf")) < KEEPALIVE:
            return
        readers.pop(address, None)
        readers[address] = now          # the latest is last
        while len(readers) > MAX_READERS:
            del readers[next(iter(readers))]
        publish()

    async def token_is(sent: str) -> bool:
        token = await asyncio.to_thread(read_token, token_file)
        return token is not None and hmac.compare_digest(
            sent.encode("utf-8", "surrogateescape"), f"Bearer {token}".encode())

    @web.middleware
    async def guard(request, handler):
        peer = request.transport.get_extra_info("peername") if request.transport else None
        if not peer_allowed(peer[0] if peer else None):
            raise web.HTTPForbidden(text="local network only")
        if "Origin" in request.headers:
            raise web.HTTPForbidden(text="not for web pages")
        if not await token_is(request.headers.get("Authorization", "")):
            raise web.HTTPUnauthorized(text="send Authorization: Bearer <token>")
        request[ADDRESS] = peer[0].removeprefix("::ffff:") if peer else "unknown"
        seen(request[ADDRESS])
        return await handler(request)

    async def info(_request):
        snap = hub.snapshot()
        schema = snap.get("schema") or {}
        return web.json_response(tap.redactor.tree({
            "app_version": app_version(), "os": platform.platform(), "mode": mode,
            "link": snap.get("link"), "uptime_s": int(time.monotonic() - started),
            "game": {k: schema.get(k) for k in ("version", "channel", "fingerprint")},
            "recording": snap.get("recording"),
            "drops": {"recording": recording_dropped(), "streams": tap.dropped}}))

    async def snapshot(_request):
        return web.json_response(tap.redactor.snapshot(hub.snapshot()))

    async def schema(_request):
        status = hub.snapshot().get("schema") or {}
        out = {"checks": status.get("checks", [])}
        if "error" in status:
            out["error"] = status["error"]
        return web.json_response(tap.redactor.tree(out))

    async def actions(_request):
        return web.json_response({"status": tap.actions_status, "actions": sorted(tap.actions)})

    async def recent(request):
        kinds, grep = _query(request, RINGS)
        try:
            limit = int(request.query.get("limit", "100"))
        except ValueError:
            _bad("limit must be a number")
        if not 1 <= limit <= MAX_LIMIT:
            _bad(f"limit must be 1..{MAX_LIMIT}")
        items = [item for kind in RINGS if kind in kinds for item in tap.ring(kind)]
        if "state" in kinds:
            items.append(("state", time.time(), hub.snapshot()))
        found = await asyncio.to_thread(tap.recent, items, grep, limit)
        return web.json_response({"items": found})

    async def perf(request):
        try:
            limit = int(request.query.get("limit", "30"))
        except ValueError:
            _bad("limit must be a number")
        if not 1 <= limit <= MAX_LIMIT:
            _bad(f"limit must be 1..{MAX_LIMIT}")
        return web.json_response({"samples": tap.perf.last(limit)})

    async def forward_state(sub) -> None:
        queue = hub.subscribe()
        try:
            while True:
                snap = await queue.get()
                tap.offer(sub, ("state", time.time(), snap))
        finally:
            hub.unsubscribe(queue)

    async def stream(request):
        kinds, grep = _query(request, KINDS)
        hz = None
        if "hz" in request.query:
            try:
                hz = float(request.query["hz"])
            except ValueError:
                _bad("hz must be a number")
            if not 0 < hz <= 1000:
                _bad("hz must be above 0 and at most 1000")
        if len(tap.streams) >= MAX_STREAMS:
            raise web.HTTPTooManyRequests(text=f"at most {MAX_STREAMS} streams")
        sub = tap.subscribe(kinds, hz)
        states = None
        try:
            resp = web.StreamResponse(headers={"Content-Type": "text/event-stream",
                                               "Cache-Control": "no-cache"})
            await resp.prepare(request)
            publish()
            if "state" in kinds:
                states = asyncio.create_task(forward_state(sub))
            checked = written = time.monotonic()
            while True:
                try:
                    item = await asyncio.wait_for(sub.queue.get(), 0.5)
                except TimeoutError:
                    item = False
                if item is None or request.transport is None or request.transport.is_closing():
                    break
                now = time.monotonic()
                if now - checked >= KEEPALIVE:          # a revoked token ends the stream
                    checked = now
                    if not await token_is(request.headers.get("Authorization", "")):
                        break
                    seen(request[ADDRESS])
                if item:
                    record = tap.record(item)
                    if tap.matches(record, grep):
                        await resp.write(f"data: {json.dumps(record)}\n\n".encode())
                        written = now
                elif now - written >= KEEPALIVE:
                    await resp.write(b": keepalive\n\n")
                    written = now
        except (ConnectionResetError, asyncio.CancelledError):
            pass
        finally:
            if states is not None:
                states.cancel()
            tap.unsubscribe(sub)
            publish()
        return resp

    async def listing(_request):
        return web.json_response({"files": await asyncio.to_thread(_listing, directory)})

    async def download(request):
        name = request.match_info["name"]
        if not NAME_RE.fullmatch(name):              # never a path built from unchecked input
            raise web.HTTPNotFound()
        path = directory / name
        return await send(request, path, await asyncio.to_thread(_inspect, path))

    async def send(request, path: Path, left: int):
        fh = await asyncio.to_thread(open, path, "rb")
        try:
            resp = web.StreamResponse(headers={"Content-Type": "application/octet-stream"})
            resp.content_length = left
            await resp.prepare(request)
            while left:
                chunk = await asyncio.to_thread(fh.read, min(left, 1 << 20))
                if not chunk:
                    break
                left -= len(chunk)
                await resp.write(chunk)
                seen(request[ADDRESS])
            return resp
        finally:
            fh.close()

    one_at_a_time = asyncio.Lock()          # each reads hundreds of MB from the game's disk

    async def ask_game(what, *args):
        if game is None:
            raise web.HTTPNotFound(text="no game files here")
        try:
            return await asyncio.to_thread(what, *args)
        except NoGame:
            raise web.HTTPNotFound(text="the game was not found: start it once") from None
        except archive.Missing:
            raise web.HTTPNotFound(text="no such file in the game's archive") from None
        except archive.Encrypted:
            raise web.HTTPForbidden(text="encrypted in the game's archive: not read") from None
        except archive.ArchiveError as e:
            raise web.HTTPInternalServerError(text=f"the archive could not be read: {e}") from None

    async def game_bases(_request):
        async with one_at_a_time:
            return web.json_response(await ask_game(GameFiles.bases, game))

    async def game_files(request):
        find = request.query.get("find", "")
        if not MIN_FIND <= len(find) <= MAX_GREP:
            _bad(f"find must be {MIN_FIND}..{MAX_GREP} characters")
        try:
            limit = int(request.query.get("limit", "100"))
        except ValueError:
            _bad("limit must be a number")
        if not 1 <= limit <= MAX_FOUND:
            _bad(f"limit must be 1..{MAX_FOUND}")
        async with one_at_a_time:
            return web.json_response({"files": await ask_game(GameFiles.search, game, find, limit)})

    async def game_file(request):
        name = request.query.get("name", "")
        if not 0 < len(name) <= 1000:
            _bad("name is missing or too long")
        async with one_at_a_time:
            pieces, job = iter(()) if game is None else game.stream(name), None

            def ask():
                nonlocal job                # a thread cannot be stopped: the last one is waited for below
                job = asyncio.ensure_future(ask_game(next, pieces, b""))
                return asyncio.shield(job)
            try:
                size, piece = await ask(), await ask()          # what can be refused is refused before the answer starts
                resp = web.StreamResponse(headers={"Content-Type": "application/octet-stream"})
                resp.content_length = size
                await resp.prepare(request)
                try:
                    while piece:
                        await resp.write(piece)
                        seen(request[ADDRESS])
                        piece = await ask()
                except web.HTTPException as error:      # too late for a refusal: a cut answer says it, at once
                    log.warning("a game file was cut short: %s", error.text)
                    if request.transport is not None:
                        request.transport.close()
                return resp
            finally:
                if job is not None:
                    await asyncio.wait({job})
                    job.cancelled() or job.exception()
                if game is not None:
                    await asyncio.to_thread(pieces.close)

    async def screenshots(_request):
        return web.json_response({"files": [_entry(path, st) for path, st in
                                            await ask_game(GameFiles.screenshots, game)]})

    async def screenshot(request):
        found = await ask_game(GameFiles.screenshot, game, request.query.get("name", ""))
        if found is None:
            raise web.HTTPNotFound(text="no such screenshot")
        return await send(request, *found)

    async def end_streams(_app):
        tap.close()

    app = web.Application(middlewares=[guard])
    routes = {"info": info, "snapshot": snapshot, "schema": schema, "actions": actions,
              "recent": recent, "stream": stream, "perf": perf, "recordings": listing,
              "recordings/{name}": download, "game/bases": game_bases, "game/files": game_files,
              "game/file": game_file, "screenshots": screenshots, "screenshot": screenshot}
    app.add_routes([web.get(f"/dev/{path}", handler, allow_head=False)
                    for path, handler in routes.items()])
    app.on_shutdown.append(end_streams)
    def on_bound(number: int) -> None:
        nonlocal listening
        listening = number
        publish()

    app[ON_BOUND] = on_bound
    publish()
    return app


async def serve_dev(tap: DevTap, hub, token_file: Path, directory: Path, *, mode: str,
                    port: int = PORT, host: str = "0.0.0.0",
                    recording_dropped: Callable[[], int] = lambda: 0,
                    game: GameFiles | None = None) -> tuple[web.AppRunner, int]:
    """Listen on the network (port 0 picks a free one). Returns (runner, port)."""
    app = make_dev_app(tap, hub, token_file, directory, mode=mode, port=port,
                       recording_dropped=recording_dropped, game=game)
    runner = web.AppRunner(app, access_log=None, handler_cancellation=True,
                           shutdown_timeout=2)      # a slow download must not hold the port
    await runner.setup()
    site = web.TCPSite(runner, host, port,
                       reuse_address=True if os.name == "posix" else None)
    try:
        await site.start()
    except OSError:
        await runner.cleanup()
        hub.publish(dev=None)
        raise
    bound = site._server.sockets[0].getsockname()[1]
    app[ON_BOUND](bound)
    return runner, bound
