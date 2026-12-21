import asyncio
import os

from scfm.supervisor import Supervisor
from scfm.ui.server import StatusHub
from scfm.ui.status import overall

from schema_fixtures import fake_exe, make_files


def make_exe(tmp_path, **kw):
    exe = tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(fake_exe(make_files(**kw)))
    return exe


def sup(tmp_path, find):
    return Supervisor(StatusHub(), tmp_path / "cache", reqs=[], find_exe=find, scan=lambda: [])


def test_tick_publishes_schema_and_devices(tmp_path):
    exe = make_exe(tmp_path)
    s = sup(tmp_path, lambda: exe)
    asyncio.run(s.tick())
    snap = s.hub.snapshot()
    assert snap["schema"]["channel"] == "LIVE" and snap["devices"] == []


def test_unchanged_exe_is_not_rechecked(tmp_path):
    exe = make_exe(tmp_path)
    s = sup(tmp_path, lambda: exe)
    asyncio.run(s.tick())
    asyncio.run(s.tick())
    assert s.preflight_runs == 1


def test_patched_exe_is_rechecked_while_running(tmp_path):
    exe = make_exe(tmp_path)
    s = sup(tmp_path, lambda: exe)
    asyncio.run(s.tick())
    exe.write_bytes(fake_exe(make_files(extra_field=True)))
    st = exe.stat()
    os.utime(exe, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    asyncio.run(s.tick())
    assert s.preflight_runs == 2
    assert any("vtol_mode" in c for c in s.hub.snapshot()["schema"]["changes"])


def test_game_not_running_is_reported_then_picked_up(tmp_path):
    exe = make_exe(tmp_path)
    found = [None]
    s = sup(tmp_path, lambda: found[0])
    asyncio.run(s.tick())
    assert "not running" in s.hub.snapshot()["schema"]["error"]
    found[0] = exe                      # the game starts after the app
    asyncio.run(s.tick())
    assert s.hub.snapshot()["schema"]["fingerprint"]


def test_force_reprobe_reruns_even_if_unchanged(tmp_path):
    exe = make_exe(tmp_path)
    s = sup(tmp_path, lambda: exe)
    asyncio.run(s.tick())
    s.request_reprobe()
    asyncio.run(s.tick())
    assert s.preflight_runs == 2


# ---- overall state for the tray colour ----

def test_overall_levels():
    ok_schema = {"telemetry_ok": True, "checks": [{"ok": True}]}
    led = [{"led_interface": True}]
    assert overall({"schema": ok_schema, "devices": led}) == "ok"
    assert overall({"schema": {**ok_schema, "checks": [{"ok": False}]}, "devices": led}) == "degraded"
    assert overall({"schema": ok_schema, "devices": []}) == "degraded"     # no SEM: LEDs off
    assert overall({"schema": {"error": "x"}, "devices": led}) == "down"
    assert overall({"schema": {**ok_schema, "telemetry_ok": False}, "devices": led}) == "down"


# ---- callbacks into the core ----

def test_on_report_gets_each_new_report_only(tmp_path):
    exe = make_exe(tmp_path)
    reports, scans = [], []

    async def on_devices(devs):          # async callbacks are awaited too
        scans.append(devs)
    s = Supervisor(StatusHub(), tmp_path / "cache", reqs=[], find_exe=lambda: exe,
                   scan=lambda: [], on_report=reports.append, on_devices=on_devices)
    asyncio.run(s.tick())
    asyncio.run(s.tick())
    assert len(reports) == 1 and reports[0].fingerprint
    assert scans == [[], []]            # every tick
    s.request_reprobe()
    asyncio.run(s.tick())
    assert len(reports) == 2


def test_failing_callback_does_not_break_the_tick(tmp_path):
    exe = make_exe(tmp_path)

    def boom(_):
        raise RuntimeError("x")
    s = Supervisor(StatusHub(), tmp_path / "cache", reqs=[], find_exe=lambda: exe,
                   scan=lambda: [], on_report=boom, on_devices=boom)
    asyncio.run(s.tick())
    assert s.hub.snapshot()["schema"]["fingerprint"] and s.hub.snapshot()["devices"] == []


# ---- Check now ----

def slow_sup(tmp_path, **kw):
    state = {"active": 0, "max": 0, "ticks": 0}

    def scan():                       # runs in a worker thread; the loop thread is not blocked
        import time
        state["active"] += 1
        state["max"] = max(state["max"], state["active"])
        time.sleep(0.05)
        state["active"] -= 1
        state["ticks"] += 1
        return []
    s = Supervisor(StatusHub(), tmp_path / "cache", reqs=[], find_exe=lambda: None, scan=scan,
                   scan_xeneon=lambda: {"display": None, "touch": False}, **kw)
    return s, state


def test_tick_publishes_checked_at_and_request_number(tmp_path):
    s = sup(tmp_path, lambda: None)
    asyncio.run(s.tick())
    c = s.hub.snapshot()["checked"]
    assert c["request"] == 0 and c["at"] > 0
    n = s.check_now()
    assert n == 1 and s.check_now() == 2
    asyncio.run(s.tick())
    assert s.hub.snapshot()["checked"]["request"] == 2


def test_check_now_runs_a_tick_at_once_not_after_the_interval(tmp_path):
    async def go():
        s, state = slow_sup(tmp_path)
        task = asyncio.create_task(s.run_forever(interval=60))
        await asyncio.sleep(0.3)
        assert state["ticks"] == 1                 # first tick, now waiting 60 s
        n = s.check_now()
        await asyncio.sleep(0.3)
        task.cancel()
        return state["ticks"], s.hub.snapshot()["checked"]["request"], n
    ticks, handled, n = asyncio.run(go())
    assert ticks == 2 and handled == n == 1


def test_repeated_presses_coalesce_and_ticks_never_overlap(tmp_path):
    async def go():
        s, state = slow_sup(tmp_path)
        task = asyncio.create_task(s.run_forever(interval=60))
        await asyncio.sleep(0.3)
        base = state["ticks"]
        for _ in range(5):
            s.check_now()
        await asyncio.sleep(0.5)
        # a press during a running tick is served by the next one
        s.check_now()
        await asyncio.sleep(0.01)
        s.check_now()
        await asyncio.sleep(0.5)
        task.cancel()
        return base, state
    base, state = asyncio.run(go())
    assert state["max"] == 1
    assert state["ticks"] - base <= 3              # 5 presses -> one tick, then at most two more


def test_check_now_calls_on_check_once_per_batch_of_presses(tmp_path):
    calls = []

    async def on_check(_arg):
        calls.append(1)

    async def go():
        s, state = slow_sup(tmp_path, on_check=on_check)
        task = asyncio.create_task(s.run_forever(interval=60))
        await asyncio.sleep(0.3)
        assert calls == []                         # the periodic tick does not
        s.check_now(); s.check_now()
        await asyncio.sleep(0.3)
        task.cancel()
    asyncio.run(go())
    assert calls == [1]


def test_direct_ticks_are_serialised(tmp_path):
    async def go():
        s, state = slow_sup(tmp_path)
        await asyncio.gather(s.tick(), s.tick(), s.tick())
        return state
    state = asyncio.run(go())
    assert state["max"] == 1 and state["ticks"] == 3


def test_on_xeneon_receives_each_scan(tmp_path):
    seen = []
    s = Supervisor(StatusHub(), tmp_path / "c", reqs=[], find_exe=lambda: None, scan=lambda: [],
                   scan_xeneon=lambda: {"display": {"x": 1}, "touch": False}, on_xeneon=seen.append)
    asyncio.run(s.tick())
    assert seen == [{"display": {"x": 1}, "touch": False}]
