"""Always-on session recordings (WP8): one file per live session, replayable anywhere.

    <cache>/recordings/<UTC yyyymmdd-hhmmss>.jsonl.gz

Line 1 is a header: {"format": "scfm-recording", "version": 2, "started_at": <iso>,
"schema": <base64 FileDescriptorSet of the loaded pool>}. Then {"t", "frame"} lines
(by field name) and {"t", "gamelog": "<line>"} lines. The event loop only puts items on a
bounded queue; a writer thread converts, compresses and writes. A full queue drops the
item and counts it, it never blocks the loop.

A recording holds the game's telemetry schema and session data: it stays local and is
git-ignored. Player names and ids are redacted from Game.log lines.
"""
from __future__ import annotations

import base64
import collections
import datetime as dt
import gzip
import json
import logging
import queue
import re
import threading
import time
from pathlib import Path

from google.protobuf import descriptor_pb2, json_format

from scfm.schema.pool import load_pool

log = logging.getLogger(__name__)

FORMAT = "scfm-recording"
VERSION = 2
MAX_BYTES = 200 * 1024 * 1024
KEEP = 10
QUEUE_SIZE = 20_000
BACKLOG_LINES = 20_000          # Game.log lines kept to seed a session that starts mid-game
FLUSH_EVERY = 256               # lines between gzip flushes (also flushed when idle)
SUFFIX = ".jsonl.gz"

_PLAYER = re.compile(r"\b(Player|PlayerId)\[[^\]]*\]")


def redact(line: str) -> str:
    """Player[name] -> Player[-], PlayerId[id] -> PlayerId[-]."""
    return _PLAYER.sub(lambda m: f"{m.group(1)}[-]", line)


def encode_schema(pool, response: str = "sc.game.telemetry.v1.TelemetryStreamResponse") -> str:
    """Base64 FileDescriptorSet: the file that defines the stream response and its imports."""
    seen: dict[str, descriptor_pb2.FileDescriptorProto] = {}

    def add(fd) -> None:
        if fd.name in seen:
            return
        proto = descriptor_pb2.FileDescriptorProto()
        fd.CopyToProto(proto)
        seen[fd.name] = proto
        for dep in fd.dependencies:
            add(dep)

    add(pool.FindMessageTypeByName(response).file)
    fds = descriptor_pb2.FileDescriptorSet(file=[seen[n] for n in sorted(seen)])
    return base64.b64encode(fds.SerializeToString()).decode("ascii")


def decode_schema(blob: str):
    """Rebuild a descriptor pool from `encode_schema` output."""
    fds = descriptor_pb2.FileDescriptorSet.FromString(base64.b64decode(blob))
    return load_pool({f.name: f for f in fds.file})


def make_header(pool, started_at: dt.datetime) -> dict:
    return {"format": FORMAT, "version": VERSION, "started_at": started_at.isoformat(),
            "schema": encode_schema(pool)}


def file_name(when: dt.datetime) -> str:
    return when.strftime("%Y%m%d-%H%M%S") + SUFFIX


def prune(directory: Path, keep: int) -> None:
    """Delete all but the `keep` newest recordings (names sort by time)."""
    files = sorted(p for p in directory.glob("*" + SUFFIX) if p.is_file())
    for old in files[:max(0, len(files) - keep)]:
        try:
            old.unlink()
        except OSError:
            log.warning("could not delete old recording %s", old)


class SessionWriter:
    """One recording file, written by its own thread. `put` never blocks."""

    def __init__(self, path: Path, pool, started_at: dt.datetime, *, keep: int | None = KEEP,
                 max_bytes: int = MAX_BYTES, queue_size: int = QUEUE_SIZE,
                 flush_every: int = FLUSH_EVERY) -> None:
        self.path = Path(path)
        self.bytes = 0
        self.dropped = 0
        self.full = False
        self.failed = False
        self._pool, self._started_at, self._keep = pool, started_at, keep
        self._max, self._flush_every = max_bytes, flush_every
        self._q: queue.Queue = queue.Queue(maxsize=queue_size)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="scfm-recorder", daemon=True)
        self._thread.start()

    def put(self, t: float, kind: str, payload) -> bool:
        try:
            self._q.put_nowait((t, kind, payload))
            return True
        except queue.Full:
            self.dropped += 1
            if self.dropped in (1, 10, 100, 1000) or self.dropped % 10_000 == 0:
                log.warning("recording queue full: %d item(s) dropped so far", self.dropped)
            return False

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    def close(self, wait: bool = True, timeout: float = 5.0) -> None:
        self._stop.set()
        if wait:
            self._thread.join(timeout)

    # ---- writer thread ----

    def _run(self) -> None:
        raw = gz = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self._keep is not None:
                prune(self.path.parent, max(0, self._keep - 1))     # room for this one
            raw = open(self.path, "wb")
            gz = gzip.GzipFile(fileobj=raw, mode="wb") if self.path.suffix == ".gz" else None
            out = gz or raw
            out.write((json.dumps(make_header(self._pool, self._started_at)) + "\n").encode())
            self._sync(raw, gz)
            pending = 0
            while True:
                try:
                    t, kind, payload = self._q.get(timeout=0.5)
                except queue.Empty:
                    if pending:
                        self._sync(raw, gz)
                        pending = 0
                    if self._stop.is_set():
                        break
                    continue
                if self.full:
                    continue
                if kind == "frame":
                    payload = json_format.MessageToDict(payload, preserving_proto_field_name=True)
                out.write((json.dumps({"t": t, kind: payload}) + "\n").encode())
                pending += 1
                if pending >= self._flush_every:
                    self._sync(raw, gz)
                    pending = 0
                    if self.bytes >= self._max:
                        self.full = True
                        log.warning("recording %s reached %d bytes: no longer growing",
                                    self.path.name, self.bytes)
            self._sync(raw, gz)
        except Exception:  # noqa: BLE001 - recording is best effort; the app goes on
            self.failed = True
            log.exception("recording to %s failed", self.path)
        finally:
            for f in (gz, raw):
                try:
                    if f is not None:
                        f.close()
                except Exception:  # noqa: BLE001
                    pass
            if self.dropped:
                log.warning("recording %s dropped %d item(s)", self.path.name, self.dropped)

    def _sync(self, raw, gz) -> None:
        if gz is not None:
            gz.flush()
        raw.flush()
        self.bytes = raw.tell()


