"""Mission type: a UI hint guessed from the contract text, with a per-contract override.

The telemetry has no contract type, so this is not a schema field and the "degrade, don't
remap" rule does not apply. Keywords are English only; any other game language falls
through to "other". Overrides are saved in `<cache>/missions.json` off the event loop.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

MISSION_TYPES = ("bounty", "cargo", "delivery", "mining", "salvage", "rescue", "other")
MAX_OVERRIDES = 200

# (type, keywords): a keyword matches at the start of a word, so "kill" finds "killing"
# but "mine" does not find "determine".
_KEYWORDS = (
    ("bounty", ("bounty", "eliminate", "kill", "assassinat", "neutraliz", "wanted")),
    ("cargo", ("haul", "cargo", "freight", "transport", "supply run")),
    ("delivery", ("deliver", "courier", "package", "parcel")),
    ("mining", ("mining", "mine", "mines", "ore", "ores", "extract")),
    ("salvage", ("salvage", "wreck", "derelict", "scrap")),
    ("rescue", ("rescue", "recover", "retriev", "search and")),
)
_WHOLE_WORD = {"mine", "mines", "ore", "ores"}
_PATTERNS = tuple(
    (kind, re.compile(r"\b(?:" + "|".join(
        re.escape(w) + (r"\b" if w in _WHOLE_WORD else "") for w in words) + ")", re.I))
    for kind, words in _KEYWORDS)


def _match(text: str | None) -> str | None:
    if not text:
        return None
    return next((kind for kind, pattern in _PATTERNS if pattern.search(text)), None)


def classify(title: str | None, objective: str | None) -> str | None:
    """The title is tried first, then the objective. None when nothing matches."""
    return _match(title) or _match(objective)


def resolve(title: str | None, objective: str | None, override: str | None) -> tuple[str, str]:
    """(type, source) with source "override" | "title" | "default"."""
    if override in MISSION_TYPES:
        return override, "override"
    guess = classify(title, objective)
    return (guess, "title") if guess else ("other", "default")


# Hauling objectives as the HUD writes them, e.g. "Deliver 0/46 SCU of Waste to Area18" or
# "Collect 12/46 SCU of Waste from Port Tressler" (format seen in CIG's telemetry viewer and in
# community tools). 4.x/5.0 contracts group them: "Collect Quartz from <place>." (no count),
# then "Deliver 0/127 SCU to <place>." (no commodity) under it (seen in a contract in game).
# English only, like the keywords; anything else gives None.
_NUM = r"(\d[\d,]*(?:\.\d+)?)"
_SCU = re.compile(_NUM + r"\s*/\s*" + _NUM + r"\s*SCU\b", re.I)
_HAUL = re.compile(r"\b(deliver|collect)\s+" + _NUM + r"\s*/\s*" + _NUM + r"\s*SCU\b"
                   r"(?:\s+of\s+(.+?))?(?:\s+(?:to|from)\s+(.+?))?\s*\.?\s*$", re.I)
# Anchored, and the goods cannot start with a number, so prose and "3/5 boxes" do not match.
_COLLECT = re.compile(r"^\s*collect\s+(?!\d)(.+?)\s+from\s+(.+?)\s*\.?\s*$", re.I)


def _number(text: str) -> float:
    value = float(text.replace(",", ""))
    return int(value) if value == int(value) else value


def scu_progress(text: str | None) -> dict | None:
    """{done, total, action, commodity, place} from a hauling objective, else None.
    action is "deliver" | "collect" | None; commodity and place are None when not written;
    done and total are None for a "Collect <goods> from <place>" line, which counts nothing."""
    if not text:
        return None
    haul = _HAUL.search(text)
    if haul:
        verb, done, total, commodity, place = haul.groups()
        action = verb.lower()
    else:
        plain = _SCU.search(text)
        if plain is None:
            collect = _COLLECT.match(text)
            if collect is None:
                return None
            return {"done": None, "total": None, "action": "collect",
                    "commodity": collect.group(1).strip(), "place": collect.group(2).strip()}
        (done, total), action, commodity, place = plain.groups(), None, None, None
    done, total = _number(done), _number(total)
    if total <= 0:
        return None
    return {"done": done, "total": total, "action": action,
            "commodity": commodity.strip() if commodity else None,
            "place": place.strip() if place else None}


def contract_key(contract_id: str | None, title: str | None) -> str | None:
    return contract_id or title or None


class MissionOverrides:
    def __init__(self) -> None:
        self._types: dict[str, str] = {}

    def get(self, key: str | None) -> str | None:
        return self._types.get(key) if key else None

    def set(self, key: str, kind: str | None) -> None:
        if kind is not None and kind not in MISSION_TYPES:
            raise ValueError(f"type must be one of {', '.join(MISSION_TYPES)} or null")
        self._types.pop(key, None)
        if kind is not None:
            self._types[key] = kind
            while len(self._types) > MAX_OVERRIDES:
                self._types.pop(next(iter(self._types)))

    async def load(self, path: Path | None) -> None:
        if path is None:
            return
        self._types = await asyncio.to_thread(_read, path)

    async def save(self, path: Path | None) -> None:
        if path is None:
            return
        text = json.dumps({"overrides": self._types}, indent=1)
        await asyncio.to_thread(_write, path, text)


def _read(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data["overrides"].items()
        return {k: v for k, v in items if isinstance(k, str) and v in MISSION_TYPES}
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return {}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


class MissionUnavailable(RuntimeError):
    """No contract is tracked, so there is nothing to override."""
