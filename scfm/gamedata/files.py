"""The game's files for dev mode: what the player's own computer may ask their PC for. Blocking: call it in a thread.

Only entries of the game's archive, by their name in it, and the pictures the player took in the game, by their
name alone: never a path on the PC. Encrypted entries are refused."""
from __future__ import annotations

import math
import os
import re
import stat
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from scfm.cargo import _read_json
from scfm.gamedata import archive, bases, shell_folder
from scfm.telemetry.profile import channel_root

USUAL = tuple(Path(drive, "Program Files", "Roberts Space Industries", "StarCitizen", "LIVE") for drive in ("C:/", "D:/"))


class NoGame(Exception):
    pass


# a picture's own name: no folder, no drive
PICTURE = re.compile(r"[\w .()-]{1,200}\.(?:jpe?g|png)", re.IGNORECASE)


class GameFiles:
    def __init__(self, exe: Callable[[], Path | None], cache: Path | None) -> None:
        self._exe, self._cache = exe, cache

    def exe(self) -> Path | None:
        return self._exe()

    def path(self) -> Path:
        """Data.p4k of the running game, else the one read last, else the usual folder."""
        exe, known = self._exe(), _read_json(self._cache) if self._cache else None
        last = known.get("archive") if isinstance(known, dict) else None
        last = Path(last[0]).parent if isinstance(last, list) and last and isinstance(last[0], str) else None
        for root in (channel_root(Path(exe)) if exe else None, last, *USUAL):
            if root is not None and (root / "Data.p4k").is_file():
                return root / "Data.p4k"
        raise NoGame

    def search(self, text: str, limit: int) -> list[dict]:
        return archive.search(self.path(), text, limit)

    def stream(self, name: str) -> Iterator:
        """Its size, then its bytes in pieces."""
        yield from archive.stream(self.path(), name)

    def bases(self) -> dict:
        got = bases.load(self.path().parent / "Bin64" / "StarCitizen.exe", self._cache)
        return {"error": got.error, "seconds": got.seconds, "bases": got.bases}

    def screenshots(self) -> list[tuple[Path, os.stat_result]]:
        """The pictures the player took in the game, newest first."""
        found = []
        try:
            for path in (self.path().parent / "ScreenShots").iterdir():
                if st := _picture(path):
                    found.append((path, st))
        except OSError:
            pass                                # no picture taken yet: no folder
        return sorted(found, key=lambda x: x[1].st_mtime, reverse=True)

    def screenshot(self, name: str) -> tuple[Path, int] | None:
        """One of them by its name, and its size."""
        path = self.path().parent / "ScreenShots" / name if PICTURE.fullmatch(name) else None
        st = _picture(path) if path else None
        return (path, st.st_size) if st else None


class PictureWatch:
    """New pictures in the game's folder, at next to no cost: Windows watches it and a look reads its flag. Where it
    cannot, a look asks the disk when the folder last changed. The folder is listed only on a change, and once a
    minute in case one was missed."""

    LIST_S, FIND_S = 60, 20

    def __init__(self, files, clock: Callable[[], float] = time.monotonic, watch: Callable = shell_folder.watch) -> None:
        self._files, self._clock, self._start = files, clock, watch
        self._watch = None
        self._exe = self._folder = self._changed = None
        self._found_at = self._listed_at = -math.inf

    def _find(self) -> Path | None:
        """Again only when another game was started, or now and then while there is none."""
        exe, now = self._files.exe(), self._clock()
        if exe != self._exe or self._folder is None and now - self._found_at >= self.FIND_S:
            self._exe, self._found_at = exe, now
            self.close()
            try:
                self._folder = self._files.path().parent / "ScreenShots"
            except NoGame:
                self._folder = None
        return self._folder

    def _moved(self, folder: Path) -> bool:
        try:
            if self._watch is not None:
                return self._watch.changed()
            self._watch = self._start(folder)
            if self._watch is not None:
                return True                     # what came before the watch began
            changed, self._changed = self._changed, os.stat(folder).st_mtime_ns
            return changed != self._changed
        except OSError:
            self.close()
            return False

    def close(self) -> None:
        """Let the folder go; the next look starts afresh."""
        self._changed = None
        if self._watch is not None:
            self._watch.close()
            self._watch = None

    def look(self, since: float, waiting: Iterable[str]) -> list[tuple[Path, os.stat_result]]:
        """Pictures taken since then when the folder changed, and always those in `waiting`. Blocking."""
        folder = self._find()
        if folder is None:
            return []
        names = set(waiting)
        if self._moved(folder) or self._clock() - self._listed_at >= self.LIST_S:
            self._listed_at = self._clock()
            try:
                with os.scandir(folder) as entries:     # Windows gives the dates with the names: no call per file
                    names |= {e.name for e in entries if PICTURE.fullmatch(e.name) and _recent(e, since)}
            except OSError:                     # no picture taken yet: no folder
                self.close()
        return [(folder / name, st) for name in names if (st := _picture(folder / name)) and st.st_mtime >= since]


def _recent(entry: os.DirEntry, since: float) -> bool:
    try:
        return entry.stat(follow_symlinks=False).st_mtime >= since
    except OSError:
        return False


def _picture(path: Path) -> os.stat_result | None:
    """What it is, if it is a picture; a link could point anywhere."""
    if not PICTURE.fullmatch(path.name):
        return None
    try:
        st = path.lstat()
    except OSError:
        return None
    return st if stat.S_ISREG(st.st_mode) else None
