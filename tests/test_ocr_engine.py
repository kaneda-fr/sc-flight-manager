"""The picture steps of the price reader, on pictures drawn here. Only the last tests need the models."""

from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("onnxruntime")
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from scfm.ocr import engine  # noqa: E402

MODELS = Path.home() / ".cache/scfm/ocr"


def mask(*blocks, size=(40, 60)):
    out = np.zeros(size, bool)
    for y0, y1, x0, x1 in blocks:
        out[y0:y1, x0:x1] = True
    return out


def extent(points):
    return (*points.min(0).tolist(), *points.max(0).tolist())


def test_components_are_separated_and_joined_through_corners():
    found = engine.components(mask((2, 5, 2, 9), (5, 8, 9, 12), (20, 25, 30, 40)))
    assert sorted(extent(p) for p in found) == [(2, 2, 11, 7), (30, 20, 39, 24)]


def test_components_join_a_shape_whose_arms_meet_late():
    found = engine.components(mask((0, 20, 0, 3), (0, 20, 20, 23), (17, 20, 0, 23)))
    assert [extent(p) for p in found] == [(0, 0, 22, 19)]


def test_no_components_in_an_empty_map():
    assert engine.components(mask()) == []


def test_minimum_rectangle_of_a_tilted_bar():
    angle = np.radians(20)
    along, across = np.array([np.cos(angle), np.sin(angle)]), np.array([-np.sin(angle), np.cos(angle)])
    corners = np.array([[0, 0], along * 100, along * 100 + across * 10, across * 10]) + [20, 20]
    inner = corners.mean(0) + (corners - corners.mean(0)) * 0.5
    center, axis, width, height = engine.min_rect(np.concatenate([corners, inner]))
    assert np.allclose(center, corners.mean(0))
    assert np.allclose([width, height], [100, 10])
    assert np.allclose(np.abs(axis), along)


def test_minimum_rectangle_of_a_single_row_has_no_height():
    _, _, width, height = engine.min_rect(np.array([[1, 3], [9, 3]]))
    assert (width, height) == (8, 0)


def test_a_found_box_is_grown_and_scaled_to_the_picture():
    prob = np.zeros((100, 200), np.float32)
    prob[40:51, 20:121] = 0.9  # 100 x 10 between pixel centres
    (box,) = engine.find_boxes(prob, 400, 200)
    grow = 100 * 10 * 1.6 / 220  # area * ratio / perimeter (a dilation adds one pixel)
    assert np.allclose(box[0], [(20 - grow) * 2, (40 - grow) * 2], atol=4)
    assert np.allclose(box[2], [(121 + grow) * 2, (51 + grow) * 2], atol=4)


def test_faint_or_tiny_regions_are_not_boxes():
    prob = np.zeros((100, 200), np.float32)
    prob[10:21, 10:80] = 0.4  # above the threshold, under the box score
    prob[50:52, 50:52] = 0.9
    assert len(engine.find_boxes(prob, 200, 100)) == 0


def test_crop_straightens_a_turned_piece():
    picture = np.zeros((100, 100, 3), np.uint8)
    picture[20:80, 40:60] = (200, 10, 10)
    upright = np.array([[40, 20], [60, 20], [60, 80], [40, 80]], float)
    piece = engine.crop(picture, upright)
    assert piece.shape[:2] == (20, 60)  # tall pieces are laid flat
    assert np.allclose(piece.reshape(-1, 3).mean(0), (200, 10, 10), atol=3)


def test_ctc_decoding_drops_blanks_and_repeats():
    chars = ["", "A", "B", " "]
    steps = [1, 1, 0, 1, 2, 2, 3, 0]
    probs = np.full((len(steps), 4), 0.01, np.float32)
    probs[np.arange(len(steps)), steps] = 0.9
    text, score = engine.decode(probs, chars)
    assert text == "AAB "
    assert score == pytest.approx(0.9)
    assert engine.decode(np.array([[1.0, 0, 0, 0]]), chars) == ("", 0.0)


def test_text_measures():
    text = engine.Text("x", 1.0, np.array([[10, 20], [50, 22], [50, 32], [10, 30]], float))
    assert (text.x0, text.x1, text.y) == (10, 50, 26)
    assert text.h == pytest.approx(10)  # the side of the box, not its 12 high extent


def test_scfm_ocr_imports_no_heavy_package():
    import subprocess
    import sys

    code = "import sys, scfm.ocr; print(any(m in sys.modules for m in ('numpy', 'onnxruntime', 'PIL')))"
    assert subprocess.check_output([sys.executable, "-c", code], text=True).strip() == "False"


@pytest.fixture(scope="module")
def reader():
    if not (MODELS / "PP-OCRv6_det_small.onnx").exists() or not (MODELS / "PP-OCRv6_rec_small.onnx").exists():
        pytest.skip("models not downloaded")
    return engine.Engine(MODELS)


def drawn(text, size=(500, 120)):
    image = Image.new("RGB", size, "black")
    ImageDraw.Draw(image).text((30, 30), text, fill="white", font=ImageFont.load_default(size=36))
    return np.asarray(image)


def test_the_models_read_a_drawn_line(reader):
    (found,) = reader.read(drawn("12,345 SCU"))
    assert found.text == "12,345 SCU"
    assert 20 < found.x0 < 45 and 15 < found.h < 80
    assert reader.line(drawn("6,789", (200, 100))) == "6,789"


def test_the_models_find_nothing_on_black(reader):
    assert reader.read(np.zeros((300, 300, 3), np.uint8)) == []
