"""The game's files for dev mode: what the player's own computer may ask their PC for. Blocking: call it in a thread.

Only entries of the game's archive, by their name in it, and the pictures the player took in the game, by their
name alone: never a path on the PC. Encrypted entries are refused."""
from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable, Iterator
from pathlib import Path

from scfm.cargo import _read_json
from scfm.gamedata import archive, bases
from scfm.telemetry.profile import channel_root

USUAL = tuple(Path(drive, "Program Files", "Roberts Space Industries", "StarCitizen", "LIVE") for drive in ("C:/", "D:/"))


class NoGame(Exception):
    pass


# a picture's own name: no folder, no drive
PICTURE = re.compile(r"[\w .()-]{1,200}\.(?:jpe?g|png)", re.IGNORECASE)


class GameFiles:
    def __init__(self, exe: Callable[[], Path | None], cache: Path | None) -> None:
        self._exe, self._cache = exe, cache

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


def _picture(path: Path) -> os.stat_result | None:
    """What it is, if it is a picture; a link could point anywhere."""
    if not PICTURE.fullmatch(path.name):
        return None
    try:
        st = path.lstat()
    except OSError:
        return None
    return st if stat.S_ISREG(st.st_mode) else None
