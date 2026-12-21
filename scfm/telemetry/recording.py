"""Record and replay telemetry frames as JSONL.

Frames are stored by field *name*, so a recording stays readable after the game
renumbers fields in a patch, and tests and the UI can replay a session offline.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from google.protobuf import json_format

from scfm.schema.pool import message_class

log = logging.getLogger(__name__)

RESPONSE = "sc.game.telemetry.v1.TelemetryStreamResponse"

# The game sends FLT_MAX for "no reading" (design doc §2.6). MessageToDict prints
# it as 3.4028235e+38, the shortest decimal that rounds back to it as a float32,
# but read as a float64 that is just above FLT_MAX, and ParseDict rejects it as
# too large. Anything that close to FLT_MAX was FLT_MAX: snap it back.
_FLT_MAX = 3.4028234663852886e38
_FLT_MAX_PRINTED = 3.4028235e38


def _snap_flt_max(value: float) -> float:
    if _FLT_MAX < abs(value) <= _FLT_MAX_PRINTED:
        return _FLT_MAX if value > 0 else -_FLT_MAX
    return value


class Recorder:
    """Callable sink for `TelemetryClient.on_frame`; one JSON line per frame."""

    def __init__(self, path: str | Path, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock, self._t0 = clock, clock()
        self._fh = open(path, "w", encoding="utf-8")

    def __call__(self, msg) -> None:
        line = {"t": self._clock() - self._t0,
                "frame": json_format.MessageToDict(msg, preserving_proto_field_name=True)}
        self._fh.write(json.dumps(line) + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> Recorder:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def replay_events(path: str | Path, pool) -> Iterator[tuple[float, str, object]]:
    """Yield `(seconds_since_start, "frame", message)` and `(t, "gamelog", line)` in file
    order. The v2 header is skipped; a truncated or damaged tail ends the stream."""
    from scfm.telemetry.session import open_recording    # session imports schema, not us
    cls = message_class(pool, RESPONSE)
    try:
        with open_recording(path) as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line, parse_float=lambda text: _snap_flt_max(float(text)))
                except json.JSONDecodeError:
                    log.warning("recording %s: damaged line, stopping there", path)
                    return
                if "format" in rec:
                    continue
                if "frame" in rec:
                    yield rec["t"], "frame", json_format.ParseDict(rec["frame"], cls())
                elif "gamelog" in rec:
                    yield rec["t"], "gamelog", rec["gamelog"]
    except EOFError:
        log.warning("recording %s is truncated (the app stopped mid-write)", path)


def replay(path: str | Path, pool) -> Iterator[tuple[float, object]]:
    """Yield `(seconds_since_start, message)` for each recorded frame."""
    for t, kind, payload in replay_events(path, pool):
        if kind == "frame":
            yield t, payload
