import asyncio
import json
from pathlib import Path

import pytest

from aiohttp.test_utils import TestClient, TestServer
from yarl import URL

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


# ---- POST /api/identify and /api/ledmap ----

def post_to(path, body, *, headers=None, raw=None, **callbacks):
    async def go():
        c = TestClient(TestServer(make_app(StatusHub(), **callbacks)))
        await c.start_server()
        try:
            hdrs = {"Content-Type": "application/json", **(headers or {})}
            hdrs = {k: v.replace("PORT", str(c.port)) for k, v in hdrs.items() if v is not None}
            r = await c.post(path, data=raw if raw is not None else json.dumps(body), headers=hdrs)
            return r.status
        finally:
            await c.close()
    return run(go())


def identify(body, **kw):
    seen = []
    status = post_to("/api/identify", body, on_identify=lambda d, l, channel=1: seen.append((d, l)), **kw)
    return status, seen


def ledmap(body, **kw):
    seen = []
    status = post_to("/api/ledmap", body, on_ledmap=lambda d, s, i: seen.append((d, s, i)), **kw)
    return status, seen


def test_identify_happy_path():
    assert identify({"device": "0x0200", "led": 10}) == (200, [("0x0200", 10)])
    assert identify({"device": "0x0200", "led": 10},
                    headers={"Origin": "http://localhost:PORT"})[0] == 200


def test_ledmap_happy_path_with_an_id_and_with_null():
    assert ledmap({"device": "0x0200", "slot": "BASE_2", "id": 1}) == (200, [("0x0200", "BASE_2", 1)])
    assert ledmap({"device": "0x0200", "slot": "BASE_2", "id": None}) == (200, [("0x0200", "BASE_2", None)])


@pytest.mark.parametrize("call,body", [(identify, {"device": "0x0200", "led": 10}),
                                       (ledmap, {"device": "0x0200", "slot": "BASE_2", "id": 1})])
def test_led_posts_reject_foreign_origin_and_wrong_content_type(call, body):
    for origin in ("http://evil.example", "null", "http://127.0.0.1:1"):
        status, seen = call(body, headers={"Origin": origin})
        assert status == 403 and seen == [], origin
    for ctype in ("text/plain", "application/x-www-form-urlencoded"):
        status, seen = call(body, headers={"Content-Type": ctype}, raw=json.dumps(body))
        assert status == 415 and seen == [], ctype


def test_identify_bad_input_is_400():
    for body in ({"device": "0x0200"}, {"led": 10}, {"device": 5, "led": 10},
                 {"device": "0x0200", "led": "10"}, {"device": "0x0200", "led": True},
                 {"device": "0x0200", "led": 1.5}, ["x"]):
        status, seen = identify(body)
        assert status == 400 and seen == [], body
    assert identify(None, raw="{nope")[0] == 400


def test_ledmap_bad_input_is_400():
    for body in ({"device": "0x0200", "slot": "BASE_2"}, {"device": "0x0200", "id": 1},
                 {"device": "0x0200", "slot": 3, "id": 1}, {"device": "0x0200", "slot": "B", "id": "1"},
                 {"device": "0x0200", "slot": "B", "id": False}, {"slot": "B", "id": 1}, 5):
        status, seen = ledmap(body)
        assert status == 400 and seen == [], body
    assert ledmap(None, raw="{nope")[0] == 400


def test_callback_value_errors_become_400():
    def refuse(*args, **kw):
        raise ValueError("unknown device")
    assert post_to("/api/identify", {"device": "x", "led": 1}, on_identify=refuse) == 400
    assert post_to("/api/ledmap", {"device": "x", "slot": "s", "id": 1}, on_ledmap=refuse) == 400


def test_led_posts_are_404_when_not_wired():
    assert post_to("/api/identify", {"device": "x", "led": 1}) == 404
    assert post_to("/api/ledmap", {"device": "x", "slot": "s", "id": 1}) == 404


def test_passphrase_endpoint_updates_core_without_exposing_credentials():
    from scfm.core import Core

    async def go():
        hub = StatusHub()
        core = Core(hub)
        c = TestClient(TestServer(make_app(hub, on_passphrase=core.set_passphrase)))
        await c.start_server()
        try:
            secret = "test-session-only-passphrase"
            r = await c.post("/api/telemetry/passphrase", json={"passphrase": secret})
            assert r.status == 200 and await r.json() == {"configured": True}
            assert core._passphrase == secret
            status = await c.get("/api/status")
            assert secret not in await status.text()
            for value in ("", "non-ascii-é", "bad\nmetadata", "x" * 129, None, 123):
                r = await c.post("/api/telemetry/passphrase", json={"passphrase": value})
                assert r.status == 400
                assert core._passphrase == secret
        finally:
            await c.close()
    run(go())


