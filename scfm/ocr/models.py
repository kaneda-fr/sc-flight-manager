"""The Price reader's two model files (price reader design, "Models: downloaded once").

They are fetched from this project's own release, once: a file of the right size and SHA-256 is never fetched again.
The installer may have put them there first (packaging/scfm.iss).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import aiohttp

from scfm.update_install import HOSTS, InstallFailed, fetch

log = logging.getLogger(__name__)

BASE = "https://github.com/kaneda-fr/sc-flight-manager/releases/download/ocr-models-1/"


@dataclass(frozen=True)
class Model:
    name: str
    size: int
    sha256: str


FILES = (Model("PP-OCRv6_det_small.onnx", 9929594,
               "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f"),
         Model("PP-OCRv6_rec_small.onnx", 21234383,
               "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884"))


class DownloadFailed(Exception):
    """Why the files are not there; the text is shown to the player."""


def _sized(path: Path, size: int) -> bool:
    try:
        return path.stat().st_size == size
    except OSError:
        return False


def installed(folder: Path, files: tuple[Model, ...] = FILES) -> bool:
    """Both are there with the right size. Cheap: no hashing."""
    return all(_sized(folder / m.name, m.size) for m in files)


def _right(path: Path, model: Model) -> bool:
    if not _sized(path, model.size):
        return False
    try:
        with open(path, "rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest() == model.sha256
    except OSError:
        return False


def verify(folder: Path, files: tuple[Model, ...] = FILES) -> bool:
    """Both are the published files. A wrong one is deleted and counts as missing. Blocking."""
    good = True
    for model in files:
        path = folder / model.name
        if not _right(path, model):
            good = False
            try:
                path.unlink()
                log.warning("%s was not the published file: deleted", model.name)
            except FileNotFoundError:
                pass
            except OSError as error:
                log.warning("%s is not the published file and stays: %s", model.name, type(error).__name__)
    return good


def remove(folder: Path, files: tuple[Model, ...] = FILES) -> None:
    """OSError when a file cannot be deleted. Blocking."""
    for model in files:
        for name in (model.name, model.name + ".part"):
            (folder / name).unlink(missing_ok=True)


async def download(folder: Path, progress: Callable[[int], None], *, base: str = BASE,
                   hosts: tuple[str, ...] = HOSTS, files: tuple[Model, ...] = FILES) -> None:
    """Fetch what is missing or wrong. `progress` gets the percent over all files. DownloadFailed otherwise."""
    total = sum(m.size for m in files)
    done, shown = 0, 0

    def report(bytes_done: int) -> None:
        nonlocal shown
        if (percent := 100 * bytes_done // total) > shown:
            shown = percent
            progress(percent)

    try:
        await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
        for model in files:
            path = folder / model.name
            if not await asyncio.to_thread(_right, path, model):
                part = path.with_name(path.name + ".part")
                try:
                    await fetch(base + model.name, part, model.size, model.sha256,
                                lambda p, at=done, size=model.size: report(at + size * p // 100), hosts,
                                damaged="The download is damaged or not the published file. Try again.")
                    await asyncio.to_thread(os.replace, part, path)
                finally:
                    await asyncio.to_thread(part.unlink, missing_ok=True)
            done += model.size
            report(done)
    except InstallFailed as error:          # the shared download's own refusals
        raise DownloadFailed(str(error)) from None
    except (aiohttp.ClientError, TimeoutError) as error:
        log.info("price reader download failed: %r", error)
        raise DownloadFailed("The download stopped. Try again.") from None
    except OSError as error:
        log.warning("price reader files not saved: %s", type(error).__name__)
        raise DownloadFailed("The download could not be saved on this PC.") from None
