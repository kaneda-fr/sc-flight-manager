"""Led -> VKB LedConfig, through the protocol's bicolour/alternating encoders."""
from __future__ import annotations

from scfm.policy.led import POSITIONS, Led
from scfm.vkb.inventory import SEM_LEDS
from scfm.vkb.protocol import Bicolor, LedConfig, Pattern, alternating, bicolor

_PATTERNS = {"solid": Pattern.CONSTANT, "slow": Pattern.SLOW,
             "fast": Pattern.FAST, "ultra": Pattern.ULTRA}


def to_configs(leds: dict[str, Led], led_ids: dict[str, int | None] = SEM_LEDS) -> list[LedConfig]:
    """One config per position, in POSITIONS order. `led_ids` maps the SEM LED
    names (via POSITIONS) to hardware ids; a None id means unassigned, so that LED
    is skipped."""
    configs = []
    for pos in POSITIONS:
        if pos not in leds:
            continue
        led_id = led_ids[POSITIONS[pos]]
        if led_id is None:
            continue
        led, pattern = leds[pos], _PATTERNS[leds[pos].pattern]
        if led.color == "alt":
            configs.append(alternating(led_id, pattern))
        else:
            configs.append(bicolor(led_id, Bicolor(led.color), pattern))
    return configs
