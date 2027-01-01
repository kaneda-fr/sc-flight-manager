"""Height over a pad from the density of the air, where the game sends no altitude (scfm/air.py)."""
import pytest

from scfm import air

LORVILLE = ("Stanton System", "Hurston", "Lorville")
HURSTON = ("Stanton System", "Hurston")


@pytest.mark.parametrize("density, metres", [(2.0, 196), (1.9, 1030), (1.6, 4030), (1.21, 9960)])
def test_the_height_over_lorville_comes_from_the_air(density, metres):
    assert air.height(LORVILLE, density) == pytest.approx(metres, abs=40)
    assert air.height(HURSTON, density) == air.height(LORVILLE, density)


def test_thinner_air_is_always_higher():
    heights = [air.height(HURSTON, d / 100) for d in range(203, 30, -1)]
    assert heights == sorted(heights)


def test_ten_kilometres_up_the_air_of_a_hangar_is_the_planet_s():
    assert air.height(HURSTON, air.INDOORS) == pytest.approx(10_140, abs=40)
    assert air.over_ground(HURSTON, air.INDOORS)


@pytest.mark.parametrize("places, density", [
    (LORVILLE, air.INDOORS), (LORVILLE, 0.0), (LORVILLE, None), (None, 1.9), (("Stanton System", "ArcCorp"), 1.9)])
def test_no_height_without_a_known_air(places, density):
    assert air.height(places, density) is None


def test_outside_air_is_a_planet_s_and_a_hangar_s_is_not():
    assert air.over_ground(("Stanton System", "ArcCorp"), 0.9)
    assert air.over_ground(LORVILLE, air.INDOORS)               # its hangars are on the ground
    assert not air.over_ground(("Stanton System", "Baijini Point"), air.INDOORS)
    assert not air.over_ground(("Stanton System", "Baijini Point"), 0.0)
    assert not air.over_ground(("Nyx System", "Levski"), 0.002)     # traces
    assert not air.over_ground(None, None)
