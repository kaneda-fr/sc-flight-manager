import pytest

from phase_a_schema import S
from scfm.policy import POSITIONS, Led, evaluate, to_configs
from scfm.vkb.inventory import SEM_LEDS
from scfm.vkb.protocol import Bicolor, Pattern, alternating, bicolor, build_report


def one(color, pattern, pos="A1"):
    leds = {p: Led("off", "solid", "x") for p in POSITIONS}
    leds[pos] = Led(color, pattern, "x")
    return {c.led_id: c for c in to_configs(leds)}


@pytest.mark.parametrize("color,bic", [("green", Bicolor.GREEN), ("red", Bicolor.RED),
                                       ("amber", Bicolor.AMBER)])
@pytest.mark.parametrize("pattern,proto", [("solid", Pattern.CONSTANT), ("slow", Pattern.SLOW),
                                           ("fast", Pattern.FAST), ("ultra", Pattern.ULTRA)])
def test_colours_and_patterns_go_through_bicolor(color, bic, pattern, proto):
    assert one(color, pattern)[SEM_LEDS["A1"]] == bicolor(SEM_LEDS["A1"], bic, proto)


@pytest.mark.parametrize("pattern,proto", [("slow", Pattern.SLOW), ("fast", Pattern.FAST),
                                           ("ultra", Pattern.ULTRA)])
def test_alt_goes_through_alternating(pattern, proto):
    assert one("alt", pattern)[SEM_LEDS["A1"]] == alternating(SEM_LEDS["A1"], proto)


def test_off_is_the_bicolor_dark_config():
    assert one("off", "solid")[SEM_LEDS["B2"]] == bicolor(SEM_LEDS["B2"], Bicolor.OFF)


def test_g_positions_land_on_the_gear_leds():
    cfgs = one("green", "solid", "G1")
    assert cfgs[SEM_LEDS["GEAR_L"]] == bicolor(SEM_LEDS["GEAR_L"], Bicolor.GREEN)
    assert cfgs[SEM_LEDS["GEAR_C"]] == bicolor(SEM_LEDS["GEAR_C"], Bicolor.OFF)
    cfgs = one("red", "ultra", "G3")
    assert cfgs[SEM_LEDS["GEAR_R"]].pattern is Pattern.ULTRA


def test_eight_configs_in_position_order_with_unique_ids_that_fit_a_report():
    configs = to_configs(evaluate(S(gear="DEPLOYED"), "combat"))
    assert [c.led_id for c in configs] == [SEM_LEDS[POSITIONS[p]] for p in POSITIONS]
    assert len(build_report(configs)) == 129


def test_led_ids_are_injectable():
    ids = {name: 100 + i for i, name in enumerate(SEM_LEDS)}
    configs = to_configs(evaluate(None, "combat"), led_ids=ids)
    assert sorted(c.led_id for c in configs) == sorted(ids.values())


def test_no_link_signature_encodes_as_eight_amber_slow():
    configs = to_configs(evaluate(None, "hauling"))
    assert len(configs) == 8
    assert all(c == bicolor(c.led_id, Bicolor.AMBER, Pattern.SLOW) for c in configs)
