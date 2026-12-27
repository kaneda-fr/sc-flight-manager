"""Performance monitoring, while dev mode is on: the figures the game itself reports, what
SCFM costs, and how busy the computer is. One sample every 2 s, the last hour kept.

The game's process is never read: its figures come from telemetry only."""
from __future__ import annotations

import asyncio
import collections
import logging
import math
import os
import re
import statistics
import sys
import time
from collections.abc import Callable, Collection, Iterable
from itertools import islice

import psutil

log = logging.getLogger(__name__)

INTERVAL, TICK = 2.0, 0.25          # s between samples; s between checks of the event loop's delay
HISTORY = 1800                      # samples: one hour
WORST_S = 300.0
ENOUGH = 10                         # samples with the cockpit open, and closed, before comparing them
MOST = 0.8                          # share of a frame's time that makes one part "the slowest"

_P = "sc.game.telemetry.v1."
# figure -> the fields from the response down to it
_PATHS = {
    "fps": ("GameDebugInfo", "fps"), "frame_ms": ("GameDebugInfo", "frame_time_ms"),
    "main_ms": ("GameDebugInfo", "main_thread_ms"), "render_ms": ("GameDebugInfo", "render_thread_ms"),
    "gpu_ms": ("GameDebugInfo", "gpu_ms"),
    "vram_used_mb": ("VideoMemory", "used_mb"), "vram_budget_mb": ("VideoMemory", "budget_mb"),
    "ping_ms": ("NetworkStats", "ping_ms"), "loss_percent": ("NetworkStats", "packet_loss_percent"),
    "server_fps": ("ServerPerformance", "fps"),
}
_PARENT = {"VideoMemory": "vram", "NetworkStats": "network", "ServerPerformance": "server"}
_ROOT = ((_P + "TelemetryStreamResponse", "game"), (_P + "GameFrame", "debug"))
PERF_READS = {
    figure: _ROOT + (((_P + "GameDebugInfo", _PARENT[message]),) if message in _PARENT else ())
    + ((_P + message, field),)
    for figure, (message, field) in _PATHS.items()}
_ZERO_IS_A_READING = {"loss_percent"}       # elsewhere proto3's 0.0 means "not said"
_LOW_IS_BAD = {"fps", "server_fps", "frames_per_s"}


def read_game(msg, unsupported) -> dict[str, float]:
    """The figures this frame gives; the others are left out."""
    out = {}
    for figure, reads in PERF_READS.items():
        if unsupported and not unsupported.isdisjoint(reads):
            continue
        box = msg
        for _message, field in reads[:-1]:
            if not box.HasField(field):
                break
            box = getattr(box, field)
        else:
            value = getattr(box, reads[-1][1])
            if math.isfinite(value) and (value > 0 or value == 0 and figure in _ZERO_IS_A_READING):
                out[figure] = value
    return out


def _front_pid() -> int | None:
    """The process that owns the window in front (Windows only)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")        # its own copy: argtypes are per copy
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    window, pid = user32.GetForegroundWindow(), wintypes.DWORD()
    if not window:
        return None
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    return pid.value or None


def game_in_front(front_pid: Callable[[], int | None] = _front_pid,
                  name_of: Callable[[int], str] = lambda pid: psutil.Process(pid).name()) -> bool | None:
    """Whether the player is in the game's window; None when that cannot be told."""
    try:
        pid = front_pid()
        return None if pid is None else name_of(pid).lower() == "starcitizen.exe"
    except (OSError, psutil.Error):
        return None


def _cores() -> list[tuple[float, float]]:
    """(busy, idle) seconds per core. psutil.cpu_percent remembers its last call per thread,
    and `asyncio.to_thread` changes thread."""
    return [(c.user + c.system, c.idle) for c in psutil.cpu_times(percpu=True)]


_ENGINE = re.compile(r"pid_(\d+)_(luid_\w+_phys_\d+_eng_\d+)_")


