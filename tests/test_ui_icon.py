"""The app's icon: a gauge around a ship; the arc's colour and length give the state."""
import pytest
from PIL import Image

from scfm.ui.icon import COLOURS, draw, save_ico


def lit(img, colour):
    return sum(max(abs(a - b) for a, b in zip(px[:3], colour, strict=True)) < 40 for px in img.get_flattened_data())


@pytest.mark.parametrize("size", [16, 32, 64, 256])
def test_each_size_is_drawn_with_a_clear_corner_and_a_light_ship(size):
    img = draw("ok", size)
    assert img.size == (size, size) and img.mode == "RGBA"
    assert img.getpixel((0, 0))[3] < 128                        # rounded corner
    assert min(img.getpixel((size // 2, size // 2))[:3]) > 180   # the ship


def test_the_arc_says_the_state_by_colour_and_by_length():
    arcs = {level: lit(draw(level, 64), COLOURS[level]) for level in ("ok", "degraded", "down")}
    assert arcs["ok"] > arcs["degraded"] > arcs["down"] > 0
    assert not any(lit(draw("starting", 64), COLOURS[level]) for level in arcs)
    assert draw("nonsense", 64).tobytes() == draw("starting", 64).tobytes()


def test_the_program_icon_holds_every_size_windows_asks_for(tmp_path):
    save_ico(tmp_path / "scfm.ico")
    with Image.open(tmp_path / "scfm.ico") as ico:
        assert {16, 20, 24, 32, 48, 64, 256} <= {w for w, _ in ico.info["sizes"]}