def test_passphrase_endpoint_uses_the_same_origin_and_json_guards():
    seen = []
    body = {"passphrase": "test-passphrase"}
    path = "/api/telemetry/passphrase"
    assert post_to(path, body, on_passphrase=seen.append, headers={"Origin": "http://evil.example"}) == 403
    assert post_to(path, body, on_passphrase=seen.append, headers={"Content-Type": "text/plain"}) == 415
    assert post_to(path, body) == 404
    assert seen == []


# ---- /api/action ----

def action_post(body, on_action, **kw):
    async def go():
        c = TestClient(TestServer(make_app(StatusHub(), on_action=on_action)))
        await c.start_server()
        try:
            r = await c.post("/api/action", json=body, **kw)
            return r.status, (await r.json() if r.status == 200 else None)
        finally:
            await c.close()
    return run(go())


def test_action_endpoint_returns_result_and_maps_errors():
    from scfm.telemetry.actions import ActionUnavailable
    seen = []

    async def ok(name):
        seen.append(name)
        return "ok"

    async def bad(name):
        raise ValueError("nope")

    async def gone(name):
        raise ActionUnavailable("not listed")
    assert action_post({"action": "v_lights"}, ok) == (200, {"result": "ok"})
    assert seen == ["v_lights"]
    assert action_post({"action": "x"}, bad)[0] == 400
    assert action_post({"action": "x"}, gone)[0] == 409
    for body in ({}, {"action": 5}, {"action": None}):
        assert action_post(body, ok)[0] == 400


def test_action_endpoint_uses_the_same_origin_and_json_guards():
    seen = []

    async def cb(name):
        seen.append(name)
        return "ok"
    body = {"action": "v_lights"}
    assert post_to("/api/action", body, on_action=cb, headers={"Origin": "http://evil.example"}) == 403
    assert post_to("/api/action", body, on_action=cb, headers={"Content-Type": "text/plain"}) == 415
    assert post_to("/api/action", body) == 404
    assert seen == []


def test_cockpit_page_is_served():
    async def go():
        c = await client_for(StatusHub())
        try:
            r = await c.get("/cockpit")
            return r.status, await r.text()
        finally:
            await c.close()
    status, html = run(go())
    assert status == 200 and "2560" in html and "/api/events" in html


@pytest.mark.parametrize("path", ["/", "/cockpit"])
def test_pages_are_checked_again_on_every_load(path):
    """Without it the web view may show the page of an older version after an update."""
    async def go():
        c = await client_for(StatusHub())
        try:
            return (await c.get(path)).headers.get("Cache-Control")
        finally:
            await c.close()
    assert run(go()) == "no-cache"


def test_cockpit_page_refuses_a_foreign_host():
    async def go():
        c = await client_for(StatusHub())
        try:
            return (await c.get("/cockpit", headers={"Host": "evil.example:80"})).status
        finally:
            await c.close()
    assert run(go()) == 403


# ---- /api/check ----

def test_check_endpoint_returns_202_and_calls_back():
    seen = []

    def cb():
        seen.append(1)
        return 7
    assert post_to("/api/check", {}, on_check=cb) == 202
    assert seen == [1]


def test_check_endpoint_returns_the_request_number():
    async def go():
        c = TestClient(TestServer(make_app(StatusHub(), on_check=lambda: 3)))
        await c.start_server()
        try:
            r = await c.post("/api/check", json={})
            return r.status, await r.json()
        finally:
            await c.close()
    assert run(go()) == (202, {"request": 3})


def test_check_endpoint_uses_the_same_origin_and_json_guards():
    seen = []
    cb = lambda: seen.append(1)  # noqa: E731
    assert post_to("/api/check", {}, on_check=cb, headers={"Origin": "http://evil.example"}) == 403
    assert post_to("/api/check", {}, on_check=cb, headers={"Content-Type": "text/plain"}) == 415
    assert post_to("/api/check", {}) == 404
    assert seen == []


# ---- /api/cargo and /api/mission ----

def post_json(path, body, **app_kw):
    async def go():
        c = TestClient(TestServer(make_app(StatusHub(), **app_kw)))
        await c.start_server()
        try:
            r = await c.post(path, json=body)
            return r.status, (await r.json() if r.status == 200 else None)
        finally:
            await c.close()
    return run(go())


