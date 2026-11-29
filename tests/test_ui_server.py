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
