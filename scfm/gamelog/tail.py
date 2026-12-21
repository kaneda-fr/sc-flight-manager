"""Offset-based incremental reader for Game.log. Blocking: call it through asyncio.to_thread."""
from __future__ import annotations

import os
from pathlib import Path

MAX_READ = 8_000_000      # bytes per poll; a long log is caught up over several polls


class LogTail:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._offset = 0
        self._partial = b""
        self._identity: tuple | None = None
        self.behind = False      # the last poll stopped before the end of the file

    def poll(self) -> tuple[list[str], bool]:
        """(new complete lines, reset). reset is True when the file was truncated or replaced
        (the game restarted): the caller drops what it built and the lines come from offset 0.
        OSError (missing, locked) propagates."""
        st = os.stat(self.path)
        identity = (st.st_dev, st.st_ino)
        reset = False
        if self._identity is not None and (identity != self._identity or st.st_size < self._offset):
            reset = True
            self._offset, self._partial = 0, b""
        self._identity = identity
        self.behind = st.st_size - self._offset > MAX_READ
        if st.st_size <= self._offset:
            return [], reset
        with open(self.path, "rb") as f:
            f.seek(self._offset)
            data = f.read(min(st.st_size - self._offset, MAX_READ))
        self._offset += len(data)
        buf = self._partial + data
        *complete, self._partial = buf.split(b"\n")
        return [raw.decode("utf-8", "replace").rstrip("\r") for raw in complete], reset

    def skip_to_end(self) -> None:
        """Forget what is in the file now: the next poll returns only lines written after
        this call. OSError propagates."""
        st = os.stat(self.path)
        self._identity = (st.st_dev, st.st_ino)
        self._offset, self._partial = st.st_size, b""
