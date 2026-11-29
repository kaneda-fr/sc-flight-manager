"""VKB LED HID protocol: per-LED configs and the 0x59 feature report.

Sources (see design doc §2.7): MobiFlight VKBLed.cs / VKBLedContainer.cs is the
authority; pyvkb agrees on the bit packing and adds an optional checksum that
MobiFlight does not send.
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from enum import Enum, IntEnum

REPORT_ID = 0x59
REPORT_LEN = 129
_OPCODE = bytes([REPORT_ID, 0xA5, 0x0A])
_HEADER_LEN = 8
# The 129-byte report has room for 30 configs, but pyvkb enforces 12. Both
# sources agree that 12 works, and no single device here has more than 9 LEDs.
MAX_CONFIGS = 12

RGB = tuple[int, int, int]
_BLACK: RGB = (0, 0, 0)


class Pattern(IntEnum):
    """Firmware-driven blink pattern."""
    OFF = 0
    CONSTANT = 1
    SLOW = 2
    FAST = 3
    ULTRA = 4


class ColorMode(IntEnum):
    COLOR1 = 0
    COLOR2 = 1
    COLOR1_ALT_2 = 2   # alternates colour 1 / colour 2 across flash phases
    COLOR2_ALT_1 = 3
    COLOR1_PLUS_2 = 4  # both at once


@dataclass(frozen=True)
class LedConfig:
    led_id: int
    color1: RGB = _BLACK
    color2: RGB = _BLACK
    pattern: Pattern = Pattern.OFF
    color_mode: ColorMode = ColorMode.COLOR1

    def __post_init__(self) -> None:
        if not 0 <= self.led_id <= 0xFF:
            raise ValueError(f"LED id {self.led_id} is not a byte")
        for name in ("color1", "color2"):
            value = getattr(self, name)
            if len(value) != 3 or any(not 0 <= c <= 7 for c in value):
                raise ValueError(f"{name}={value}: channels must be 0..7")
        object.__setattr__(self, "pattern", Pattern(self.pattern))
        object.__setattr__(self, "color_mode", ColorMode(self.color_mode))


def encode_config(cfg: LedConfig) -> bytes:
    """4 bytes: LED id, then 3-bit fields LSB-first r1 g1 b1 r2 g2 b2 pattern mode."""
    word = 0
    fields = (*cfg.color1, *cfg.color2, cfg.pattern, cfg.color_mode)
    for i, field in enumerate(fields):
        word |= field << (3 * i)
    return bytes([cfg.led_id]) + word.to_bytes(3, "little")


def build_report(
    configs: list[LedConfig], *, checksum: bool = False, nonce: bytes | None = None
) -> bytes:
    """The full 129-byte feature report, report ID first.

    By default bytes 3..6 are zero, as MobiFlight sends. ``checksum=True`` adds
    pyvkb's checksum and two nonce bytes instead — a fallback only, for devices
    that turn out to reject the zero form.
    """
    if len(configs) > MAX_CONFIGS:
        raise ValueError(f"{len(configs)} configs; at most {MAX_CONFIGS} per report")
    ids = [c.led_id for c in configs]
    if len(set(ids)) != len(ids):
        raise ValueError(f"duplicate LED ids in one report: {ids}")

    body = bytes([len(configs)]) + b"".join(encode_config(c) for c in configs)
    if checksum:
        tail = (nonce if nonce is not None else os.urandom(2)) + body
        if len(tail) - len(body) != 2:
            raise ValueError("nonce must be 2 bytes")
        report = _OPCODE + _checksum(len(configs), tail) + tail
    else:
        report = _OPCODE + bytes(4) + body
    assert len(report) <= REPORT_LEN
    return report + bytes(REPORT_LEN - len(report))


def _checksum(num_configs: int, buf: bytes) -> bytes:
    """pyvkb's CRC-16 variant: reflected, poly 0xA001, init 0xFFFF, over
    (num_configs + 1) * 3 bytes. Transcribed as-is, oddities included."""
    chk = 0xFFFF
    for byte in buf[: (num_configs + 1) * 3]:
        chk ^= byte
        for _ in range(8):
            lsb = chk & 1
            chk >>= 1
            if lsb:
                chk ^= 0xA001
    return struct.pack("<H", chk)


# ---- Green/red bicolour LEDs (every SEM LED) -------------------------------
#
# MobiFlight's empirically tuned values. On these LEDs both colours read their
# intensity from the *green* channel slot of colour 1 and colour 2. Green
# overpowers red, hence the uneven numbers.

class Bicolor(Enum):
    OFF = "off"
    GREEN = "green"
    RED = "red"
    AMBER = "amber"


_GREEN, _RED = 3, 5


def bicolor(led_id: int, color: Bicolor, pattern: Pattern = Pattern.CONSTANT) -> LedConfig:
    if color is Bicolor.OFF:
        # Pattern.OFF would leave the LED glowing dim green (hardware idle
        # state). Dark means CONSTANT at zero brightness.
        return LedConfig(led_id, _BLACK, _BLACK, Pattern.CONSTANT, ColorMode.COLOR1)
    if color is Bicolor.GREEN:
        return LedConfig(led_id, (0, _GREEN, 0), _BLACK, pattern, ColorMode.COLOR1)
    if color is Bicolor.RED:
        return LedConfig(led_id, _BLACK, (0, _RED, 0), pattern, ColorMode.COLOR2)
    return LedConfig(led_id, (0, 2, 0), (0, 7, 0), pattern, ColorMode.COLOR1_PLUS_2)


def alternating(led_id: int, pattern: Pattern) -> LedConfig:
    """Green <-> red alternation, driven by firmware. Needs a flash pattern.

    Inferred from MobiFlight's note that the 1/2 modes are "used with hardware
    flash patterns"; confirm on hardware with tools/discover_vkb.py.
    """
    if pattern in (Pattern.OFF, Pattern.CONSTANT):
        raise ValueError("alternation needs SLOW, FAST or ULTRA")
    return LedConfig(led_id, (0, _GREEN, 0), (0, _RED, 0), pattern, ColorMode.COLOR1_ALT_2)
