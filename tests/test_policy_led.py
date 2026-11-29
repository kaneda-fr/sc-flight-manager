import pytest

from scfm.policy.led import POSITIONS, Led, off


def test_a_valid_led():
    led = Led("amber", "slow", "why")
    assert (led.color, led.pattern, led.reason) == ("amber", "slow", "why")


def test_led_is_frozen():
    with pytest.raises(Exception):
        Led("off", "solid", "x").color = "red"


@pytest.mark.parametrize("color,pattern", [("blue", "solid"), ("red", "blinky"), ("alt", "solid")])
def test_invalid_combinations_are_rejected(color, pattern):
    with pytest.raises(ValueError):
        Led(color, pattern, "x")


@pytest.mark.parametrize("pattern", ["slow", "fast", "ultra"])
def test_off_is_always_solid(pattern):
    with pytest.raises(ValueError):
        Led("off", pattern, "x")


@pytest.mark.parametrize("pattern", ["slow", "fast", "ultra"])
def test_alt_needs_a_flash_pattern(pattern):
    assert Led("alt", pattern, "x").pattern == pattern


def test_off_helper():
    assert off("r") == Led("off", "solid", "r")


def test_positions_table_maps_g_to_gear_leds():
    assert POSITIONS == {"A1": "A1", "A2": "A2", "B1": "B1", "B2": "B2", "B3": "B3",
                         "G1": "GEAR_L", "G2": "GEAR_C", "G3": "GEAR_R"}
