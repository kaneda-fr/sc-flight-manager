"""Dev mode D2: the debug port. Handles, tokens and addresses are invented."""
import asyncio
import datetime as dt
import gzip
import json
import logging
import os
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from gamelog_fixtures import M1, accepted
from phase_a_schema import make_pool
from scfm.core import Core
from scfm.dev.server import allowed_peer, make_dev_app
from scfm.dev.tap import DevTap, TapHandler
from scfm.dev.token import load_or_create_token, read_token
from scfm.schema.pool import message_class
from scfm.telemetry.redact import Redactor
from scfm.telemetry.session import SessionWriter
from scfm.ui.server import StatusHub

POOL = make_pool()
Resp = message_class(POOL, "sc.game.telemetry.v1.TelemetryStreamResponse")
T0 = dt.datetime(2026, 12, 23, 9, 0, 0, tzinfo=dt.timezone.utc)
H = "Zed_Quillfeather"
ROUTES = ("/dev/info", "/dev/snapshot", "/dev/schema", "/dev/actions", "/dev/recent",
          "/dev/stream", "/dev/perf", "/dev/recordings", "/dev/recordings/20261223-090000.jsonl.gz")


def frame(i=1, name=H):
    m = Resp()
    m.header.sequence = i
    m.actor.state.player_name = name
    return m


class Env:
    def __init__(self, tmp_path, **kw):
        self.hub = StatusHub()
        self.tap = DevTap(Redactor())
        self.token_file = tmp_path / "dev-token"
        self.token = load_or_create_token(self.token_file)
        self.dir = tmp_path / "recordings"
        self.dir.mkdir(exist_ok=True)
        self.app = make_dev_app(self.tap, self.hub, self.token_file, self.dir,
                                mode="mock", port=9242, **kw)

    @property
    def auth(self):
        return {"Authorization": f"Bearer {self.token}"}


def serve(tmp_path, body, **kw):
    async def go():
        env = Env(tmp_path, **kw)
        env.client = TestClient(TestServer(env.app))
        await env.client.start_server()
        try:
            return await body(env)
        finally:
            env.tap.close()
            await env.client.close()
    return asyncio.run(go())


async def get_json(env, url):
    r = await env.client.get(url, headers=env.auth)
    assert r.status == 200, (url, r.status, await r.text())
    return await r.json()


async def event(response):
    while True:
        raw = await asyncio.wait_for(response.content.readuntil(b"\n\n"), 3)
        if raw.startswith(b"data: "):
            return json.loads(raw[6:])


# ---- access ----

@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"},
                                     {"Authorization": "Basic abc"},
                                     {"Authorization": "Bearer é"}])
def test_no_or_wrong_token_is_refused_on_every_route(tmp_path, headers):
    async def body(env):
        return [(await env.client.get(u, headers=headers)).status for u in ROUTES]
    assert serve(tmp_path, body) == [401] * len(ROUTES)


def test_token_in_the_url_is_not_accepted(tmp_path):
    async def body(env):
        return [(await env.client.get(f"/dev/info?{k}={env.token}")).status
                for k in ("token", "access_token", "authorization")]
    assert serve(tmp_path, body) == [401, 401, 401]


def test_any_origin_header_is_refused(tmp_path):
    async def body(env):
        own = f"http://127.0.0.1:{env.client.port}"
        return [(await env.client.get("/dev/info", headers={**env.auth, "Origin": o})).status
                for o in (own, "http://localhost", "null", "")]
    assert serve(tmp_path, body) == [403] * 4


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "192.168.1.20", "10.0.0.4", "172.16.9.9",
                                  "fe80::1%en0", "fd00::2", "::ffff:192.168.1.20"])
def test_private_and_loopback_peers_are_allowed(host):
    assert allowed_peer(host)


@pytest.mark.parametrize("host", ["8.8.8.8", "172.32.0.1", "2606:4700::1111", "::ffff:8.8.8.8",
                                  "", None, "example.com"])
def test_other_peers_are_refused(host):
    assert not allowed_peer(host)


def test_a_refused_peer_gets_403_even_with_the_token(tmp_path):
    async def body(env):
        return (await env.client.get("/dev/info", headers=env.auth)).status
    assert serve(tmp_path, body, peer_allowed=lambda host: False) == 403


def test_nothing_but_get(tmp_path):
    async def body(env):
        out = []
        for url in ROUTES:
            for method in ("post", "put", "delete", "patch", "head"):
                r = await getattr(env.client, method)(url, headers=env.auth)
                out.append(r.status)
        return out
    assert set(serve(tmp_path, body)) == {405}
    routes = {r.method for r in Env(tmp_path).app.router.routes()}
    assert routes == {"GET"}


