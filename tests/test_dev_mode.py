"""Dev mode turned on and off while the app runs. Handles and tokens are invented."""
import asyncio
import ipaddress
import logging
import socket
import time
from pathlib import Path
from types import SimpleNamespace

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from phase_a_schema import make_pool
from scfm.core import Core
from scfm.dev.mode import DevMode, DevUnavailable, home_addresses, lan_addresses
from scfm.schema.pool import message_class
from scfm.telemetry.redact import Redactor
from scfm.ui.server import StatusHub, make_app

Resp = message_class(make_pool(), "sc.game.telemetry.v1.TelemetryStreamResponse")
PAGE = Path(__file__).parent.parent / "scfm" / "ui" / "static" / "index.html"


class Env:
    def __init__(self, tmp_path, port=0):
        self.hub = StatusHub()
        self.core = Core(self.hub, cargo_table={})
        self.token_file = tmp_path / "dev-token"
        self.dev = DevMode(self.hub, Redactor(), self.token_file, tmp_path / "recordings", mode="mock",
                           port=port, set_tap=self.core.set_dev, host="127.0.0.1",
                           addresses=lambda: ["192.168.1.20"])

    @property
    def port(self):
        return self.hub.snapshot()["dev"]["port"]

    async def get(self, client, route, token):
        async with client.get(f"http://127.0.0.1:{self.port}/dev/{route}",
                              headers={"Authorization": f"Bearer {token}"}) as r:
            return r.status, await r.json() if r.status == 200 else None


def run(tmp_path, body, **kw):
    async def go():
        env = Env(tmp_path, **kw)
        try:
            async with aiohttp.ClientSession() as client:
                return await body(env, client)
        finally:
            await env.dev.set(False)
    return asyncio.run(go())


def test_off_until_asked_then_the_port_answers_and_shows_what_arrives(tmp_path):
    async def body(env, client):
        assert env.hub.snapshot().get("dev") is None and not env.token_file.exists()
        assert await env.dev.set(True) == {"enabled": True}
        connection = await env.dev.connection()
        assert connection == {"addresses": ["192.168.1.20"], "port": env.port,
                              "token": env.token_file.read_text()}
        env.core.on_frame(Resp())
        env.core.replay_gamelog("a line")
        logging.getLogger("scfm.test").info("an app message")
        status, found = await env.get(client, "recent", connection["token"])
        assert status == 200 and {"frame", "gamelog", "app"} <= {i["kind"] for i in found["items"]}
        assert connection["token"] not in str(env.hub.snapshot())
    run(tmp_path, body)


def test_off_closes_the_port_ends_streams_and_stops_collecting(tmp_path):
    async def body(env, client):
        root, scfm = logging.getLogger(), logging.getLogger("scfm")
        before = scfm.level
        await env.dev.set(True)
        handlers, port = len(root.handlers), env.port
        token = (await env.dev.connection())["token"]
        stream = await client.get(f"http://127.0.0.1:{port}/dev/stream",
                                  headers={"Authorization": f"Bearer {token}"})
        assert stream.status == 200
        assert await asyncio.wait_for(env.dev.set(False), 10) == {"enabled": False}
        await asyncio.wait_for(stream.content.read(), 5)
        with pytest.raises(aiohttp.ClientConnectorError):
            await client.get(f"http://127.0.0.1:{port}/dev/info")
        assert env.hub.snapshot()["dev"] is None and env.core._dev is None
        assert len(root.handlers) == handlers - 1 and scfm.level == before
        with pytest.raises(DevUnavailable):
            await env.dev.connection()
    run(tmp_path, body)


def test_asking_twice_changes_nothing_and_it_can_be_turned_on_again(tmp_path):
    async def body(env, client):
        await env.dev.set(False)
        await asyncio.gather(env.dev.set(True), env.dev.set(True))
        port, tap = env.port, env.core._dev
        await env.dev.set(True)
        assert env.port == port and env.core._dev is tap
        token = (await env.dev.connection())["token"]
        await env.dev.set(False)
        await env.dev.set(True)
        assert (await env.get(client, "info", token))[0] == 200      # same token, nothing to retype
        assert env.core._dev is not tap                              # nothing kept from before
    run(tmp_path, body)


def test_a_port_in_use_leaves_it_off_and_says_why(tmp_path):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]

        async def body(env, client):
            handlers = len(logging.getLogger().handlers)
            with pytest.raises(DevUnavailable, match=str(port)):
                await env.dev.set(True)
            assert env.hub.snapshot().get("dev") is None and env.core._dev is None
            assert len(logging.getLogger().handlers) == handlers
        run(tmp_path, body, port=port)


def test_actions_listed_before_dev_mode_are_shown(tmp_path):
    class Actions:
        async def list_actions(self):
            return "ok", {"v_lights", "v_eject"}

    async def body(env, client):
        env.core._actions = Actions()
        await env.core._list_actions(env.core._actions)
        await env.dev.set(True)
        token = (await env.dev.connection())["token"]
        assert (await env.get(client, "actions", token))[1] == {"status": "ok",
                                                                "actions": ["v_eject", "v_lights"]}
    run(tmp_path, body)


def test_a_deleted_token_is_made_again_when_asked_for(tmp_path):
    async def body(env, client):
        await env.dev.set(True)
        old = (await env.dev.connection())["token"]
        env.token_file.unlink()
        new = (await env.dev.connection())["token"]
        assert new != old and (await env.get(client, "info", old))[0] == 401
        assert (await env.get(client, "info", new))[0] == 200
    run(tmp_path, body)


def nic(address, ptp=None, family=socket.AF_INET):
    return SimpleNamespace(family=family, address=address, ptp=ptp)


