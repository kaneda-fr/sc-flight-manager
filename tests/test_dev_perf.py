"""Performance monitoring of dev mode: the game's own figures, SCFM's cost, the computer."""
import asyncio
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from phase_a_schema import PKG, frame, make_files, make_pool
from scfm.core import Core
from scfm.dev.perf import PERF_READS, GpuCounters, Machine, PerfMonitor, game_in_front, gpu_shares, read_game
from scfm.dev.tap import DevTap
from scfm.schema.pool import load_pool
from scfm.schema.requirements import PERF
from scfm.schema.verify import FieldReq, unsupported, verify
from scfm.telemetry.redact import Redactor
from scfm.ui.server import StatusHub

POOL = make_pool()
DEBUG = {"fps": 6, "frame_time_ms": 170, "main_thread_ms": 160, "render_thread_ms": 3, "gpu_ms": 20,
         "vram": {"used_mb": 10000, "budget_mb": 15000}, "network": {"ping_ms": 35, "packet_loss_percent": 0},
         "server": {"fps": 9}}


def msg(**debug):
    return frame(POOL, {"game": {"debug": {**DEBUG, **debug}}})


def monitor(now=lambda: 1000.0):
    return PerfMonitor(clock=now)


def test_every_figure_read_is_a_requirement_and_the_schema_has_them():
    assert [(c.req, c.reason) for c in verify(POOL, PERF) if not c.ok] == []
    required = {(r.message, r.field) for r in PERF if isinstance(r, FieldReq)}
    assert {pair for pairs in PERF_READS.values() for pair in pairs} == required


def test_the_games_figures():
    assert read_game(msg(), set()) == {
        "fps": 6, "frame_ms": 170, "main_ms": 160, "render_ms": 3, "gpu_ms": 20, "vram_used_mb": 10000,
        "vram_budget_mb": 15000, "ping_ms": 35, "loss_percent": 0, "server_fps": 9}


def test_what_the_game_does_not_say_is_left_out():
    assert read_game(frame(POOL, {}), set()) == {}
    assert read_game(frame(POOL, {"game": {"debug": {"fps": 60}}}), set()) == {"fps": 60}
    seen = read_game(msg(), {(f"{PKG}.GameDebugInfo", "server"), (f"{PKG}.NetworkStats", "ping_ms")})
    assert "server_fps" not in seen and "ping_ms" not in seen and seen["loss_percent"] == 0


def test_a_schema_without_the_group_reads_nothing():
    pool = load_pool(make_files(cockpit=False))
    assert read_game(frame(pool, {}), unsupported(verify(pool, PERF))) == {}


def test_a_sample_averages_its_frames_and_keeps_the_worst_moment():
    perf = monitor()
    perf.handled(msg(fps=50, frame_time_ms=20), 0.001, set())
    perf.handled(msg(fps=10, frame_time_ms=100), 0.003, set())
    perf.lag(0.004)
    perf.lag(0.050)
    out = perf.sample({"app_cpu_percent": 1.5, "app_memory_mb": 200, "app_processes": 4,
                       "pc_cpu_percent": 30, "pc_core_percent": 99, "pc_memory_percent": 50}, 2.0)
    assert out["t"] == 1000.0
    assert out["game"]["fps"] == 30 and out["game"]["fps_worst"] == 10
    assert out["game"]["frame_ms"] == 60 and out["game"]["frame_ms_worst"] == 100
    assert out["scfm"] == {"frames_per_s": 1, "handle_ms": 2, "handle_ms_worst": 3, "lag_ms": 50,
                           "cpu_percent": 1.5, "memory_mb": 200, "processes": 4}
    assert out["pc"] == {"cpu_percent": 30, "core_percent": 99, "memory_percent": 50}
    assert perf.sample({}, 2.0)["game"] == {}          # each frame counts once


@pytest.mark.parametrize("figures, slowest", [
    ({}, "main"), ({"main_thread_ms": 8, "gpu_ms": 165}, "gpu"),
    ({"main_thread_ms": 40, "gpu_ms": 50}, None)])
def test_what_takes_most_of_a_frame(figures, slowest):
    perf = monitor()
    perf.handled(msg(**figures), 0.001, set())
    perf.sample({}, 2.0)
    assert perf.status()["slowest"] == slowest