def test_deleting_the_token_file_revokes_it(tmp_path):
    async def body(env):
        env.token_file.unlink()
        return (await env.client.get("/dev/info", headers=env.auth)).status
    assert serve(tmp_path, body) == 401


def test_token_file_is_created_once_owner_only(tmp_path):
    path = tmp_path / "c" / "dev-token"
    token = load_or_create_token(path)
    assert len(token) >= 32 and load_or_create_token(path) == token == read_token(path)
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    path.unlink()
    assert read_token(path) is None and load_or_create_token(path) != token


# ---- routes ----

def test_info(tmp_path):
    async def body(env):
        env.hub.publish(link="live", recording={"state": "off", "file": None, "bytes": None},
                        schema={"version": "5.0", "channel": "LIVE", "fingerprint": "abc"})
        return await get_json(env, "/dev/info")
    info = serve(tmp_path, body, recording_dropped=lambda: 3)
    assert info["mode"] == "mock" and info["link"] == "live"
    assert info["game"] == {"version": "5.0", "channel": "LIVE", "fingerprint": "abc"}
    assert info["drops"] == {"recording": 3, "streams": 0}
    assert info["recording"]["state"] == "off" and info["uptime_s"] >= 0
    assert info["app_version"] and info["os"]


def test_schema_and_actions(tmp_path):
    async def body(env):
        env.hub.publish(schema={"checks": [{"name": "A.b", "ok": False, "reason": "gone"}]},
                        actions={"status": "ok", "available": ["v_lights"]})
        env.tap.actions_listed("ok", {"v_lights", "v_eject"})
        return await get_json(env, "/dev/schema"), await get_json(env, "/dev/actions")
    schema, actions = serve(tmp_path, body)
    assert schema["checks"] == [{"name": "A.b", "ok": False, "reason": "gone"}]
    assert actions == {"status": "ok", "actions": ["v_eject", "v_lights"]}


def test_recent_kinds_grep_and_limit(tmp_path):
    async def body(env):
        for i in range(1, 6):
            env.tap.frame(frame(i))
        env.tap.gamelog(["Alpha line", "beta line", "a.*b"])
        env.tap.app_record(1.0, "WARNING", "scfm.x", "careful now")
        return (await get_json(env, "/dev/recent?kind=frame&limit=2"),
                await get_json(env, "/dev/recent?kind=gamelog&grep=ALPHA"),
                await get_json(env, "/dev/recent?kind=gamelog&grep=a.*b"),
                await get_json(env, "/dev/recent?kind=app,gamelog&grep=care"),
                await get_json(env, "/dev/recent?limit=100"))
    frames, alpha, literal, app, everything = serve(tmp_path, body)
    assert [r["frame"]["header"]["sequence"] for r in frames["items"]] == ["4", "5"]
    assert [r["gamelog"] for r in alpha["items"]] == ["Alpha line"]
    assert [r["gamelog"] for r in literal["items"]] == ["a.*b"]
    assert [r["message"] for r in app["items"]] == ["careful now"]
    assert len(everything["items"]) == 9


@pytest.mark.parametrize("query", ["kind=nope", "limit=0", "limit=x", "limit=1000000"])
def test_recent_refuses_bad_parameters(tmp_path, query):
    async def body(env):
        return (await env.client.get(f"/dev/recent?{query}", headers=env.auth)).status
    assert serve(tmp_path, body) == 400


def test_recent_keeps_the_order_of_items_with_the_same_time():
    tap = DevTap(Redactor(), clock=lambda: 5.0)          # Windows' clock moves in steps of about 15 ms
    tap.gamelog(["first", "second", "third"])
    assert [r["gamelog"] for r in tap.recent(tap.ring("gamelog"), "", 2)] == ["second", "third"]


def test_rings_are_bounded():
    tap = DevTap(Redactor(), frames=3, lines=4, app=2)
    for i in range(10):
        tap.frame(frame(i))
        tap.gamelog([str(i)])
        tap.app_record(0.0, "INFO", "x", str(i))
    assert [len(tap.ring(k)) for k in ("frame", "gamelog", "app")] == [3, 4, 2]


def test_stream_sends_live_items_and_marks_dev_clients(tmp_path):
    async def body(env):
        r = await env.client.get("/dev/stream?kind=gamelog,frame,app&grep=go", headers=env.auth)
        await asyncio.sleep(0.05)
        during = env.hub.snapshot()["dev"]
        env.tap.gamelog(["nothing", "go now"])
        env.tap.frame(frame(7, name="Go_Person"))        # the handle must not match or appear
        env.tap.app_record(1.0, "INFO", "scfm", "going")
        got = [await event(r), await event(r)]
        r.close()
        for _ in range(300):
            if env.hub.snapshot()["dev"]["clients"] == 0:
                break
            await asyncio.sleep(0.01)
        return during, got, env.hub.snapshot()["dev"]
    during, got, after = serve(tmp_path, body)
    assert (during["port"], during["clients"], after["port"], after["clients"]) == (9242, 1, 9242, 0)
    assert got[0]["gamelog"] == "go now" and got[1]["message"] == "going"