def test_cargo_endpoint_returns_the_new_cargo_and_maps_errors():
    from scfm.cargo import CargoUnavailable
    seen = []

    async def ok(op, scu):
        seen.append((op, scu))
        return {"loaded_scu": 5}

    async def bad(op, scu):
        raise ValueError("scu")

    async def none(op, scu):
        raise CargoUnavailable("no ship")
    assert post_json("/api/cargo", {"op": "load", "scu": 5}, on_cargo=ok) == (200, {"loaded_scu": 5})
    assert post_json("/api/cargo", {"op": "clear_capacity"}, on_cargo=ok)[0] == 200
    assert seen == [("load", 5), ("clear_capacity", None)]
    assert post_json("/api/cargo", {"op": "load", "scu": -1}, on_cargo=bad)[0] == 400
    for body in ({}, {"op": 3}, {"scu": 1}):
        assert post_json("/api/cargo", body, on_cargo=ok)[0] == 400
    assert post_json("/api/cargo", {"op": "load", "scu": 1}, on_cargo=none)[0] == 409
    assert post_json("/api/cargo", {"op": "load", "scu": 1})[0] == 404


def test_cargo_and_mission_endpoints_use_the_same_guards():
    async def cb(*args):
        return {}
    for path in ("/api/cargo", "/api/mission"):
        body = {"op": "load", "scu": 1} if path.endswith("cargo") else {"type": "cargo"}
        kw = {"on_cargo": cb, "on_mission": cb}
        assert post_to(path, body, headers={"Origin": "http://evil.example"}, **kw) == 403
        assert post_to(path, body, headers={"Content-Type": "text/plain"}, **kw) == 415


def test_mission_endpoint_maps_errors():
    from scfm.mission import MissionUnavailable
    seen = []

    async def ok(kind):
        seen.append(kind)
        return {"type": kind or "other", "type_source": "override"}

    async def bad(kind):
        raise ValueError("type")

    async def none(kind):
        raise MissionUnavailable("none")
    assert post_json("/api/mission", {"type": "mining"}, on_mission=ok)[0] == 200
    assert post_json("/api/mission", {"type": None}, on_mission=ok)[0] == 200
    assert seen == ["mining", None]
    assert post_json("/api/mission", {"type": "x"}, on_mission=bad)[0] == 400
    for body in ({}, {"type": 5}):
        assert post_json("/api/mission", body, on_mission=ok)[0] == 400
    assert post_json("/api/mission", {"type": "cargo"}, on_mission=none)[0] == 409


def test_missions_reset_endpoint_uses_the_guards():
    async def reset():
        return {"status": "ok", "active": []}
    assert post_json("/api/missions/reset", {}, on_missions_reset=reset) == (
        200, {"status": "ok", "active": []})
    assert post_json("/api/missions/reset", {})[0] == 404
    assert post_to("/api/missions/reset", {}, headers={"Origin": "http://evil.example"},
                   on_missions_reset=reset) == 403
    assert post_to("/api/missions/reset", {}, headers={"Content-Type": "text/plain"},
                   on_missions_reset=reset) == 415


def test_haul_route_is_explicit_and_uses_the_local_snapshot(monkeypatch):
    from scfm.haul_route import UexDistances

    seen = []

    async def plan(self, snapshot):
        seen.append(snapshot)
        return {"distance_gm": 0, "stops": [{"place": "Alpha", "pickups": 1, "deliveries": 0}]}

    monkeypatch.setattr(UexDistances, "plan", plan)

    async def go():
        hub = StatusHub()
        hub.publish(link="live", cockpit={"values": {"location_hierarchy": ["Alpha"]}})
        async with TestClient(TestServer(make_app(hub))) as client:
            assert (await client.post("/api/haul/route", json={}, headers={"Origin": "http://evil.example"})).status == 403
            assert (await client.post("/api/haul/route", json={"origin": "Other"})).status == 400
            response = await client.post("/api/haul/route", json={})
            assert response.status == 200 and (await response.json())["distance_gm"] == 0
        assert seen == [hub.snapshot()]

    run(go())


def test_haul_route_without_location_reports_clear_error():
    async def go():
        async with TestClient(TestServer(make_app(StatusHub()))) as client:
            response = await client.post("/api/haul/route", json={})
            assert response.status == 409
            assert "known current location" in await response.text()

    run(go())


