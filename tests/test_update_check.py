"""The version check: GitHub's release list against the running version, at launch and on request."""
import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from scfm.ui.server import StatusHub, make_app
from scfm.update_check import CheckFailed, UpdateCheck, fetch_releases, newest


def release(tag, **more):
    return {"tag_name": tag, "draft": False, "prerelease": True, **more}


class GitHub:
    """In place of the network: answers in turn, the last one again and again."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), 0

    async def __call__(self):
        self.asked += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def checker(fetch, path=None, current="0.1.7", **more):
    hub = StatusHub()
    return hub, UpdateCheck(hub, path, current, fetch=fetch, clock=lambda: 1000.0, **more)


# ---- which release is the newest ----

def test_the_newest_is_the_highest_number_not_the_first_nor_by_letters():
    assert newest([release("v0.1.9"), release("v0.1.10"), release("v0.1.2")]) == (0, 1, 10)


def test_prereleases_count_but_drafts_and_odd_tags_do_not():
    odd = [release("v9.0.0", draft=True), release("nightly"), release("v2.0"), release("v3.0.0-rc1"),
           release("v4.0.0/../../x"), {"tag_name": None}, {}, "text", None]
    assert newest([*odd, release("v0.1.8")]) == (0, 1, 8)
    assert newest(odd) is None and newest([]) is None and newest({"message": "no"}) is None


# ---- one check ----

@pytest.mark.parametrize("tag, state", [("v0.1.8", "available"), ("v0.2.0", "available"), ("v0.1.10", "available"),
                                        ("v0.1.7", "current"), ("v0.1.6", "current")])
def test_a_check_compares_with_the_running_version(tag, state):
    async def go():
        hub, update = checker(GitHub([release(tag)]))
        await update.load()
        assert hub.snapshot()["update"] == {"auto": True, "current": "0.1.7", "state": "unknown",
                                            "latest": None, "at": None, "message": None,
                                            "can_install": False, "install": None}
        out = await update.op("check")
        assert out == hub.snapshot()["update"]
        assert (out["state"], out["latest"], out["at"]) == (state, tag[1:], 1000.0)
    asyncio.run(go())


@pytest.mark.parametrize("answer", [CheckFailed("GitHub cannot be reached"), []])
def test_a_failed_check_says_so_and_never_claims_to_be_up_to_date(answer):
    async def go():
        hub, update = checker(GitHub(answer))
        await update.load()
        out = await update.op("check")
        assert out["state"] == "failed" and out["message"]
    asyncio.run(go())


def test_a_failure_does_not_hide_an_update_already_found():
    async def go():
        hub, update = checker(GitHub([release("v0.1.8")], CheckFailed("GitHub cannot be reached")))
        await update.load()
        await update.op("check")
        out = await update.op("check")
        assert (out["state"], out["latest"], out["message"]) == ("available", "0.1.8", "GitHub cannot be reached")
    asyncio.run(go())


def test_a_copy_without_a_version_number_cannot_compare():
    async def go():
        _hub, update = checker(GitHub([release("v0.1.8")]), current="unknown")
        await update.load()
        assert (await update.op("check"))["state"] == "failed"
    asyncio.run(go())


def test_two_presses_ask_github_once():
    async def go():
        gate, asked = asyncio.Event(), []

        async def slow():
            asked.append(1)
            await gate.wait()
            return [release("v0.1.8")]
        hub, update = checker(slow)
        await update.load()
        first, second = (asyncio.create_task(update.op("check")) for _ in range(2))
        await asyncio.sleep(0)
        assert hub.snapshot()["update"]["state"] == "checking"
        await asyncio.sleep(0)
        gate.set()
        assert await first == await second and len(asked) == 1 and first.result()["state"] == "available"
    asyncio.run(go())


# ---- at launch ----

def test_launch_checks_once_when_it_works():
    async def go():
        fetch = GitHub([release("v0.1.8")])
        hub, update = checker(fetch, delays=(0, 0, 0))
        await update.load()
        await update.run()
        assert fetch.asked == 1 and hub.snapshot()["update"]["state"] == "available"
    asyncio.run(go())


def test_launch_tries_again_when_the_network_is_not_up_yet():
    async def go():
        fetch = GitHub(CheckFailed("x"), [release("v0.1.7")])
        hub, update = checker(fetch, delays=(0, 0, 0))
        await update.load()
        await update.run()
        assert fetch.asked == 2 and hub.snapshot()["update"]["state"] == "current"
        fetch = GitHub(CheckFailed("x"))
        hub, update = checker(fetch, delays=(0, 0, 0))
        await update.load()
        await update.run()
        assert fetch.asked == 3 and hub.snapshot()["update"]["state"] == "failed"      # then it gives up
    asyncio.run(go())


def test_off_at_launch_asks_nothing_and_the_button_still_works(tmp_path):
    async def go():
        path, fetch = tmp_path / "new" / "updates.json", GitHub([release("v0.1.8")])
        _hub, update = checker(fetch, path, delays=(0,))
        await update.load()
        out = await update.op("auto", False)
        assert out["auto"] is False and out["saved"] is True and json.loads(path.read_text()) == {"enabled": False}

        hub, update = checker(fetch, path, delays=(0,))          # the next launch
        await update.load()
        await update.run()
        assert hub.snapshot()["update"]["auto"] is False and fetch.asked == 0
        assert (await update.op("check"))["state"] == "available" and fetch.asked == 1
    asyncio.run(go())


def test_a_choice_that_cannot_be_saved_still_applies_and_says_so(tmp_path):
    (tmp_path / "file").write_text("x")

    async def go():
        _hub, update = checker(GitHub([]), tmp_path / "file" / "updates.json")
        out = await update.op("auto", False)
        assert out["auto"] is False and out["saved"] is False
    asyncio.run(go())


# ---- the download page ----

def test_open_goes_to_the_release_found_and_nowhere_before_that():
    async def go():
        opened = []
        _hub, update = checker(GitHub([release("v0.1.8", html_url="https://evil.example/")]), opener=opened.append)
        await update.load()
        with pytest.raises(ValueError):
            await update.op("open")
        await update.op("check")
        await update.op("open")
        assert opened == ["https://github.com/kaneda-fr/sc-flight-manager/releases/tag/v0.1.8"]
    asyncio.run(go())


@pytest.mark.parametrize("op, value", [("install", None), (None, None), ([], None), ("auto", None), ("auto", 1)])
def test_unknown_requests_are_refused(op, value):
    async def go():
        _hub, update = checker(GitHub([]))
        with pytest.raises(ValueError):
            await update.op(op, value)
    asyncio.run(go())


# ---- the request itself ----

def test_the_request_names_the_app_only_and_every_failure_is_a_check_failed():
    seen = []

    async def releases(request):
        seen.append(request.headers["User-Agent"])
        return web.json_response([release("v0.1.8")])

    async def limited(_request):
        return web.json_response({"message": "rate limit"}, status=403)

    async def text(_request):
        return web.Response(text="not json", content_type="application/json")

    async def go():
        app = web.Application()
        app.add_routes([web.get("/ok", releases), web.get("/limited", limited), web.get("/text", text)])
        async with TestServer(app) as server:
            assert await fetch_releases(str(server.make_url("/ok"))) == [release("v0.1.8")]
            for path in ("/limited", "/text"):
                with pytest.raises(CheckFailed):
                    await fetch_releases(str(server.make_url(path)))
            gone = str(server.make_url("/ok"))
        with pytest.raises(CheckFailed):
            await fetch_releases(gone)
        assert seen == ["sc-flight-manager"]
    asyncio.run(go())


# ---- POST /api/update ----

def test_the_endpoint_is_guarded_and_answers_with_the_state():
    async def go():
        hub, update = checker(GitHub([release("v0.1.8")]))
        await update.load()
        async with TestClient(TestServer(make_app(hub, update=update))) as c:
            r = await c.post("/api/update", json={"op": "check"})
            assert r.status == 200 and (await r.json())["state"] == "available"
            assert (await c.post("/api/update", json={"op": "install"})).status == 400
            r = await c.post("/api/update", json={"op": "check"}, headers={"Origin": "http://evil.example"})
            assert r.status == 403
            assert (await c.post("/api/update", data="op=check")).status == 415
        async with TestClient(TestServer(make_app(StatusHub()))) as c:
            assert (await c.post("/api/update", json={"op": "check"})).status == 404
    asyncio.run(go())
