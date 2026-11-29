"""LED encoder tests.

Two independent oracles are transcribed from the two known implementations:
MobiFlight (VKBLed.Serialize, C#) and pyvkb (LEDConfig.__bytes__, bitstruct).
They pack the same 24 bits by different routes; the encoder must match both.
"""
import struct

import pytest
from hypothesis import given, strategies as st

from scfm.vkb.protocol import (
    MAX_CONFIGS, REPORT_LEN, Bicolor, ColorMode, LedConfig, Pattern,
    alternating, bicolor, build_report, encode_config,
)


def oracle_mobiflight(led_id, c1, c2, pattern, colmode):
    """Transcribed from MobiFlight VKBLed.cs, Serialize()."""
    return bytes([
        led_id,
        (c1[0] | c1[1] << 3 | (c1[2] & 0x03) << 6) & 0xFF,
        (c1[2] >> 2 | c2[0] << 1 | c2[1] << 4 | (c2[2] & 0x01) << 7) & 0xFF,
        (c2[2] >> 1 | pattern << 2 | colmode << 5) & 0xFF,
    ])


def oracle_pyvkb(led_id, c1, c2, pattern, colmode):
    """Transcribed from pyvkb LEDConfig.__bytes__: u3 x8 big-endian
    (clm, lem, b2, g2, r2, b1, g1, r1), then the 3 bytes reversed."""
    word = 0
    for field in (colmode, pattern, c2[2], c2[1], c2[0], c1[2], c1[1], c1[0]):
        word = word << 3 | field
    return bytes([led_id]) + word.to_bytes(3, "big")[::-1]


def pyvkb_checksum(num_configs, buf):
    """Transcribed from pyvkb _led_conf_checksum."""
    chk = 0xFFFF
    for i in range((num_configs + 1) * 3):
        chk ^= buf[i]
        for _ in range(8):
            lsb = chk & 1
            chk >>= 1
            if lsb:
                chk ^= 0xA001
    return struct.pack("<H", chk)


ch = st.integers(0, 7)
rgb = st.tuples(ch, ch, ch)


@given(st.integers(0, 255), rgb, rgb, st.sampled_from(Pattern), st.sampled_from(ColorMode))
def test_encoding_matches_both_implementations(led_id, c1, c2, pattern, colmode):
    got = encode_config(LedConfig(led_id, c1, c2, pattern, colmode))
    assert got == oracle_mobiflight(led_id, c1, c2, pattern, colmode)
    assert got == oracle_pyvkb(led_id, c1, c2, pattern, colmode)


def test_amber_golden_vector_worked_by_hand():
    # green 2 in colour 1, red 7 in colour 2's green slot, CONSTANT, COLOR1+2
    cfg = LedConfig(10, (0, 2, 0), (0, 7, 0), Pattern.CONSTANT, ColorMode.COLOR1_PLUS_2)
    assert encode_config(cfg) == bytes.fromhex("0a107084")


@pytest.mark.parametrize("bad", [(8, 0, 0), (0, -1, 0), (0, 0, 9)])
def test_channel_out_of_range_rejected(bad):
    with pytest.raises(ValueError):
        LedConfig(10, bad)


def test_led_id_out_of_range_rejected():
    with pytest.raises(ValueError):
        LedConfig(256)


def test_report_layout_without_checksum():
    a = LedConfig(10, (0, 3, 0), pattern=Pattern.CONSTANT)
    b = LedConfig(11, color2=(0, 5, 0), pattern=Pattern.FAST, color_mode=ColorMode.COLOR2)
    r = build_report([a, b])
    assert len(r) == REPORT_LEN == 129
    assert r[0:3] == b"\x59\xa5\x0a"
    assert r[3:7] == b"\x00\x00\x00\x00"          # MobiFlight: reserved, zeros
    assert r[7] == 2
    assert r[8:12] == encode_config(a)
    assert r[12:16] == encode_config(b)
    assert r[16:] == bytes(REPORT_LEN - 16)


def test_report_with_pyvkb_checksum():
    a = LedConfig(10, (0, 3, 0), pattern=Pattern.CONSTANT)
    r = build_report([a], checksum=True, nonce=b"\x12\x34")
    assert r[5:7] == b"\x12\x34"
    assert r[3:5] == pyvkb_checksum(1, r[5:])


def test_report_rejects_too_many_configs():
    with pytest.raises(ValueError):
        build_report([LedConfig(i) for i in range(MAX_CONFIGS + 1)])


def test_report_rejects_duplicate_led_ids():
    with pytest.raises(ValueError):
        build_report([LedConfig(10), LedConfig(10)])


# ---- bicolour palette: MobiFlight's tuned values for green/red LEDs ----

def test_bicolor_off_is_constant_at_zero_not_pattern_off():
    # pattern OFF leaves a green/red LED glowing dim green
    cfg = bicolor(12, Bicolor.OFF, Pattern.FAST)
    assert cfg == LedConfig(12, (0, 0, 0), (0, 0, 0), Pattern.CONSTANT, ColorMode.COLOR1)


@pytest.mark.parametrize("color, c1, c2, mode", [
    (Bicolor.GREEN, (0, 3, 0), (0, 0, 0), ColorMode.COLOR1),
    (Bicolor.RED,   (0, 0, 0), (0, 5, 0), ColorMode.COLOR2),
    (Bicolor.AMBER, (0, 2, 0), (0, 7, 0), ColorMode.COLOR1_PLUS_2),
])
def test_bicolor_matches_mobiflight_calibration(color, c1, c2, mode):
    assert bicolor(12, color, Pattern.SLOW) == LedConfig(12, c1, c2, Pattern.SLOW, mode)


def test_alternating_green_red():
    cfg = alternating(13, Pattern.FAST)
    assert cfg == LedConfig(13, (0, 3, 0), (0, 5, 0), Pattern.FAST, ColorMode.COLOR1_ALT_2)


@pytest.mark.parametrize("p", [Pattern.OFF, Pattern.CONSTANT])
def test_alternating_needs_a_flash_pattern(p):
    with pytest.raises(ValueError):
        alternating(13, p)
