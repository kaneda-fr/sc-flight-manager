import asyncio
import json

from aiohttp.test_utils import TestClient, TestServer

from scfm.ui.server import StatusHub, make_app


def run(coro):
    return asyncio.run(coro)


async def client_for(hub):
    client = TestClient(TestServer(make_app(hub)))
    await client.start_server()
    return client


def test_status_endpoint_returns_the_current_snapshot():
    async def go():
        hub = StatusHub()
        hub.publish(schema={"version": "4.10.3"})
        c = await client_for(hub)
        try:
            r = await c.get("/api/status")
            return r.status, await r.json()
        finally:
            await c.close()
    status, body = run(go())
    assert status == 200 and body["schema"] == {"version": "4.10.3"}


def test_page_is_served():
    async def go():
        c = await client_for(StatusHub())
        try:
            r = await c.get("/")
            return r.status, await r.text()
        finally:
            await c.close()
    status, html = run(go())
    assert status == 200 and "SC Flight Manager" in html


def test_events_stream_sends_the_snapshot_then_each_update():
    async def go():
        hub = StatusHub()
        hub.publish(leds={})
        c = await client_for(hub)
        try:
            r = await c.get("/api/events")
            first = await r.content.readuntil(b"\n\n")
            hub.publish(leds={"10": "green"})
            second = await asyncio.wait_for(r.content.readuntil(b"\n\n"), 2)
            r.close()
            return first, second
        finally:
            await c.close()
    first, second = run(go())
    parse = lambda raw: json.loads(raw.decode().removeprefix("data: ").strip())
    assert parse(first)["leds"] == {} and parse(second)["leds"] == {"10": "green"}


def test_foreign_host_header_is_refused():
    async def go():
        c = await client_for(StatusHub())
        try:
            r = await c.get("/api/status", headers={"Host": "evil.example:80"})
            return r.status
        finally:
            await c.close()
    assert run(go()) == 403


def test_publish_merges_parts():
    hub = StatusHub()
    hub.publish(schema={"a": 1})
    hub.publish(devices=[])
    assert hub.snapshot() == {"schema": {"a": 1}, "devices": []}


# ---- POST /api/page ----

def post_page(body, *, headers=None, on_page=None, raw=None):
    seen = []

    async def go():
        c = TestClient(TestServer(make_app(StatusHub(), on_page or seen.append)))
        await c.start_server()
        try:
            hdrs = {"Content-Type": "application/json", **(headers or {})}
            hdrs = {k: v for k, v in hdrs.items() if v is not None}
            port = c.port
            hdrs = {k: v.replace("PORT", str(port)) for k, v in hdrs.items()}
            r = await c.post("/api/page", data=raw if raw is not None else json.dumps(body),
                             headers=hdrs)
            return r.status
        finally:
            await c.close()
    return run(go()), seen


def test_page_post_accepts_loopback_json():
    assert post_page({"page": "hauling"}) == (200, ["hauling"])


def test_page_post_accepts_loopback_origins():
    for origin in ("http://127.0.0.1:PORT", "http://localhost:PORT", "http://[::1]:PORT"):
        assert post_page({"page": "combat"}, headers={"Origin": origin})[0] == 200, origin


def test_page_post_rejects_foreign_origin():
    for origin in ("http://evil.example", "https://127.0.0.1:PORT", "null",
                   "http://127.0.0.1:1", "http://127.0.0.1.evil.example:PORT"):
        status, seen = post_page({"page": "combat"}, headers={"Origin": origin})
        assert status == 403 and seen == [], origin


def test_page_post_rejects_non_json_content_type():
    for ctype in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
        status, seen = post_page(None, headers={"Content-Type": ctype}, raw='{"page": "combat"}')
        assert status == 415 and seen == [], ctype


def test_page_post_unknown_page_is_400():
    def refuse(page):
        raise ValueError("unknown page")
    assert post_page({"page": "fishing"}, on_page=refuse)[0] == 400


def test_page_post_malformed_body_is_400():
    assert post_page(None, raw="{not json")[0] == 400
    assert post_page({"nope": 1})[0] == 400
    assert post_page({"page": 3})[0] == 400
    assert post_page(["combat"])[0] == 400


def test_page_post_keeps_the_host_check():
    async def go():
        c = await client_for(StatusHub())
        try:
            r = await c.post("/api/page", data='{"page": "combat"}',
                             headers={"Host": "evil.example:80", "Content-Type": "application/json"})
            return r.status
        finally:
            await c.close()
    assert run(go()) == 403
