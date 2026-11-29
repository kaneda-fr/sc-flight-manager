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
