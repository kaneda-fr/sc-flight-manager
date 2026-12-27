"""Performance monitoring, while dev mode is on: the figures the game itself reports, what
SCFM costs, and how busy the computer is. One sample every 2 s, the last hour kept.

The game's process is never read: its figures come from telemetry only."""
from __future__ import annotations

import asyncio
import collections
import logging
import math
import os
import sys
import time
from collections.abc import Callable
from itertools import islice

import psutil

log = logging.getLogger(__name__)

INTERVAL, TICK = 2.0, 0.25          # s between samples; s between checks of the event loop's delay
HISTORY = 1800                      # samples: one hour
WORST_S = 300.0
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


class Machine:
    """What SCFM (with its web views, which are child processes) and the computer use. Blocking;
    percentages are of the whole computer, since the previous read."""

    def __init__(self, process=None, *, clock: Callable[[], float] = time.monotonic,
                 memory_percent: Callable[[], float] = lambda: psutil.virtual_memory().percent,
                 cores: Callable[[], list[tuple[float, float]]] = _cores,
                 game_in_front: Callable[[], bool | None] = game_in_front) -> None:
        self._me = process or psutil.Process(os.getpid())
        self._clock, self._memory_percent, self._read_cores = clock, memory_percent, cores
        self._game_in_front = game_in_front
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
            memory += rss
        cores = self._read_cores()
        out = {"app_memory_mb": memory / (1 << 20), "app_processes": len(spent),
               "pc_memory_percent": self._memory_percent(), "front": self._game_in_front()}
        if self._at is not None and now > self._at and cores:
            used = sum(max(0.0, s - self._spent[pid]) for pid, s in spent.items() if pid in self._spent)
            out["app_cpu_percent"] = 100 * used / (now - self._at) / len(cores)
            shares = []
            for (busy, idle), (busy0, idle0) in zip(cores, self._cores):
                total = busy - busy0 + idle - idle0
                if total > 0:
                    shares.append(min(100.0, max(0.0, 100 * (busy - busy0) / total)))
            if shares:
                out["pc_cpu_percent"] = sum(shares) / len(shares)
                out["pc_core_percent"] = max(shares)
        self._at, self._spent, self._cores = now, spent, cores
        return out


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
        groups = {"app_": scfm, "pc_": (pc := {})}
        for key, value in machine.items():
            for prefix, group in groups.items():
                if key.startswith(prefix):
                    group[key.removeprefix(prefix)] = value
        out = {"t": round(self._clock(), 3), "front": machine.get("front")}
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
        return {"now": now, "worst": worst,
                "slowest": slowest if whole and parts[slowest] >= MOST * whole else None}

    def last(self, limit: int) -> list[dict]:
        return list(islice(self.samples, max(0, len(self.samples) - limit), None))

    async def run(self, publish: Callable[..., None], machine=None, *, interval: float = INTERVAL,
                  tick: float = TICK) -> None:
        machine = machine or Machine()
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
            self.sample(figures, now - started)
            started = now
            publish(perf=self.status())
