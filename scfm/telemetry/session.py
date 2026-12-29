"""Always-on session recordings (WP8): one file per live session, replayable anywhere.

    <cache>/recordings/<UTC yyyymmdd-hhmmss>.jsonl.gz

Line 1 is a header: {"format": "scfm-recording", "version": 2, "started_at": <iso>,
"schema": <base64 FileDescriptorSet of the loaded pool>}. Then {"t", "frame"} lines
(by field name) and {"t", "gamelog": "<line>"} lines. The event loop only puts items on a
bounded queue; a writer thread converts, compresses and writes. A full queue drops the
item and counts it, it never blocks the loop.

Every frame and every Game.log line is kept. The writer closes a file at SEGMENT_BYTES and
opens the next; each segment carries the schema, the matched-line backlog and the last
tracked contract details, so it replays alone. All recordings together stay under a total
limit, the oldest going first.

A recording holds the game's telemetry schema and session data: it stays local and is
git-ignored. Player names, ids and IP addresses are redacted (see redact.py) before
anything is written.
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
from scfm.telemetry.redact import Redactor

log = logging.getLogger(__name__)

FORMAT = "scfm-recording"
VERSION = 2
SEGMENT_BYTES = 100 * 1024 * 1024       # compressed; then the next file opens
TOTAL_BYTES = 5 * 1024 ** 3             # all recordings together
QUEUE_SIZE = 20_000
BACKLOG_LINES = 20_000          # matched Game.log lines kept to seed a later file
FLUSH_EVERY = 256               # lines between gzip flushes (also flushed when idle)
SUFFIX = ".jsonl.gz"
NAME_RE = re.compile(r"([0-9]{8}-[0-9]{6})(?:-([0-9]+))?\.jsonl\.gz")


def redact(line: str) -> str:
    """One line on its own: the known forms of handles, ids and addresses -> "-"."""
    return Redactor().text(line)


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
            "redacted": True, "schema": encode_schema(pool)}


def file_name(when: dt.datetime, number: int = 1) -> str:
    return when.strftime("%Y%m%d-%H%M%S") + ("" if number == 1 else f"-{number}") + SUFFIX


def recordings(directory: Path) -> list[Path]:
    """The recorder's own files in `directory`, oldest first."""
    found = []
    for p in Path(directory).glob("*" + SUFFIX):
        m = NAME_RE.fullmatch(p.name)
        if m and p.is_file():
            found.append(((m[1], int(m[2] or 1)), p))
    return [p for _, p in sorted(found)]


def prune(current: Path, total_limit: int) -> None:
    """Delete the oldest recordings until all fit in `total_limit`; never `current`."""
    sizes = []
    for p in recordings(current.parent):
        try:
            sizes.append((p, p.stat().st_size))
        except OSError:
            pass
    total = sum(size for _, size in sizes)
    for path, size in sizes:
        if total <= total_limit:
            return
        if path == current:
            continue
        try:
            path.unlink()
            total -= size
        except OSError:
            log.warning("could not delete old recording %s", path)