def test_stream_of_state_and_frame_thinning(tmp_path):
    async def body(env):
        env.hub.publish(link="down")
        r = await env.client.get("/dev/stream?kind=state", headers=env.auth)
        first = await event(r)
        r.close()
        sub = env.tap.subscribe({"frame"}, hz=1.0)
        for i in range(50):
            env.tap.frame(frame(i))
        return first, sub.queue.qsize()
    first, queued = serve(tmp_path, body)
    assert first["kind"] == "state" and first["state"]["link"] == "down"
    assert queued == 1


def test_a_slow_client_loses_items_and_nothing_blocks():
    tap = DevTap(Redactor())

    async def go():
        sub = tap.subscribe({"gamelog"})
        tap.gamelog([str(i) for i in range(2000)])
        return sub.queue.qsize()

    assert asyncio.run(go()) == tap.QUEUE and tap.dropped == 2000 - tap.QUEUE


def test_at_most_four_streams(tmp_path):
    async def body(env):
        open_ = [await env.client.get("/dev/stream", headers=env.auth) for _ in range(5)]
        statuses = [r.status for r in open_]
        for r in open_:
            r.close()
        return statuses
    assert serve(tmp_path, body) == [200, 200, 200, 200, 429]


# ---- recordings ----

def record(path, redacted=True):
    if redacted:
        w = SessionWriter(path, POOL, T0)
        w.put(0.0, "frame", frame())
        w.close()
    else:                                            # as written before redaction existed
        with gzip.open(path, "wt") as fh:
            fh.write(json.dumps({"format": "scfm-recording", "version": 2, "schema": ""}) + "\n")
            fh.write(json.dumps({"t": 0, "gamelog": H}) + "\n")


def test_recordings_are_listed_and_downloaded(tmp_path):
    async def body(env):
        record(env.dir / "20261223-090000.jsonl.gz")
        record(env.dir / "20261223-090000-2.jsonl.gz")
        (env.dir / "notes.txt").write_text("x")
        listing = await get_json(env, "/dev/recordings")
        r = await env.client.get("/dev/recordings/20261223-090000.jsonl.gz", headers=env.auth)
        return listing, r.status, await r.read(), (env.dir / "20261223-090000.jsonl.gz").read_bytes()
    listing, status, got, want = serve(tmp_path, body)
    assert [f["name"] for f in listing["files"]] == ["20261223-090000.jsonl.gz",
                                                     "20261223-090000-2.jsonl.gz"]
    assert listing["files"][0]["size"] == len(want) and listing["files"][0]["date"]
    assert status == 200 and got == want and H.encode() not in gzip.decompress(got)


def test_a_recording_made_before_redaction_is_not_served(tmp_path):
    async def body(env):
        record(env.dir / "20260101-000000.jsonl.gz", redacted=False)
        return (await env.client.get("/dev/recordings/20260101-000000.jsonl.gz",
                                     headers=env.auth)).status
    assert serve(tmp_path, body) == 403


@pytest.mark.parametrize("name", [
    "..%2Fdev-token", "%2E%2E%2Fdev-token", "..%5Cdev-token", "%2Fetc%2Fpasswd", "..", "notes.txt",
    "dev-token", "20261223-090000.jsonl", "20261223-090000.jsonl.gz%00", "20261223-090000.jsonl.gz%0A",
    "x20261223-090000.jsonl.gz", "20261223-090000.jsonl.gz.bak", "%D9%A2%D9%A0261223-090000.jsonl.gz",
    "20261224-000000.jsonl.gz"])
def test_odd_names_and_traversal_find_nothing(tmp_path, name):
    async def body(env):
        record(env.dir / "20261223-090000.jsonl.gz")
        (env.dir / "notes.txt").write_text("secret")
        r = await env.client.get(URL(f"/dev/recordings/{name}", encoded=True), headers=env.auth)
        return r.status, await r.text()
    from yarl import URL
    status, text = serve(tmp_path, body)
    assert status == 404 and "secret" not in text


def test_a_symlink_named_like_a_recording_is_not_followed(tmp_path):
    async def body(env):
        record(tmp_path / "outside.jsonl.gz")
        (env.dir / "20261223-100000.jsonl.gz").symlink_to(tmp_path / "outside.jsonl.gz")
        r = await env.client.get("/dev/recordings/20261223-100000.jsonl.gz", headers=env.auth)
        return r.status
    if os.name != "posix":
        pytest.skip("needs symlinks")
    assert serve(tmp_path, body) == 404


