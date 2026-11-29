"""The policy's output type: one LED, described, not yet a hardware config.

`reason` is for the status page (click an LED, see why, §11.3), so it names the
rule and the values it read.
"""
from __future__ import annotations

from dataclasses import dataclass

COLORS = ("off", "green", "red", "amber", "alt")   # alt: firmware green <-> red
PATTERNS = ("solid", "slow", "fast", "ultra")

# Policy position -> SEM LED name in vkb.inventory.SEM_LEDS. One table, so moving
# G1 to the centre LED later is one line.
POSITIONS = {"A1": "A1", "A2": "A2", "B1": "B1", "B2": "B2", "B3": "B3",
             "G1": "GEAR_L", "G2": "GEAR_C", "G3": "GEAR_R"}


@dataclass(frozen=True)
class Led:
    color: str
    pattern: str
    reason: str

    def __post_init__(self) -> None:
        if self.color not in COLORS or self.pattern not in PATTERNS:
            raise ValueError(f"bad LED {self.color!r}/{self.pattern!r}")
        if self.color == "off" and self.pattern != "solid":
            raise ValueError("an off LED is solid")
        if self.color == "alt" and self.pattern == "solid":
            raise ValueError("alternation needs a flash pattern")


def off(reason: str) -> Led:
    return Led("off", "solid", reason)
