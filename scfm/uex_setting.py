"""The player's choice to use UEX or not (`<cache>/uex.json`), published as `uex`.

The gate itself is `UexDistances.enabled`: off, no lookup reaches the network. The services watch
the `uex` key, so that they stop or start again at once.
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)


def read_choice(path: Path | None, what: str = "UEX") -> bool:
    """On until the player says otherwise. A file that cannot be read stays off: they did choose.
    `what`: the setting's name in the log (the version check uses this too)."""
    if path is None:
        return True
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True
    except (OSError, ValueError) as error:
        log.warning("%s stays off: %s cannot be read (%s)", what, path.name, error)
        return False
    return isinstance(data, dict) and data.get("enabled") is True


def write_choice(path: Path, enabled: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".tmp")
    part.write_text(json.dumps({"enabled": enabled}), encoding="utf-8")
    part.replace(path)


class UexSetting:
    def __init__(self, hub, client, path: Path | None) -> None:
        self._hub, self._client, self._path = hub, client, path
        self._lock = asyncio.Lock()

    async def load(self) -> None:
        self._apply(await asyncio.to_thread(read_choice, self._path))

    async def set(self, enabled: bool) -> dict:
        """Applies at once, saved or not."""
        async with self._lock:
            self._apply(enabled)
            saved = True
            if self._path is not None:
                try:
                    await asyncio.to_thread(write_choice, self._path, enabled)
                except OSError as error:
                    log.warning("the UEX setting is not saved: %s", error)
                    saved = False
            return {"enabled": enabled, "saved": saved}

    def _apply(self, enabled: bool) -> None:
        self._client.enabled = enabled          # before the services hear about it
        self._hub.publish(uex={"enabled": enabled})