class SessionWriter:
    """One recording, written by its own thread. `put` never blocks.

    With `segment_bytes` it moves to a new file in the same folder when one is full, and
    with `total_limit` it prunes that folder. With `max_bytes` one file stops growing."""

    def __init__(self, path: Path, pool, started_at: dt.datetime, *, seed=(),
                 redactor: Redactor | None = None, max_bytes: int | None = None,
                 segment_bytes: int | None = None, total_limit: int | None = None,
                 epoch: int = 0, now=lambda: dt.datetime.now(dt.timezone.utc),
                 queue_size: int = QUEUE_SIZE, flush_every: int = FLUSH_EVERY) -> None:
        self.path = Path(path)
        self.bytes = 0
        self.dropped = 0
        self.full = False
        self.failed = False
        self._pool, self._started_at, self._now = pool, started_at, now
        self._max, self._segment, self._total = max_bytes, segment_bytes, total_limit
        self._flush_every = flush_every
        self._redactor = redactor or Redactor()
        self._epoch = epoch
        # both belong to the writer thread: what a later file needs to replay alone
        self._backlog: collections.deque[str] = collections.deque(seed, maxlen=BACKLOG_LINES)
        self._contract: dict | None = None
        self._raw = self._gz = None
        self._pending = 0
        self._t0 = 0.0
        self._seeded = False
        self._q: queue.Queue = queue.Queue(maxsize=queue_size)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="scfm-recorder", daemon=True)
        self._thread.start()

    def put(self, t: float, kind: str, payload, epoch: int | None = None) -> bool:
        """kind: "frame" (a message), "gamelog" (a matched line) or "gamelogs" (a list of
        (line, matched), one item of the queue whatever its length)."""
        try:
            self._q.put_nowait((t, kind, payload, self._epoch if epoch is None else epoch))
            return True
        except queue.Full:
            lost = len(payload) if kind == "gamelogs" else 1
            before, self.dropped = self.dropped, self.dropped + lost
            if before == 0 or before // 10_000 != self.dropped // 10_000:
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
        try:
            self._open(self.path)
            while True:
                try:
                    item = self._q.get(timeout=0.5)
                except queue.Empty:
                    if self._pending:
                        self._flush()
                    if self._stop.is_set() and self._q.empty():     # items may have come since the wait ended
                        break
                    continue
                self._handle(*item)
            if not self._seeded:
                self._seed()
            self._sync()
        except Exception:  # noqa: BLE001 - recording is best effort; the app goes on
            self.failed = True
            log.exception("recording to %s failed", self.path)
        finally:
            self._close_file()
            if self.dropped:
                log.warning("recording %s dropped %d item(s)", self.path.name, self.dropped)

    def _handle(self, t: float, kind: str, payload, epoch: int) -> None:
        if epoch != self._epoch:            # a new game session: what was kept is stale
            self._epoch = epoch
            self._backlog.clear()
            self._contract = None
        if kind == "frame":
            data = json_format.MessageToDict(payload, preserving_proto_field_name=True)
            data = self._redactor.frame(data, payload.DESCRIPTOR)
            if not self._seeded:            # after the frame: it may teach the handle
                self._seed()
            state = (data.get("actor") or {}).get("state") or {}
            if (state.get("tracked_contract") or {}).get("details") is not None:
                self._contract = data       # before writing: this frame may fill the segment
            self._write(t, "frame", data)
            return
        if not self._seeded:
            self._seed()
        for line, matched in payload if kind == "gamelogs" else ((payload, True),):
            line = self._redactor.text(line)
            if matched and self._segment is not None:
                self._backlog.append(line)
            self._write(t, "gamelog", line)

    def _open(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        rotating = self._segment is not None or self._total is not None
        number = 1
        while True:
            try:
                self._raw = open(path, "xb" if rotating else "wb")
                break
            except FileExistsError:         # two files within one second
                number += 1
                stem = NAME_RE.fullmatch(path.name)
                path = path.with_name(f"{stem[1] if stem else path.name}-{number}{SUFFIX}")
        self.path = path
        self._gz = gzip.GzipFile(fileobj=self._raw, mode="wb") if path.suffix == ".gz" else None
        self._line(make_header(self._pool, self._started_at))
        self._sync()

    def _seed(self) -> None:
        self._seeded = True
        for line in self._backlog:
            self._line({"t": 0.0, "gamelog": self._redactor.text(line)})
        if self._contract is not None:
            self._line({"t": 0.0, "frame": self._contract})

    def _line(self, record: dict) -> None:
        (self._gz or self._raw).write((json.dumps(record) + "\n").encode())

    def _write(self, t: float, kind: str, payload) -> None:
        if self.full:
            return
        self._line({"t": max(0.0, t - self._t0), kind: payload})
        self._pending += 1
        if self._pending >= self._flush_every:
            self._flush(t)

    def _flush(self, t: float | None = None) -> None:
        """Flush, then apply the limits. A new segment only opens after a written item."""
        self._sync()
        if self._max is not None and self.bytes >= self._max and not self.full:
            self.full = True
            log.warning("recording %s reached %d bytes: no longer growing",
                        self.path.name, self.bytes)
        if t is not None and self._segment is not None and self.bytes >= self._segment:
            self._close_file()
            self._t0 = t
            self._started_at = self._now()
            self._open(self.path.parent / file_name(self._started_at))
            self._seed()
        if self._total is not None:
            prune(self.path, self._total)

    def _sync(self) -> None:
        if self._gz is not None:
            self._gz.flush()
        self._raw.flush()
        self.bytes = self._raw.tell()
        self._pending = 0

    def _close_file(self) -> None:
        for f in (self._gz, self._raw):
            try:
                if f is not None:
                    f.close()
            except Exception:  # noqa: BLE001
                pass
        self._gz = self._raw = None


class RecordingManager:
    """Starts a file when the link goes live after not being live, ends it when it drops."""

    def __init__(self, directory: Path, *, forced_path: Path | None = None,
                 clock=time.monotonic, now=lambda: dt.datetime.now(dt.timezone.utc),
                 total_limit: int = TOTAL_BYTES, segment_bytes: int = SEGMENT_BYTES,
                 redactor: Redactor | None = None, queue_size: int = QUEUE_SIZE,
                 flush_every: int = FLUSH_EVERY) -> None:
        self._dir, self._forced = Path(directory), forced_path
        self._clock, self._now = clock, now
        self._total = total_limit
        # half at most: the limit can then delete a segment and still keep some history
        self._segment = max(1, min(segment_bytes, total_limit // 2))
        self.redactor = redactor or Redactor()
        self._opts = {"queue_size": queue_size, "flush_every": flush_every}
        self._pool = None
        self._writer: SessionWriter | None = None
        self._closing: list[SessionWriter] = []     # stopped without waiting, still flushing
        self._t0 = 0.0
        self._forced_done = False
        self._dropped = 0                           # by writers already stopped
        self._epoch = 0
        self._backlog: collections.deque[str] = collections.deque(maxlen=BACKLOG_LINES)

    def set_pool(self, pool) -> None:
        self._pool = pool

    @property
    def dropped(self) -> int:
        return self._dropped + (self._writer.dropped if self._writer is not None else 0)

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
            w.put(self._clock() - self._t0, "frame", msg, self._epoch)

    __call__ = frame

    def gamelog(self, line: str, matched: bool = True) -> None:
        self.gamelog_batch([(line, matched)])

    def gamelog_batch(self, lines: list[tuple[str, bool]]) -> None:
        """(line, matched) pairs. Lines are kept raw in memory; the writer redacts them."""
        self._backlog.extend(line for line, matched in lines if matched)
        w = self._writer
        if w is not None:
            w.put(self._clock() - self._t0, "gamelogs", lines, self._epoch)
        else:
            for line, _ in lines:       # a login line may be the only place naming the player
                self.redactor.learn_from(line)

    def gamelog_reset(self) -> None:
        """The log restarted (new game session): lines kept for later sessions are stale."""
        self._backlog.clear()
        self._epoch += 1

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
            path, limits = self._forced, {"max_bytes": self._total}
            self._forced_done = True
        else:
            path = self._dir / file_name(now)
            limits = {"segment_bytes": self._segment, "total_limit": self._total}
        self._t0 = self._clock()
        self._writer = SessionWriter(path, self._pool, now, seed=list(self._backlog),
                                     redactor=self.redactor, epoch=self._epoch, now=self._now,
                                     **limits, **self._opts)

    def _stop_writer(self, *, wait: bool) -> None:
        w, self._writer = self._writer, None
        if w is not None:
            self._dropped += w.dropped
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