class RecordingManager:
    """Starts a file when the link goes live after not being live, ends it when it drops."""

    def __init__(self, directory: Path, *, forced_path: Path | None = None,
                 clock=time.monotonic, now=lambda: dt.datetime.now(dt.timezone.utc),
                 keep: int = KEEP, max_bytes: int = MAX_BYTES, queue_size: int = QUEUE_SIZE,
                 flush_every: int = FLUSH_EVERY) -> None:
        self._dir, self._forced = Path(directory), forced_path
        self._clock, self._now = clock, now
        self._opts = {"max_bytes": max_bytes, "queue_size": queue_size, "flush_every": flush_every}
        self._keep = keep
        self._pool = None
        self._writer: SessionWriter | None = None
        self._closing: list[SessionWriter] = []     # stopped without waiting, still flushing
        self._t0 = 0.0
        self._last_name: str | None = None
        self._forced_done = False
        self._backlog: collections.deque[str] = collections.deque(maxlen=BACKLOG_LINES)

    def set_pool(self, pool) -> None:
        self._pool = pool

    # ---- fed by Core, on the loop thread ----

    def on_link(self, state: str) -> None:
        if state == "live":
            if self._writer is None and not (self._forced and self._forced_done):
                self._start()
        elif self._writer is not None and not self._forced:
            self._stop_writer(wait=False)

    def frame(self, msg) -> None:
        w = self._writer
        if w is not None:
            w.put(self._clock() - self._t0, "frame", msg)

    __call__ = frame

    def gamelog(self, line: str) -> None:
        line = redact(line)
        self._backlog.append(line)
        w = self._writer
        if w is not None:
            w.put(self._clock() - self._t0, "gamelog", line)

    def gamelog_reset(self) -> None:
        """The log restarted (new game session): lines kept for later sessions are stale."""
        self._backlog.clear()

    def status(self) -> dict:
        w = self._writer
        if w is None or w.failed:
            return {"state": "off", "file": None, "bytes": None}
        return {"state": "on", "file": w.path.name, "bytes": w.bytes}

    def close(self) -> None:
        """Stop the current writer and wait for every earlier one still flushing its file."""
        self._stop_writer(wait=True)
        closing, self._closing = self._closing, []
        for w in closing:
            w.close(wait=True, timeout=3.0)

    # ---- internals ----

    def _start(self) -> None:
        if self._pool is None:
            log.warning("link is live but no schema is loaded: not recording")
            return
        now = self._now()
        if self._forced:
            path, keep = self._forced, None
            self._forced_done = True
        else:
            name = file_name(now)
            if name == self._last_name:        # two sessions within one second
                name = name.replace(SUFFIX, "-2" + SUFFIX)
            self._last_name = name
            path, keep = self._dir / name, self._keep
        self._t0 = self._clock()
        self._writer = SessionWriter(path, self._pool, now, keep=keep, **self._opts)
        for line in self._backlog:           # contracts accepted before the link came up
            self._writer.put(0.0, "gamelog", line)

    def _stop_writer(self, *, wait: bool) -> None:
        w, self._writer = self._writer, None
        if w is not None:
            w.close(wait=wait, timeout=3.0)
            if not wait:
                self._closing = [c for c in self._closing if c.is_alive()] + [w]


# ---- reading ----

class RecordingError(Exception):
    pass


def open_recording(path: str | Path):
    """Text stream over a recording; gzip is detected by content, not by name."""
    path = Path(path)
    with open(path, "rb") as f:
        magic = f.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, encoding="utf-8")


def read_header(path: str | Path) -> dict | None:
    """The header of a v2 recording, or None for a v1 file (frames only)."""
    with open_recording(path) as fh:
        first = fh.readline()
    if not first.strip():
        return None
    try:
        rec = json.loads(first)
    except json.JSONDecodeError as e:
        raise RecordingError(f"{path}: not a recording ({e})") from e
    if not isinstance(rec, dict) or "format" not in rec:
        return None
    if rec["format"] != FORMAT:
        raise RecordingError(f"{path}: unknown recording format {rec['format']!r}")
    if rec.get("version") != VERSION:
        raise RecordingError(f"{path}: recording version {rec.get('version')!r} is not supported "
                             f"(this app reads version {VERSION})")
    return rec