def test_perf_samples_newest_last_and_limited(tmp_path):
    async def body(env):
        for lag in (0.001, 0.002, 0.003):
            env.tap.perf.lag(lag)
            env.tap.perf.sample({}, 2.0)
        refused = (await env.client.get("/dev/perf?limit=0", headers=env.auth)).status
        return await get_json(env, "/dev/perf?limit=2"), refused
    answer, refused = serve(tmp_path, body)
    assert [s["scfm"]["lag_ms"] for s in answer["samples"]] == [2, 3] and refused == 400


# ---- nothing leaks ----

def test_handle_is_absent_from_every_route(tmp_path):
    async def body(env):
        env.hub.publish(cockpit={"status": "live", "values": {"player_name": H, "seat": "Pilot"},
                                 "availability": {"player_name": "known"}},
                        missions={"note": f"for {H}"})
        record(env.dir / "20261223-090000.jsonl.gz")
        env.tap.frame(frame())
        env.tap.gamelog([f"User Login Success - Handle[{H}]", f"{H} did a thing"])
        env.tap.app_record(1.0, "ERROR", "scfm", f"oops {H}")
        texts = []
        for url in ROUTES[:5] + ("/dev/recordings",):
            r = await env.client.get(url, headers=env.auth)
            texts.append((await r.text()))
        r = await env.client.get("/dev/stream?kind=state", headers=env.auth)
        texts.append(json.dumps(await event(r)))
        r.close()
        return texts, env.hub.snapshot()
    texts, live = serve(tmp_path, body)
    assert all(H not in t for t in texts)
    assert json.loads(texts[1])["cockpit"]["availability"]["player_name"] == "known"
    assert live["cockpit"]["values"]["player_name"] == H      # the pages' snapshot is untouched


def test_token_is_in_neither_the_snapshot_nor_the_app_log(tmp_path, caplog):
    async def body(env):
        handler = TapHandler(env.tap)
        logger = logging.getLogger()
        logger.addHandler(handler)
        try:
            with caplog.at_level(logging.DEBUG):
                await env.client.get("/dev/info", headers=env.auth)
                await env.client.get("/dev/info", headers={"Authorization": "Bearer nope"})
                await env.client.get(f"/dev/info?token={env.token}")
                logging.getLogger("scfm.test").warning("marker %s", 1)
        finally:
            logger.removeHandler(handler)
        info = await (await env.client.get("/dev/recent?kind=app&limit=500", headers=env.auth)).text()
        return env.token, json.dumps(env.hub.snapshot()), info
    token, snap, recent = serve(tmp_path, body)
    assert token not in snap and "marker 1" in recent
    assert token not in "".join(r.getMessage() for r in caplog.records
                                if r.name.startswith(("scfm", "aiohttp.server")))


# ---- Core feeds the tap ----

def test_core_feeds_frames_lines_and_actions_to_the_tap(tmp_path):
    root = tmp_path / "LIVE"
    (root / "Bin64").mkdir(parents=True)
    (root / "Game.log").write_text(f"noise\n{accepted(1, M1, 'Haul A')}\n")
    tap = DevTap(Redactor())

    class Actions:
        def set_passphrase(self, p):
            pass

        async def list_actions(self):
            return "ok", {"v_lights", "v_eject"}

    core = Core(StatusHub(), dev=tap, cargo_table={})
    core._exe = root / "Bin64" / "StarCitizen.exe"

    async def go():
        msg = frame()
        core.on_frame(msg)
        await core.poll_missions()
        core._actions = Actions()
        await core._list_actions(core._actions)
        await core.shutdown()
        return msg

    msg = asyncio.run(go())
    assert tap.ring("frame")[0][2] is msg          # kept as is: converted only on request
    assert [item[2] for item in tap.ring("gamelog")][0] == "noise" and len(tap.ring("gamelog")) == 2
    assert tap.actions == {"v_lights", "v_eject"}


def test_replayed_lines_reach_the_tap():
    tap = DevTap(Redactor())
    core = Core(StatusHub(), dev=tap, cargo_table={})
    core.replay_gamelog("any line at all")
    assert [item[2] for item in tap.ring("gamelog")] == ["any line at all"]


@pytest.mark.parametrize("page, mark", [("index.html", 'id="dev"'), ("cockpit.html", 'id="devmark"')])
def test_both_pages_show_a_dev_mark_of_readable_size(page, mark):
    html = (Path(__file__).parent.parent / "scfm" / "ui" / "static" / page).read_text(encoding="utf-8")
    [tag] = [line for line in html.splitlines() if mark in line]
    assert ">DEV<" in tag and "14px" in tag and "hidden" in tag
