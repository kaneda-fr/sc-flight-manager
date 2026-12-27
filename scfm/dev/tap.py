"""What the dev port can show: rings of the last frames, Game.log lines and app log
records, and the live subscribers. Only exists while dev mode is on.

Items are (kind, unix time, payload) and keep what arrived; they are converted and
redacted only when somebody asks (`record`)."""
from __future__ import annotations

import asyncio
import collections
import json
import logging
import time
from collections.abc import Callable

from google.protobuf import json_format

from scfm.dev.perf import PerfMonitor
from scfm.telemetry.redact import Redactor, player_name_of

KINDS = ("frame", "gamelog", "app", "state")
RINGS = ("frame", "gamelog", "app")


class Subscriber:
    def __init__(self, kinds: set[str], hz: float | None, size: int) -> None:
        self.kinds = kinds
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=size)
        self.gap = 1.0 / hz if hz else 0.0
        self.last_frame = float("-inf")


class DevTap:
    QUEUE = 500             # items a slow client may be behind before it loses the oldest

    def __init__(self, redactor: Redactor, *, frames: int = 1200, lines: int = 10_000,
                 app: int = 1000, clock=time.time) -> None:
        self.redactor, self._clock = redactor, clock
        self._rings = {"frame": collections.deque(maxlen=frames),
                       "gamelog": collections.deque(maxlen=lines),
                       "app": collections.deque(maxlen=app)}
        self.streams: set[Subscriber] = set()
        self.dropped = 0
        self.perf = PerfMonitor()
        self.actions: set[str] = set()
        self.actions_status = "unavailable"
        self._loop: asyncio.AbstractEventLoop | None = None

    # ---- fed by the app (event loop thread) ----

    def frame(self, msg) -> None:
        self.redactor.learn(player_name_of(msg))
        self._add(("frame", self._clock(), msg))

    def handled(self, msg, seconds: float, unsupported) -> None:
        """After the app dealt with a frame."""
        self.perf.handled(msg, seconds, unsupported)

    def gamelog(self, lines) -> None:
        for line in lines:
            self.redactor.learn_from(line)
            self._add(("gamelog", self._clock(), line))

    def actions_listed(self, status: str, names) -> None:
        self.actions_status, self.actions = status, set(names)

    def app_record(self, at: float, level: str, logger: str, message: str) -> None:
        """From any thread (log records)."""
        item = ("app", at, (level, logger, message))
        self._rings["app"].append(item)
        loop = self._loop
        if loop is not None and self.streams and not loop.is_closed():
            loop.call_soon_threadsafe(self._offer_all, item)

    def _add(self, item) -> None:
        self._rings[item[0]].append(item)
        if self.streams:
            self._offer_all(item)

    # ---- subscribers ----

    def subscribe(self, kinds: set[str], hz: float | None = None) -> Subscriber:
        self._loop = asyncio.get_running_loop()
        sub = Subscriber(kinds, hz, self.QUEUE)
        self.streams.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self.streams.discard(sub)

    def _offer_all(self, item) -> None:
        for sub in self.streams:
            self.offer(sub, item)

    def offer(self, sub: Subscriber, item) -> None:
        if item[0] not in sub.kinds:
            return
        if item[0] == "frame" and sub.gap:
            now = time.monotonic()
            if now - sub.last_frame < sub.gap:
                return
            sub.last_frame = now
        if sub.queue.full():
            sub.queue.get_nowait()
            self.dropped += 1
        sub.queue.put_nowait(item)

    def close(self) -> None:
        """End every stream (None tells its handler to stop)."""
        for sub in self.streams:
            if sub.queue.full():
                sub.queue.get_nowait()
            sub.queue.put_nowait(None)

    # ---- reading ----

    def ring(self, kind: str) -> list:
        return list(self._rings[kind].copy())     # copy() is atomic: log threads append

    def record(self, item) -> dict:
        """The JSON form of an item, redacted. Safe in a worker thread."""
        kind, at, payload = item
        out = {"kind": kind, "t": round(at, 3)}
        if kind == "frame":
            data = json_format.MessageToDict(payload, preserving_proto_field_name=True)
            out["frame"] = self.redactor.frame(data, payload.DESCRIPTOR)
        elif kind == "gamelog":
            out["gamelog"] = self.redactor.text(payload, learn=False)
        elif kind == "app":
            out.update(level=payload[0], logger=payload[1],
                       message=self.redactor.text(payload[2], learn=False))
        else:
            out["state"] = self.redactor.snapshot(payload)
        return out

    @staticmethod
    def matches(record: dict, grep: str) -> bool:
        """Plain case-insensitive substring of the content, never a pattern."""
        if not grep:
            return True
        content = {k: v for k, v in record.items() if k not in ("kind", "t")}
        text = record.get("gamelog")
        if text is None:
            text = json.dumps(content, ensure_ascii=False)
        return grep.lower() in text.lower()

    def recent(self, items: list, grep: str, limit: int) -> list[dict]:
        """The last `limit` matching records of `items`, oldest first. For a worker thread."""
        found: list[dict] = []
        for item in reversed(sorted(items, key=lambda i: i[1])):     # equal times keep their order
            record = self.record(item)
            if self.matches(record, grep):
                found.append(record)
                if len(found) == limit:
                    break
        return found[::-1]


class TapHandler(logging.Handler):
    """Copies app log records into the tap."""

    def __init__(self, tap: DevTap, level: int = logging.DEBUG) -> None:
        super().__init__(level)
        self._tap = tap

    def emit(self, record: logging.LogRecord) -> None:
        if record.name == "aiohttp.access":       # request lines, with their URLs
            return
        try:
            self._tap.app_record(record.created, record.levelname, record.name,
                                 self.format(record))
        except Exception:  # noqa: BLE001 - logging must not raise
            self.handleError(record)


def capture_app_log(tap: DevTap) -> Callable[[], None]:
    """Send the app's log to the tap too, without changing what the console shows.
    Returns what stops it."""
    root = logging.getLogger()
    if not root.handlers:           # any handler silences Python's console fallback
        console = logging.StreamHandler()
        console.setLevel(logging.WARNING)
        root.addHandler(console)
    handler, scfm = TapHandler(tap), logging.getLogger("scfm")
    level = scfm.level
    root.addHandler(handler)
    scfm.setLevel(logging.INFO)

    def release() -> None:
        root.removeHandler(handler)
        scfm.setLevel(level)
    return release