def gpu_shares(rows: Iterable[tuple[str, float]], app: Collection[int], game: Collection[int]) -> dict[str, float]:
    """Use of the graphics card, as the Task Manager counts it: per engine (3D, copy, video...), the
    processes add up; the busiest engine is the figure. `rows` are Windows' "GPU Engine" counters."""
    engines: dict[str, dict[str, float]] = {}
    for name, value in rows:
        if not (found := _ENGINE.match(name)):
            continue
        pid, used = int(found[1]), engines.setdefault(found[2], {"pc": 0.0, "app": 0.0, "game": 0.0})
        used["pc"] += value
        if pid in app:
            used["app"] += value
        elif pid in game:
            used["game"] += value
    return {f"{who}_gpu_percent": min(100.0, max(e[who] for e in engines.values()))
            for who in ("pc", "app", "game")} if engines else {}


class GpuCounters:
    """Windows' performance counters of the graphics card, by process. `read` gives nothing the first
    time (a rate needs two readings), elsewhere than on Windows, or when they cannot be read."""

    _DOUBLE, _MORE_DATA = 0x200, 0x800007D2

    def __init__(self) -> None:
        self._query = self._counter = self._pdh = None
        self._broken = sys.platform != "win32"

    def _open(self) -> None:
        import ctypes
        from ctypes import wintypes
        pdh = ctypes.WinDLL("pdh")
        handle, dword, pointer = wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER
        pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, pointer(handle)]
        pdh.PdhAddEnglishCounterW.argtypes = [handle, wintypes.LPCWSTR, ctypes.c_size_t, pointer(handle)]
        pdh.PdhCollectQueryData.argtypes = [handle]
        pdh.PdhGetFormattedCounterArrayW.argtypes = [handle, dword, pointer(dword), pointer(dword), ctypes.c_void_p]
        for call in (pdh.PdhOpenQueryW, pdh.PdhAddEnglishCounterW, pdh.PdhCollectQueryData,
                     pdh.PdhGetFormattedCounterArrayW):
            call.restype = dword
        self._pdh, self._query, self._counter = pdh, handle(), handle()
        for status in (pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)),
                       pdh.PdhAddEnglishCounterW(self._query, r"\GPU Engine(*)\Utilization Percentage", 0,
                                                 ctypes.byref(self._counter))):
            if status:
                raise OSError(f"PDH {status:#x}")

    def read(self) -> list[tuple[str, float]]:
        if self._broken:
            return []
        try:
            if self._pdh is None:
                self._open()
            return self._collect()
        except OSError as error:
            log.info("graphics card counters unavailable: %s", error)
            self._broken = True
            return []

    def _collect(self) -> list[tuple[str, float]]:
        import ctypes
        from ctypes import wintypes

        class Item(ctypes.Structure):       # PDH_FMT_COUNTERVALUE_ITEM_W; the union starts on 8 bytes
            _fields_ = [("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_double)]

        if self._pdh.PdhCollectQueryData(self._query):
            return []                       # nothing to count yet
        for _ in range(3):                  # the list can grow between the two calls
            size, count = wintypes.DWORD(0), wintypes.DWORD(0)
            ask = (self._counter, self._DOUBLE, ctypes.byref(size), ctypes.byref(count))
            if self._pdh.PdhGetFormattedCounterArrayW(*ask, None) != self._MORE_DATA:
                return []
            room = ctypes.create_string_buffer(size.value)
            status = self._pdh.PdhGetFormattedCounterArrayW(*ask, room)
            if status == 0:
                items = ctypes.cast(room, ctypes.POINTER(Item))
                return [(items[i].name, items[i].value) for i in range(count.value) if items[i].status in (0, 1)]
            if status != self._MORE_DATA:
                return []
        return []

    def close(self) -> None:
        if self._pdh is not None and self._query:
            self._pdh.PdhCloseQuery(self._query)
        self._pdh, self._broken = None, True


def _part(process) -> str:
    """Which part of SCFM a child process is: a web view splits its work into processes."""
    try:
        line = " ".join(process.cmdline())
    except psutil.Error:
        return "other"
    return "pages" if "--type=renderer" in line else "drawing" if "--type=gpu-process" in line else "other"


def _game_pids() -> set[int]:
    return {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "starcitizen.exe"}


class Machine:
    """What SCFM (with its web views, which are child processes) and the computer use. Blocking;
    percentages are of the whole computer, since the previous read."""

    def __init__(self, process=None, *, clock: Callable[[], float] = time.monotonic,
                 memory_percent: Callable[[], float] = lambda: psutil.virtual_memory().percent,
                 cores: Callable[[], list[tuple[float, float]]] = _cores,
                 game_in_front: Callable[[], bool | None] = game_in_front,
                 gpu=None, game_pids: Callable[[], set[int]] = _game_pids) -> None:
        self._me = process or psutil.Process(os.getpid())
        self._clock, self._memory_percent, self._read_cores = clock, memory_percent, cores
        self._game_in_front, self._find_game = game_in_front, game_pids
        self._gpu = GpuCounters() if gpu is None else gpu
        self._parts: dict[int, str] = {self._me.pid: "core"}
        self._game: set[int] = set()
        self._at: float | None = None
        self._spent: dict[int, float] = {}
        self._cores: list[tuple[float, float]] = []

    def read(self) -> dict:
        now, spent, memory = self._clock(), {}, 0
        for process in [self._me, *self._me.children(recursive=True)]:
            try:
                times, rss = process.cpu_times(), process.memory_info().rss
            except psutil.Error:            # it just closed
                continue
            spent[process.pid] = times.user + times.system
            if process.pid not in self._parts:
                self._parts[process.pid] = _part(process)
            memory += rss
        cores = self._read_cores()
        out = {"app_memory_mb": memory / (1 << 20), "app_processes": len(spent),
               "pc_memory_percent": self._memory_percent(), "front": self._game_in_front()}
        if self._at is not None and now > self._at and cores:
            used = dict.fromkeys(("core", "pages", "drawing", "other"), 0.0)
            for pid, seconds in spent.items():
                if pid in self._spent:
                    used[self._parts[pid]] += max(0.0, seconds - self._spent[pid])
            share = 100 / (now - self._at) / len(cores)
            out["app_cpu_percent"] = share * sum(used.values())
            out |= {f"app_{part}_cpu_percent": share * seconds for part, seconds in used.items()}
            shares = []
            for (busy, idle), (busy0, idle0) in zip(cores, self._cores):
                total = busy - busy0 + idle - idle0
                if total > 0:
                    shares.append(min(100.0, max(0.0, 100 * (busy - busy0) / total)))
            if shares:
                out["pc_cpu_percent"] = sum(shares) / len(shares)
                out["pc_core_percent"] = max(shares)
        self._at, self._spent, self._cores = now, spent, cores
        if rows := self._gpu.read():
            if not self._game or not all(map(psutil.pid_exists, self._game)):
                self._game = self._find_game()
            out |= gpu_shares(rows, spent, self._game)
        return out

    def close(self) -> None:
        self._gpu.close()


class PerfMonitor:
    """Fed by the core on the event loop thread; `run` samples until cancelled."""

    def __init__(self, *, clock: Callable[[], float] = time.time, history: int = HISTORY) -> None:
        self._clock = clock
        self.samples: collections.deque[dict] = collections.deque(maxlen=history)
        self._reset()

    def _reset(self) -> None:
        self._game: dict[str, list[float]] = {}
        self._handled: list[float] = []
        self._lag = 0.0

    def handled(self, msg, seconds: float, unsupported) -> None:
        """One telemetry frame, and how long the app took to deal with it."""
        self._handled.append(seconds)
        for figure, value in read_game(msg, unsupported).items():
            self._game.setdefault(figure, []).append(value)

    def lag(self, seconds: float) -> None:
        """How late the event loop was."""
        self._lag = max(self._lag, seconds)

    def sample(self, machine: dict, seconds: float) -> dict:
        """Close the current interval of `seconds`."""
        game = {}
        for figure, values in self._game.items():
            game[figure] = sum(values) / len(values)
            game[figure + "_worst"] = (min if figure in _LOW_IS_BAD else max)(values)
        scfm = {"frames_per_s": len(self._handled) / seconds, "lag_ms": self._lag * 1000}
        if self._handled:
            scfm["handle_ms"] = 1000 * sum(self._handled) / len(self._handled)
            scfm["handle_ms_worst"] = 1000 * max(self._handled)
        groups = {"app_": scfm, "pc_": (pc := {}), "game_": game}
        for key, value in machine.items():
            for prefix, group in groups.items():
                if key.startswith(prefix):
                    group[key.removeprefix(prefix)] = value
        out = {"t": round(self._clock(), 3), "front": machine.get("front"), "cockpit": machine.get("cockpit")}
        for name, group in (("game", game), ("scfm", scfm), ("pc", pc)):
            out[name] = {k: round(v, 2) for k, v in group.items()}
        self.samples.append(out)
        self._reset()
        return out

    def status(self) -> dict | None:
        """For the page: the last sample, the worst of the last 5 minutes, and which part of
        the game takes most of a frame (None: no single one)."""
        if not self.samples:
            return None
        now, worst = self.samples[-1], {}
        recent = [s for s in self.samples if s["t"] >= now["t"] - WORST_S]
        for name in ("game", "scfm", "pc"):
            values: dict[str, list[float]] = {}
            for s in recent:
                for key, value in s[name].items():
                    if not key.endswith("_worst"):
                        values.setdefault(key, []).append(s[name].get(key + "_worst", value))
            worst[name] = {k: (min if k in _LOW_IS_BAD else max)(v) for k, v in values.items()}
        game = now["game"]
        parts = {p: game.get(p + "_ms", 0) for p in ("main", "render", "gpu")}
        slowest = max(parts, key=parts.get)
        whole = game.get("frame_ms")
        return {"now": now, "worst": worst, "cockpit_effect": self._cockpit_effect(),
                "slowest": slowest if whole and parts[slowest] >= MOST * whole else None}

    def _cockpit_effect(self) -> dict | None:
        """The usual frame rate with the cockpit open and closed, over the history; None until both were
        seen long enough. A sample right after a change, or with another window in front, does not count."""
        fps: dict[bool, list[float]] = {True: [], False: []}
        before = None
        for s in self.samples:
            is_open = s["cockpit"]
            if is_open is not None and is_open == before and s["front"] is not False and "fps" in s["game"]:
                fps[is_open].append(s["game"]["fps"])
            before = is_open
        if min(map(len, fps.values())) < ENOUGH:
            return None
        return {"open_fps": round(statistics.median(fps[True]), 1),
                "closed_fps": round(statistics.median(fps[False]), 1)}

    def last(self, limit: int) -> list[dict]:
        return list(islice(self.samples, max(0, len(self.samples) - limit), None))

    async def run(self, publish: Callable[..., None], machine=None, *, interval: float = INTERVAL,
                  tick: float = TICK, cockpit_open: Callable[[], bool | None] = lambda: None) -> None:
        machine = machine or Machine()
        try:
            await self._run(publish, machine, interval, tick, cockpit_open)
        finally:
            if close := getattr(machine, "close", None):
                close()

    async def _run(self, publish, machine, interval: float, tick: float, cockpit_open) -> None:
        started = time.monotonic()
        while True:
            before = time.monotonic()
            await asyncio.sleep(tick)
            now = time.monotonic()
            self.lag(max(0.0, now - before - tick))
            if now - started < interval:
                continue
            try:
                figures = await asyncio.to_thread(machine.read)
            except (OSError, psutil.Error) as error:
                log.debug("performance figures of the computer: %s", error)
                figures = {}
            now = time.monotonic()
            self.sample({**figures, "cockpit": cockpit_open()}, now - started)
            started = now
            publish(perf=self.status())
