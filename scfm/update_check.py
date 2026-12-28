"""Is there a newer SCFM? Asked at launch (a switch turns that off) and from a button, published as `update`.

GitHub's public list of releases is read, nothing more: SCFM never downloads or installs by itself, the
player gets the release page in their browser. Pre-releases count, since every release so far is one (and
GitHub's own "latest release" leaves them out).
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import webbrowser
from collections.abc import Awaitable, Callable
from pathlib import Path

import aiohttp

from scfm.uex_setting import read_choice, write_choice

log = logging.getLogger(__name__)

REPO = "kaneda-fr/sc-flight-manager"
RELEASES = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
PAGE = f"https://github.com/{REPO}/releases/tag/v"
TIMEOUT_S = 10
LAUNCH_DELAYS = (0, 60, 600)        # SCFM may start with Windows, before the network is up


class CheckFailed(Exception):
    """Why the newest version is not known; the text is shown to the player."""


def _numbers(text) -> tuple[int, int, int] | None:
    found = re.fullmatch(r"v?(\d{1,5})\.(\d{1,5})\.(\d{1,5})", text, re.ASCII) if isinstance(text, str) else None
    return tuple(map(int, found.groups())) if found else None


def newest(releases) -> tuple[int, int, int] | None:
    """The highest version number among the releases; None when there is none."""
    found = [_numbers(r.get("tag_name")) for r in (releases if isinstance(releases, list) else ())
             if isinstance(r, dict) and not r.get("draft")]
    return max(filter(None, found), default=None)


async def fetch_releases(url: str = RELEASES):
    """CheckFailed when GitHub cannot be read. The request says nothing about the player or the PC."""
    headers = {"User-Agent": "sc-flight-manager", "Accept": "application/vnd.github+json"}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as session:
            async with session.get(url, headers=headers) as reply:
                if reply.status in (403, 429):
                    raise CheckFailed("GitHub is refusing requests for now. Try again later.")
                if reply.status != 200:
                    raise CheckFailed(f"GitHub answered with error {reply.status}.")
                return await reply.json()
    except (aiohttp.ClientError, TimeoutError, ValueError) as error:
        log.info("version check failed: %r", error)
        raise CheckFailed("GitHub cannot be reached.") from None


class UpdateCheck:
    def __init__(self, hub, path: Path | None, current: str, *, fetch: Callable[[], Awaitable] = fetch_releases,
                 opener: Callable[[str], object] = webbrowser.open, clock: Callable[[], float] = time.time,
                 delays: tuple[float, ...] = LAUNCH_DELAYS) -> None:
        self._hub, self._path, self._fetch, self._opener = hub, path, fetch, opener
        self._clock, self._delays = clock, delays
        self._checking: asyncio.Task | None = None
        # state: unknown | checking | current | available | failed. A failure keeps an update already found.
        self._state = {"auto": True, "current": current, "state": "unknown", "latest": None, "at": None,
                       "message": None}

    async def load(self) -> None:
        self._publish(auto=await asyncio.to_thread(read_choice, self._path, "the version check at launch"))

    async def run(self) -> None:
        """The check at launch; tried again a few times only when it fails."""
        for delay in self._delays:
            await asyncio.sleep(delay)
            if not self._state["auto"] or self._state["state"] in ("current", "available"):
                return
            await self._check()

    async def op(self, op, value=None) -> dict:
        """What the page asks for: `check`, `open` the release page, or `auto` (true or false)."""
        if op == "check":
            return await self._check()
        if op == "open" and self._state["state"] == "available":
            await asyncio.to_thread(self._opener, PAGE + self._state["latest"])
            return dict(self._state)
        if op == "auto" and isinstance(value, bool):
            return await self._set_auto(value)
        raise ValueError("expected check, open (once an update is found) or auto with true|false")

    async def _set_auto(self, auto: bool) -> dict:
        self._publish(auto=auto)            # applies at once, saved or not
        saved = True
        if self._path is not None:
            try:
                await asyncio.to_thread(write_choice, self._path, auto)
            except OSError as error:
                log.warning("the version check setting is not saved: %s", error)
                saved = False
        return {**self._state, "saved": saved}

    async def _check(self) -> dict:
        if self._checking is None or self._checking.done():       # a second press joins the first
            before = self._state["state"]
            self._publish(state="checking", message=None)
            self._checking = asyncio.create_task(self._ask(before))
        return await asyncio.shield(self._checking)

    async def _ask(self, before: str) -> dict:
        try:
            latest, mine = newest(await self._fetch()), _numbers(self._state["current"])
            if latest is None:
                raise CheckFailed("GitHub lists no version.")
            if mine is None:
                raise CheckFailed("This copy of SCFM has no version number to compare.")
        except CheckFailed as error:
            self._publish(state="available" if before == "available" else "failed", message=str(error))
        except Exception:       # never stay on "checking"
            log.exception("version check failed")
            self._publish(state="available" if before == "available" else "failed", message="The check failed.")
        else:
            self._publish(state="available" if latest > mine else "current",
                          latest=".".join(map(str, latest)), at=self._clock())
        return dict(self._state)

    def _publish(self, **changes) -> None:
        self._state = {**self._state, **changes}
        self._hub.publish(update=self._state)
