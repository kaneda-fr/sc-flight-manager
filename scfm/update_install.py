"""Install an update when the player presses the button: download the installer of the release, check it, start it.

The installer then waits until SCFM has closed (LEDs off), replaces the files and starts SCFM again. Only for a copy
that the installer put there, on Windows; the zip is updated by hand.

The file comes from this project's releases on GitHub and must have the size and SHA-256 GitHub lists for it. That
catches a damaged or swapped download, not a release published by someone who took over the project's account.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import aiohttp

from scfm.ui import console

log = logging.getLogger(__name__)

NAME = "SCFM-Setup.exe"
MAX_BYTES = 300_000_000                     # 24 MB today
HOSTS = ("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")
# /relaunch is ours (packaging/scfm.iss). Problems are not silenced: the player must see them.
ARGUMENTS = ("/SILENT", "/NORESTART", "/relaunch=1")


class InstallFailed(Exception):
    """Why nothing was installed; the text is shown to the player."""


def is_installed(platform: str = sys.platform, frozen: bool | None = None, exe: Path | None = None) -> bool:
    """This copy was put there by the installer, which leaves its uninstaller beside the program."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    return bool(platform == "win32" and frozen and Path(exe or sys.executable).with_name("unins000.exe").exists())


def installer_of(releases, version: str) -> tuple[int, str] | None:
    """(size, SHA-256) of the installer of that version; None when there is none that can be checked."""
    for release in releases if isinstance(releases, list) else ():
        if not isinstance(release, dict) or release.get("tag_name") not in (version, f"v{version}"):
            continue
        assets = release.get("assets")
        for asset in assets if isinstance(assets, list) else ():
            if not isinstance(asset, dict) or asset.get("name") != NAME or asset.get("state") != "uploaded":
                continue
            size, digest = asset.get("size"), asset.get("digest")
            found = re.fullmatch(r"sha256:([0-9a-f]{64})", digest) if isinstance(digest, str) else None
            if found and type(size) is int and 0 < size <= MAX_BYTES:
                return size, found[1]
    return None


def clear(folder: Path) -> None:
    """Delete the installers of earlier updates. One still in use stays until the next launch."""
    for file in folder.glob("SCFM-Setup-*.exe*"):
        try:
            file.unlink()
        except OSError as error:
            log.info("an old installer stays: %s", error)


async def download(url: str, folder: Path, version: str, size: int, sha256: str, progress: Callable[[int], None],
                   *, hosts: tuple[str, ...] = HOSTS) -> Path:
    """The checked installer. InstallFailed otherwise, and nothing is left behind."""
    file = folder / f"SCFM-Setup-{version}.exe"
    part = file.with_name(file.name + ".part")
    try:
        await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
        await fetch(url, part, size, sha256, progress, hosts)
        await asyncio.to_thread(os.replace, part, file)
    except (aiohttp.ClientError, TimeoutError) as error:
        log.info("update download failed: %r", error)
        raise InstallFailed("The download stopped. Try again.") from None
    except OSError as error:
        log.warning("update not saved: %r", error)
        raise InstallFailed("The download could not be saved on this PC.") from None
    finally:
        await asyncio.to_thread(part.unlink, missing_ok=True)
    return file


async def fetch(url: str, part: Path, size: int, sha256: str, progress: Callable[[int], None],
                hosts: tuple[str, ...] = HOSTS,
                damaged: str = "The download is damaged or not the published file. Nothing was installed.") -> None:
    """Into `part`, which must end up with exactly this size and SHA-256; InstallFailed with the text to show
    otherwise (`damaged` when it is not that file). Network and disk errors are the caller's. Also used for the
    Price reader's files (scfm/ocr/models.py)."""
    seen, shown, digest = 0, 0, hashlib.sha256()
    timeout = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=30)      # slow lines may take minutes
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url, headers={"User-Agent": "sc-flight-manager"}) as reply:
            if reply.url.host not in hosts or (hosts is HOSTS and reply.url.scheme != "https"):
                raise InstallFailed("The download was sent to an unexpected address.")
            if reply.status != 200:
                raise InstallFailed(f"GitHub answered with error {reply.status}.")
            with await asyncio.to_thread(open, part, "wb") as out:
                async for block in reply.content.iter_chunked(1 << 18):
                    seen += len(block)
                    if seen > size:
                        break
                    digest.update(block)
                    await asyncio.to_thread(out.write, block)
                    if (percent := 100 * seen // size) > shown:
                        shown = percent
                        progress(percent)
    if seen != size or digest.hexdigest() != sha256:
        raise InstallFailed(damaged)


def start_installer(file: Path, *, popen=subprocess.Popen, lock=console) -> None:
    """Start it while SCFM still runs: it waits for the end of SCFM. OSError when Windows refuses, and then
    nothing has changed. The caller closes SCFM next."""
    # the packaged SCFM and the libraries it adds must not reach the installer, nor the SCFM it starts
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    lock.hand_over()
    try:
        popen([str(file), *ARGUMENTS], cwd=str(file.parent), env=env)
    except OSError:
        lock.take_back()
        raise