def test_the_current_locations_services_are_published_when_it_changes(monkeypatch):
    from scfm.haul_route import RouteUnavailable, UexDistances
    from scfm.ui.server import serve

    asked = []

    async def location_services(self, snapshot):
        place = snapshot["cockpit"]["values"]["location_hierarchy"][-1]
        asked.append(place)
        if place == "Broken":
            raise RouteUnavailable("catalog down")
        return {"place": place, "flight": True, "hangar_cargo": False, "external_cargo": None}

    monkeypatch.setattr(UexDistances, "location_services", location_services)

    def at(hub, place, **extra):
        hub.publish(link="live", cockpit={"status": "live", "values": {
            "location_hierarchy": ["Stanton", place], **extra}})

    async def settle():
        for _ in range(20):
            await asyncio.sleep(0)

    async def go():
        hub = StatusHub()
        runner, _ = await serve(hub)
        try:
            await settle()
            assert hub.snapshot()["location_services"] is None and asked == []
            at(hub, "Lorville")
            await settle()
            assert hub.snapshot()["location_services"]["place"] == "Lorville"
            at(hub, "Lorville", speed=5)            # same place: not asked again
            await settle()
            assert asked == ["Lorville"]
            at(hub, "Broken")
            await settle()
            assert hub.snapshot()["location_services"] is None
            hub.publish(link="down")
            await settle()
            assert hub.snapshot()["location_services"] is None
        finally:
            await runner.cleanup()

    run(go())


def test_the_running_app_publishes_the_automatic_route():
    from scfm.ui.server import serve

    async def go():
        hub = StatusHub()
        runner, _ = await serve(hub)
        try:
            for _ in range(5):
                await asyncio.sleep(0)
            assert hub.snapshot()["haul_route"] == {"status": "none"}     # nothing to carry, no UEX call
        finally:
            await runner.cleanup()

    run(go())


# ---- GET /static/ships/<slug>.svg ----

def get_raw(path, headers=None):
    async def go():
        c = await client_for(StatusHub())
        try:
            r = await c.get(URL(path, encoded=True), headers=headers)
            return r.status, r.content_type, (await r.read()).decode("utf-8", "replace")
        finally:
            await c.close()
    return run(go())


def test_a_mapped_ship_drawing_is_served():
    status, ctype, body = get_raw("/static/ships/crus-c2-hercules.svg")
    assert status == 200 and ctype == "image/svg+xml" and "<path" in body


@pytest.mark.parametrize("path", [
    "/static/ships/anvl-odin.svg",                   # a file no class maps to
    "/static/ships/nope.svg",
    "/static/ships/..%2Fcockpit.html",
    "/static/ships/%2E%2E%2Fcockpit.svg",
    "/static/ships/..%2Fships%2Fcrus-c2-hercules.svg",
    "/static/cockpit.html",
])
def test_only_mapped_ship_drawings_are_served(path):
    assert get_raw(path)[0] == 404


def test_ship_drawings_keep_the_host_check():
    assert get_raw("/static/ships/crus-c2-hercules.svg", {"Host": "evil.example:80"})[0] == 403


# ---- GET /static/ships3d/<slug>.glb ----

def test_ship_model_is_served_when_it_exists():
    status, ctype, body = get_raw("/static/ships3d/crus-c2-hercules.glb")
    assert status == 200 and ctype == "model/gltf-binary" and body.startswith("glTF")


def test_a_known_ship_without_a_model_is_404(monkeypatch):
    monkeypatch.setattr("scfm.ui.server.SLUGS", {"new-ship"})
    assert get_raw("/static/ships3d/new-ship.glb")[0] == 404


@pytest.mark.parametrize("path", [
    "/static/ships3d/anvl-odin.glb",                 # no class maps to it
    "/static/ships3d/nope.glb",
    "/static/ships3d/..%2Fcockpit.glb",
])
def test_no_other_model_is_served(path):
    assert get_raw(path)[0] == 404


def test_the_window_leaves_quantum_travel_to_the_cockpit_and_keeps_the_passphrase():
    static = Path(__file__).parent.parent / "scfm" / "ui" / "static"
    window = (static / "index.html").read_text(encoding="utf-8")
    assert "Quantum travel" not in window and 'id="destination"' not in window
    assert 'id="passphrase"' in window and "telemetry stale" in window
    assert "quantum travel" in (static / "cockpit.html").read_text(encoding="utf-8").lower()


# ---- the pages redraw only what changed ----