def test_the_worst_of_the_last_five_minutes():
    at = [0.0]
    perf = monitor(lambda: at[0])
    for t, fps, lag in ((0, 5, 0.9), (400, 20, 0.01), (500, 40, 0.02), (600, 60, 0.03)):
        at[0] = t
        perf.handled(msg(fps=fps), 0.001, set())
        perf.lag(lag)
        perf.sample({"pc_cpu_percent": t / 10}, 2.0)
    status = perf.status()
    assert status["now"]["game"]["fps"] == 60 and status["worst"]["game"]["fps"] == 20
    assert status["worst"]["scfm"]["lag_ms"] == 30 and status["worst"]["pc"]["cpu_percent"] == 60


def test_the_history_is_bounded():
    perf = PerfMonitor(clock=lambda: 1.0, history=3)
    for _ in range(5):
        perf.sample({}, 2.0)
    assert len(perf.samples) == 3


class Proc:
    def __init__(self, pid, seconds, rss, kids=(), kind=""):
        self.pid, self.seconds, self.rss, self.kids, self.gone = pid, seconds, rss, list(kids), False
        self.kind = kind

    def cmdline(self):
        return ["msedgewebview2.exe", f"--type={self.kind}"]

    def children(self, recursive=False):
        return self.kids

    def cpu_times(self):
        if self.gone:
            import psutil
            raise psutil.NoSuchProcess(self.pid)
        return SimpleNamespace(user=self.seconds, system=0.0)

    def memory_info(self):
        return SimpleNamespace(rss=self.rss)


def test_the_apps_cost_includes_its_web_views_and_is_read_from_any_thread():
    now, cores = [0.0], [[(10, 90), (0, 100)]]
    kid = Proc(2, 5.0, 100 << 20)
    me = Proc(1, 1.0, 50 << 20, [kid])
    machine = Machine(me, clock=lambda: now[0], memory_percent=lambda: 42.0, cores=lambda: cores[0])
    machine.read()
    now[0], me.seconds, kid.seconds, cores[0] = 2.0, 1.2, 5.2, [(110, 90), (0, 200)]
    out = {}
    worker = threading.Thread(target=lambda: out.update(machine.read()))   # as asyncio.to_thread does
    worker.start()
    worker.join()
    assert out["app_cpu_percent"] == pytest.approx(10.0)      # 0.4 s of 2 s on 2 cores
    assert out["app_memory_mb"] == 150 and out["app_processes"] == 2
    assert out["pc_cpu_percent"] == 50 and out["pc_core_percent"] == 100 and out["pc_memory_percent"] == 42
    kid.gone, now[0] = True, 4.0
    assert machine.read()["app_processes"] == 1                # a web view that closed


def test_the_real_computer_answers():
    machine = Machine()
    machine.read()
    out = machine.read()
    assert out["app_memory_mb"] > 1 and out["app_processes"] >= 1 and 0 <= out["pc_memory_percent"] <= 100


def test_running_publishes_samples_and_a_failing_probe_does_not_stop_it():
    class Probe:
        calls = 0

        def read(self):
            self.calls += 1
            if self.calls == 2:
                raise OSError("no")
            return {"pc_cpu_percent": 7}

    async def body():
        hub, perf, probe = StatusHub(), PerfMonitor(), Probe()
        task = asyncio.create_task(perf.run(hub.publish, probe, interval=0.05, tick=0.02))
        for _ in range(200):        # naps above 16 ms: Windows' clock step, under which they do not wait
            if len(perf.samples) >= 3:
                break
            await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return hub.snapshot()["perf"], list(perf.samples)
    published, samples = asyncio.run(body())
    assert len(samples) >= 3 and published["now"]["pc"] == {"cpu_percent": 7}


def test_core_measures_each_frame_only_while_dev_mode_is_on():
    core, tap = Core(StatusHub(), cargo_table={}), DevTap(Redactor())
    core.on_frame(msg())
    core.set_dev(tap)
    core.on_frame(msg())
    core.set_dev(None)
    core.on_frame(msg())
    out = tap.perf.sample({}, 1.0)
    assert out["scfm"]["frames_per_s"] == 1 and out["scfm"]["handle_ms"] > 0 and out["game"]["fps"] == 6


@pytest.mark.parametrize("front", [True, False, None])
def test_a_sample_says_whether_the_game_is_the_window_in_front(front):
    me = Proc(1, 1.0, 1 << 20)
    perf, machine = monitor(), Machine(me, game_in_front=lambda: front)
    assert perf.sample(machine.read(), 2.0)["front"] is front
    assert perf.status()["now"]["front"] is front


