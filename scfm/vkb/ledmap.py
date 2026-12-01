"""The per-device LED id map: which hardware id each named LED slot uses.

Ids differ between bases, and only one observation is on record, so the map is
user-correctable and persisted as JSON {"0x2204": {"A1": 12, "BASE_2": null}}.
Overrides merge over the defaults below; an explicit null means "unassigned".
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

from scfm.vkb.inventory import SEM_LEDS

log = logging.getLogger(__name__)

# slot -> label. Order is display order.
EVO_SLOTS = {"GRIP_OVAL": "Grip oval", "GRIP_ROUND": "Grip round",
             "BASE_1": "Base right", "BASE_2": "Base left"}
# Colour channel each slot drives. The two base LEDs are one LED id (Sys, 0) with
# two channels: colour 1 blue (right), colour 2 red (left).
SLOT_CHANNEL = {"BASE_2": 2}       # every other slot: channel 1
SEM_SLOTS = {"A1": "A1", "A2": "A2", "B1": "B1", "B2": "B2", "B3": "B3",
             "GEAR_L": "Gear L", "GEAR_C": "Gear C", "GEAR_R": "Gear R"}
assert list(SEM_SLOTS) == list(SEM_LEDS)

# MobiFlight's EVO table: oval 10, round 11, Sys (base) 0 on both channels.
EVO_DEFAULTS: dict[str, int | None] = {"GRIP_OVAL": 10, "GRIP_ROUND": 11, "BASE_1": 0, "BASE_2": 0}

# MobiFlight's SEM ids: 10..17 on NXT bases (0x2204 / 0x2214); 12..19 on EVO bases
# (vkbsim_gladiator_evo_{r,l}_sem: 0x0204 / 0x0205), because the EVO grip's own
# LEDs take 10 and 11. The user's EVO + SEM agrees (id 15 lit B2). Other bases
# carrying a SEM are assumed to be EVO-like.
NXT_SEM_PIDS = frozenset({0x2204, 0x2214})
EVO_BASE_SEM_SHIFT = 2


def channel(slot: str) -> int:
    return SLOT_CHANNEL.get(slot, 1)


def label(slot: str) -> str:
    return EVO_SLOTS.get(slot) or SEM_SLOTS[slot]


def _valid_id(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 255


def _pid_key(pid: int) -> str:
    return f"0x{pid:04X}"


class LedMap:
    def __init__(self, path: Path | None) -> None:
        self._path = Path(path) if path is not None else None   # None: memory only
        self._overrides: dict[int, dict[str, int | None]] = {}
        self._load()

    # ---- read ----

    @staticmethod
    def defaults(pid: int, has_sem: bool) -> dict[str, int | None]:
        out: dict[str, int | None] = dict(EVO_DEFAULTS)
        if has_sem:
            shift = 0 if pid in NXT_SEM_PIDS else EVO_BASE_SEM_SHIFT
            out.update({slot: led_id + shift for slot, led_id in SEM_LEDS.items()})
        return out

    def get(self, pid: int, has_sem: bool) -> dict[str, int | None]:
        out = self.defaults(pid, has_sem)
        for slot, value in self._overrides.get(pid, {}).items():
            if slot in out:
                out[slot] = value
        return out

    # ---- write ----

    def set(self, pid: int, slot: str, led_id: int | None) -> None:
        if slot not in EVO_SLOTS and slot not in SEM_SLOTS:
            raise ValueError(f"unknown LED slot {slot!r}")
        if led_id is not None and not _valid_id(led_id):
            raise ValueError(f"LED id must be 0..255 or null, got {led_id!r}")
        self._overrides.setdefault(pid, {})[slot] = led_id
        self._save()

    # ---- persistence ----

    def _load(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("top level is not an object")
            overrides: dict[int, dict[str, int | None]] = {}
            for key, slots in raw.items():
                pid = int(key, 0)
                if not isinstance(slots, dict):
                    raise ValueError(f"{key}: not an object")
                for slot, value in slots.items():
                    if slot not in EVO_SLOTS and slot not in SEM_SLOTS or \
                            (value is not None and not _valid_id(value)):
                        log.warning("LED map %s: ignoring %s.%s = %r", self._path, key, slot, value)
                        continue
                    overrides.setdefault(pid, {})[slot] = value
            self._overrides = overrides
        except (OSError, ValueError) as e:     # JSONDecodeError is a ValueError
            log.warning("LED map %s unreadable (%s); using defaults", self._path, e)
            self._overrides = {}

    def _save(self) -> None:
        if self._path is None:
            return
        data = {_pid_key(pid): slots for pid, slots in sorted(self._overrides.items())}
        tmp = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=self._path.name + ".",
                                       suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self._path)
            tmp = None
        except OSError as e:
            log.warning("could not save LED map %s: %s (change kept for this run)", self._path, e)
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