@pytest.mark.parametrize("name", ["index.html", "cockpit.html"])
def test_a_page_loads_the_quiet_writes_before_its_own_script(name):
    page = (Path(__file__).parents[1] / "scfm/ui/static" / name).read_text(encoding="utf-8")
    assert page.count('<script src="/static/quiet.js"></script>') == 1
    assert page.index("/static/quiet.js") < page.index("<script>")


def test_the_quiet_writes_are_served():
    status, ctype, body = get_raw("/static/quiet.js")
    assert status == 200 and "javascript" in ctype and "replaceChildren" in body


def test_the_hub_knows_which_pages_are_open():
    async def body():
        hub = StatusHub()
        async with TestClient(TestServer(make_app(hub))) as c:
            r = await c.get("/api/events?page=cockpit")
            await r.content.readline()
            other = await c.get("/api/events?page=anything")
            await other.content.readline()
            seen = dict(hub.pages)
            r.close()
            for _ in range(100):
                hub.publish(n=1)
                if not hub.pages["cockpit"]:
                    break
                await asyncio.sleep(0.02)
            return seen, hub.pages["cockpit"]
    assert asyncio.run(body()) == ({"cockpit": 1}, 0)


@pytest.mark.parametrize("query, most", [("?page=cockpit", 8), ("", 4)])
def test_a_page_gets_fewer_updates_than_the_game_sends_and_always_the_last(query, most):
    async def body():
        hub, seen = StatusHub(), []
        async with TestClient(TestServer(make_app(hub))) as c:
            r = await c.get("/api/events" + query)

            async def read():
                async for line in r.content:
                    if line.startswith(b"data:"):
                        seen.append(json.loads(line[5:]).get("n"))
            reader = asyncio.create_task(read())
            for n in range(25):
                hub.publish(n=n)
                await asyncio.sleep(0.02)
            for _ in range(100):
                if seen and seen[-1] == 24:
                    break
                await asyncio.sleep(0.02)
            reader.cancel()
            r.close()
            return seen
    seen = asyncio.run(body())
    assert seen[-1] == 24 and 2 <= len(seen) <= most + 2


def test_the_live_lamp_is_on_the_metal_beside_the_top_screen():
    page = (Path(__file__).parents[1] / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")
    assert '$("rail").lastElementChild.append(R.link);' in page and "R.crumbs, R.link" not in page
    assert '<section id="rail"><div class="mod screen"><i class="screws"></i><div class="scr"></div></div><div class="mod"></div></section>' in page


def test_every_operator_mode_of_the_game_has_a_key():
    page = (Path(__file__).parents[1] / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")
    keys = page[page.index("const OPERATOR ="):page.index("const POWER =")]
    modes = ("FLIGHT", "COMBAT", "MISSILE", "SCANNING", "MINING", "QUANTUM_NAVIGATION", "REFUEL", "SALVAGE")
    assert all(f'"{mode}"' in keys for mode in modes)       # TURRET: a gunner's seat, shown as text


def test_the_shield_view_takes_every_number_of_faces_the_game_sends():
    """1 on small ships (a single bubble: the L-21 Wolf, 2026-12-27), 2 or 4 on the others."""
    page = (Path(__file__).parents[1] / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")
    assert "FACE_HALF = { 1: 178, 2: 87, 4: 42 };" in page and "faces.length === 4" not in page


def test_the_window_shows_its_version_once_on_the_top_row_before_the_last_check():
    page = (Path(__file__).parent.parent / "scfm/ui/static/index.html").read_text(encoding="utf-8")
    top = page[page.index("<header>"):page.index("</header>")]
    assert page.count('id="update-current"') == 1
    assert 0 < top.find('id="update-current"') < top.index('id="checked-at"')


def test_an_update_that_is_found_is_scrolled_into_view_once():
    """Updates moves to the top when a version is found; someone further down the page would not see it."""
    page = (Path(__file__).parent.parent / "scfm/ui/static/index.html").read_text(encoding="utf-8")
    was = page.index('wasFound = section.classList.contains("found")')
    moved = page.index('section.classList.toggle("found", found)')
    scrolled = page.index("if (found && !wasFound) section.scrollIntoView();")
    assert was < moved < page.index("updateEl(\"auto\").checked = u.auto;") < scrolled


def test_the_only_check_button_is_the_one_for_updates():
    """The game, devices and telemetry are checked again every 5 s without asking."""
    page = (Path(__file__).parent.parent / "scfm/ui/static/index.html").read_text(encoding="utf-8")
    assert "check-now" not in page and "Refresh" not in page
    assert page.count('id="update-check"') == 1 and 'askUpdate("check")' in page