def test_the_game_is_known_by_its_process_name():
    names = {5: "StarCitizen.exe", 6: "explorer.exe"}
    assert game_in_front(lambda: 5, names.__getitem__) is True
    assert game_in_front(lambda: 6, names.__getitem__) is False
    assert game_in_front(lambda: None, names.__getitem__) is None      # not Windows, or no window

    def gone(pid):
        import psutil
        raise psutil.NoSuchProcess(pid)
    assert game_in_front(lambda: 7, gone) is None


def test_asking_the_real_system_does_not_fail():
    assert game_in_front() in (True, False, None)


def engine(pid, number, kind="3D"):
    return f"pid_{pid}_luid_0x00000000_0x0000D3A1_phys_0_eng_{number}_engtype_{kind}"


def test_the_graphics_card_is_shared_between_the_game_scfm_and_the_others():
    rows = [(engine(1, 0), 50.0), (engine(2, 0), 10.0), (engine(3, 0), 5.0), (engine(2, 4, "VideoDecode"), 12.0),
            (engine(9, 0), 1.0), ("_Total", 78.0)]
    assert gpu_shares(rows, app={2, 3}, game={1}) == {
        "pc_gpu_percent": 66.0, "app_gpu_percent": 15.0, "game_gpu_percent": 50.0}     # the busiest engine
    assert gpu_shares([], {2}, {1}) == {} and gpu_shares([("_Total", 1.0)], {2}, {1}) == {}


def test_the_apps_cost_is_split_between_its_parts():
    now = [0.0]
    kids = [Proc(2, 0.0, 1, kind="renderer"), Proc(3, 0.0, 1, kind="gpu-process"), Proc(4, 0.0, 1, kind="utility")]
    me = Proc(1, 0.0, 1, kids)
    gpu = SimpleNamespace(read=lambda: [(engine(2, 0), 7.0), (engine(77, 0), 60.0)], close=lambda: None)
    machine = Machine(me, clock=lambda: now[0], cores=lambda: [(now[0], 0)], gpu=gpu, game_pids=lambda: {77})
    machine.read()
    now[0], me.seconds = 10.0, 1.0
    for kid, seconds in zip(kids, (4.0, 2.0, 0.5)):
        kid.seconds = seconds
    out = machine.read()
    assert [round(out[f"app_{p}cpu_percent"], 6) for p in ("core_", "pages_", "drawing_", "other_", "")] == [10, 40, 20, 5, 75]
    sample = monitor().sample(out, 2.0)
    assert sample["scfm"]["gpu_percent"] == 7 and sample["game"]["gpu_percent"] == 60 and sample["pc"]["gpu_percent"] == 67


def test_the_real_graphics_card_counters_never_fail(capsys):
    counters = GpuCounters()
    counters.read()
    time.sleep(0.2)
    rows = counters.read()
    counters.close()
    assert all(isinstance(name, str) and value >= 0 for name, value in rows) and counters.read() == []
    if sys.platform == "win32":
        with capsys.disabled():
            print(f"\ngraphics card counters: {len(rows)} engines, broken={counters._broken}, {rows[:2]}")


def watched(perf, samples):
    for fps, is_open, front in samples:
        perf.handled(msg(fps=fps), 0.001, set())
        perf.sample({"cockpit": is_open, "front": front}, 2.0)
    return perf.status()["cockpit_effect"]


def test_the_frame_rate_with_and_without_the_cockpit():
    perf = monitor()
    assert watched(perf, [(40, True, True)] * 12) is None
    assert watched(perf, [(41, False, True)] + [(5, False, False)] * 5 + [(60, False, True)] * 9) is None
    assert watched(perf, [(60, False, True)] * 3) == {"open_fps": 40, "closed_fps": 60}


def test_a_sample_says_whether_the_cockpit_is_open():
    async def body():
        perf = PerfMonitor()
        machine = SimpleNamespace(read=dict, closed=False)
        machine.close = lambda: setattr(machine, "closed", True)
        task = asyncio.create_task(perf.run(lambda **_: None, machine, interval=0.02, tick=0.02,
                                            cockpit_open=lambda: True))
        for _ in range(100):
            if perf.samples:
                break
            await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return perf.samples[0]["cockpit"], machine.closed
    assert asyncio.run(body()) == (True, True)
