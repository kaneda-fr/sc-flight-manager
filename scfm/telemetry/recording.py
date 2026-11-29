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
                rec = json.loads(line)
                yield rec["t"], json_format.ParseDict(rec["frame"], cls())