def test_addresses_leave_out_vpns_and_put_the_likeliest_first():
    nics = {"lo": [nic("127.0.0.1")], "vm": [nic("10.211.55.2")],
            "vpn": [nic("172.20.154.208", ptp="172.20.154.208")], "off": [nic("192.168.7.7")],
            "bare": [nic("169.254.3.4")], "public": [nic("8.8.8.8")],
            "hostonly": [nic("192.168.56.1")],
            "wifi": [nic("fe80::1", family=socket.AF_INET6), nic("192.168.1.27")]}
    up = set(nics) - {"off"}
    assert home_addresses(nics, up, routed="192.168.1.27") == ["192.168.1.27", "192.168.56.1", "10.211.55.2"]
    # the VPN has the default route: its address is still not one the other computer can use
    assert "172.20.154.208" not in home_addresses(nics, up, routed="172.20.154.208")


def test_this_computers_addresses_are_private():
    assert all(ipaddress.ip_address(a).is_private for a in lan_addresses())


# ---- the status page ----

def test_the_endpoints_are_guarded_and_say_why_it_failed():
    asked = []

    class Dev:
        async def set(self, enabled):
            asked.append(enabled)
            if enabled:
                raise DevUnavailable("port 9242 is in use")
            return {"enabled": False}

        async def connection(self):
            return {"addresses": [], "port": 9242, "token": "invented"}

    async def go():
        async with TestClient(TestServer(make_app(StatusHub(), dev=Dev()))) as c:
            assert [(await c.post("/api/dev", json=b)).status for b in ({"enabled": False}, {"enabled": 1}, {}, [])] \
                == [200, 400, 400, 400]
            r = await c.post("/api/dev", json={"enabled": True})
            assert r.status == 409 and "9242" in await r.text() and asked == [False, True]
            r = await c.post("/api/dev/connection", json={})
            assert (await r.json())["token"] == "invented"
            for url in ("/api/dev", "/api/dev/connection"):
                assert (await c.post(url, json={"enabled": True},
                                     headers={"Origin": "http://evil.example"})).status == 403
                assert (await c.post(url, data="enabled=1")).status == 415
                assert (await c.get(url)).status == 405
            assert asked == [False, True]
        async with TestClient(TestServer(make_app(StatusHub()))) as c:
            assert (await c.post("/api/dev", json={"enabled": True})).status == 404
            assert (await c.post("/api/dev/connection", json={})).status == 404
    asyncio.run(go())


def test_the_page_has_the_switch_and_hides_the_token_until_asked():
    html = PAGE.read_text(encoding="utf-8")
    assert 'id="dev-mode"' in html and "/api/dev" in html
    [tag] = [line for line in html.splitlines() if 'id="dev-connection"' in line]
    assert "hidden" in tag


def test_the_page_can_copy_the_token_without_showing_it():
    html = PAGE.read_text(encoding="utf-8")
    [tag] = [line for line in html.splitlines() if 'id="dev-copy"' in line]
    assert ">Copy token<" in tag and "hidden" in tag            # hidden while dev mode is off
    copy = html[html.index("devCopy.onclick"):]
    copy = copy[:copy.index("\n};")]
    assert "/api/dev/connection" in copy and "showConnection" not in copy


def test_performance_is_measured_only_while_on(tmp_path):
    async def body(env, client):
        assert env.hub.snapshot().get("perf") is None
        await env.dev.set(True)
        token = (await env.dev.connection())["token"]
        for _ in range(160):
            if env.hub.snapshot().get("perf"):
                break
            await asyncio.sleep(0.05)
        assert env.hub.snapshot()["perf"]["now"]["scfm"]["memory_mb"] > 1
        status, answer = await env.get(client, "perf", token)
        assert status == 200 and answer["samples"]
        await env.dev.set(False)
        await asyncio.sleep(0.05)
        assert env.hub.snapshot()["perf"] is None
    run(tmp_path, body)


def test_the_page_shows_performance_in_the_dev_mode_section():
    page = PAGE.read_text(encoding="utf-8")
    section = page[page.index('id="dev-title"'):page.index("</section>", page.index('id="dev-title"'))]
    assert 'id="perf"' in section and "renderPerf(s.perf)" in page


def test_the_computers_that_read_are_shown_with_the_time_and_forgotten_with_the_port(tmp_path, monkeypatch):
    monkeypatch.setattr("scfm.dev.server.KEEPALIVE", 0.05)

    async def body(env, client):
        await env.dev.set(True)
        token = (await env.dev.connection())["token"]
        assert env.hub.snapshot()["dev"]["readers"] == []
        assert (await env.get(client, "info", "wrong"))[0] == 401
        assert env.hub.snapshot()["dev"]["readers"] == []            # refused: it has read nothing
        await env.get(client, "info", token)
        await env.get(client, "snapshot", token)
        [reader] = env.hub.snapshot()["dev"]["readers"]
        assert reader["address"] == "127.0.0.1" and abs(reader["at"] - time.time()) < 5
        async with client.get(f"http://127.0.0.1:{env.port}/dev/stream?kind=app",
                              headers={"Authorization": f"Bearer {token}"}) as stream:
            assert stream.status == 200
            for _ in range(100):                                     # a stream that stays open stays fresh
                await asyncio.sleep(0.05)
                if env.hub.snapshot()["dev"]["readers"][0]["at"] > reader["at"]:
                    break
            else:
                raise AssertionError("the open stream did not count as a read")
        await env.dev.set(False)
        await env.dev.set(True)
        assert env.hub.snapshot()["dev"]["readers"] == []
    run(tmp_path, body)
