"""Record and replay telemetry frames as JSONL.

Frames are stored by field *name*, so a recording stays readable after the game
renumbers fields in a patch, and tests and the UI can replay a session offline.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from google.protobuf import json_format

from scfm.schema.pool import message_class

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


def replay(path: str | Path, pool) -> Iterator[tuple[float, object]]:
    """Yield `(seconds_since_start, message)` for each recorded frame."""
    cls = message_class(pool, RESPONSE)
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rec = json.loads(line, parse_float=lambda text: _snap_flt_max(float(text)))
                yield rec["t"], json_format.ParseDict(rec["frame"], cls())
