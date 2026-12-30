"""Pictures are read in a child process: the engine takes about 600 MB and only gives it back when its process ends.

The child is this program started with `--read-pictures <model folder>` (scfm/__main__.py). One JSON line in,
{"path", "commodities"}, one out, {"side", "rows", "missed"} or {"error": type name}; {"check": true} answers
{"ok": true} once the engine's code loads (tools/smoke_package.py). It leaves when its input closes, so it never
outlives SCFM. This module imports neither numpy nor onnxruntime: SCFM imports it too.
"""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import os
import subprocess
import sys
from pathlib import Path

ARGUMENT = "--read-pictures"
TIMEOUT_S = 60          # for one picture, the models' load included
_LEAVE_S = 3


@dataclasses.dataclass(frozen=True)
class Row:
    side: str | None
    name: str
    commodity: str | None
    scu: int | None
    price: int | None
    sure: bool


@dataclasses.dataclass(frozen=True)
class Reading:
    side: str | None
    rows: tuple[Row, ...]
    missed: int


class EngineFailed(Exception):
    """The child or its engine does not start."""


class ReadFailed(Exception):
    """This picture could not be read; the argument is the error's type name."""


class Closed(Exception):
    """The child was closed while the picture was being read."""


def command(folder: Path) -> list[str]:
    own = [] if getattr(sys, "frozen", False) else ["-m", "scfm"]
    return [sys.executable, *own, ARGUMENT, str(folder)]


class Child:
    """SCFM's side. One `read` at a time; `close` may come at any moment."""

    def __init__(self, folder: Path, *, command: list[str] | None = None, timeout: float = TIMEOUT_S) -> None:
        self._folder, self._command, self._timeout = folder, command, timeout
        self.process: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()         # starting and closing
        self._closings = 0
        self._reading = False

    async def read(self, path: Path, commodities: list[str]) -> Reading:
        closings = self._closings
        try:
            process = await self._running(closings)
            self._reading = True
            process.stdin.write(json.dumps({"path": str(path), "commodities": commodities}).encode() + b"\n")
            async with asyncio.timeout(self._timeout):
                await process.stdin.drain()
                reply = await _reply(process.stdout)
            if "error" in reply:
                if reply.get("start"):
                    raise EngineFailed(reply["error"])
                raise ReadFailed(reply["error"])
            return Reading(reply["side"], tuple(Row(**row) for row in reply["rows"]), reply["missed"])
        except (OSError, ValueError, TypeError, KeyError, TimeoutError) as error:
            if closings != self._closings:
                raise Closed from None
            await self.close()              # dead, hung or talking nonsense: a new one next time
            raise ReadFailed(type(error).__name__) from None
        finally:
            self._reading = False

    async def _running(self, closings: int) -> asyncio.subprocess.Process:
        async with self._lock:
            if closings != self._closings:
                raise Closed
            if self.process is None or self.process.returncode is not None:
                flags = (subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
                         if sys.platform == "win32" else 0)         # the game comes first
                try:
                    self.process = await asyncio.create_subprocess_exec(
                        *(self._command or command(self._folder)), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL, creationflags=flags, limit=1 << 22)
                except OSError as error:
                    raise EngineFailed(type(error).__name__) from None
            return self.process

    async def close(self) -> None:
        """End the child and wait for it: it then holds none of the program's or the models' files."""
        self._closings += 1
        async with self._lock:
            process, self.process = self.process, None
            if process is None:
                return
            if not self._reading:
                process.stdin.close()       # it leaves by itself
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(process.wait(), _LEAVE_S)
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
            await process.wait()


async def _reply(stream: asyncio.StreamReader) -> dict:
    """The next JSON object line: anything a library printed is passed over. ValueError at the end."""
    while line := await stream.readline():
        if line.startswith(b"{"):
            return json.loads(line)
    raise ValueError("the reader ended")


# ---- the child ----

def _pipe(number: int):
    """Standard input (0) or output (1) in bytes. The windowed program may have no sys.stdin: take the pipe's
    handle from Windows then."""
    stream = (sys.stdin, sys.stdout)[number]
    if stream is not None:
        return stream.buffer
    import ctypes
    import msvcrt
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetStdHandle.restype = wintypes.HANDLE
    handle = kernel32.GetStdHandle(wintypes.DWORD(-10 - number))
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY if number == 0 else 0), "rb" if number == 0 else "wb")


def _answer(request: dict, folder: Path, engines: list) -> dict:
    starting = True
    try:
        from scfm.ocr.engine import Engine
        from scfm.ocr.terminal import read_picture
        if request.get("check"):
            return {"ok": True}
        if not engines:
            engines.append(Engine(folder, threads=2))
        starting = False
        reading = read_picture(Path(request["path"]), engines[0], request["commodities"])
        return dataclasses.asdict(reading)
    except Exception as error:  # noqa: BLE001 - the type only: a message may name the file
        return {"error": type(error).__name__, "start": starting}


def run(arguments: list[str]) -> int:
    """The child's whole life. Nothing is raised: the windowed program would show a dialog."""
    try:
        folder = Path(arguments[0])
        requests, replies = _pipe(0), _pipe(1)
        sys.stdout = open(os.devnull, "w")          # noqa: SIM115 - a library's print must not reach the pipe
        if sys.platform != "win32":
            os.nice(10)
        engines: list = []
        for line in requests:
            replies.write(json.dumps(_answer(json.loads(line), folder, engines)).encode() + b"\n")
            replies.flush()
    except BaseException:  # noqa: BLE001 - SCFM sees the child end and says so
        return 1
    return 0
