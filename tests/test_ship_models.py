"""The holo view's 3D models: every packaged file is drawable, and the checker catches bad ones."""
import pytest

from scfm.ship_art import SLUGS
from tools.check_ship_models import DRAWINGS, MODELS, problems, read_glb, write_glb

CUBE = [(x, y, z) for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)]
FACES = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
         (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]


def test_every_packaged_model_is_usable():
    assert {p.name: problems(p) for p in MODELS.glob("*") if problems(p)} == {}


def test_a_written_model_reads_back(tmp_path):
    path = tmp_path / "crus-c2-hercules.glb"
    write_glb(path, CUBE, FACES)
    _, vertices, triangles = read_glb(path.read_bytes())
    assert vertices == CUBE and triangles == FACES and problems(path) == []


def test_a_model_may_wait_for_its_ship_to_be_mapped(tmp_path):
    assert "anvl-odin" not in SLUGS                      # drawn, but no class name maps to it yet
    write_glb(tmp_path / "anvl-odin.glb", CUBE, FACES)
    assert problems(tmp_path / "anvl-odin.glb") == []


def test_every_drawing_has_a_model():
    assert {p.stem for p in MODELS.glob("*.glb")} == {p.stem for p in DRAWINGS.glob("*.svg")}


@pytest.mark.parametrize("name, vertices, faces, word", [
    ("nope.glb", CUBE, FACES, "name"),
    ("crus-c2-hercules.glb", [(2 * x, y, z) for x, y, z in CUBE], FACES, "longest"),
    ("crus-c2-hercules.glb", [(x + .3, y, z) for x, y, z in CUBE], FACES, "centred"),
    ("crus-c2-hercules.glb", CUBE, FACES * 200, "triangles"),
])
def test_bad_models_are_reported(tmp_path, name, vertices, faces, word):
    write_glb(tmp_path / name, vertices, faces)
    assert word in " ".join(problems(tmp_path / name))


@pytest.mark.parametrize("data", [b"", b"glTF", b"x" * 64])
def test_a_damaged_file_is_reported(tmp_path, data):
    path = tmp_path / "crus-c2-hercules.glb"
    path.write_bytes(data)
    assert problems(path)


SHORT = [(x * .5, y * .5, z * .7) for x, y, z in CUBE]


def test_the_hull_series_has_two_shapes_at_one_scale():
    for size in "abc":
        data = (MODELS / f"misc-hull-{size}.glb").read_bytes()
        folded, out = ([v[2] for v in read_glb(data, scene)[1]] for scene in ("Retracted", "Extended"))
        assert max(folded) - min(folded) < .9 and abs(max(out) - min(out) - 1) < .001


def test_the_extended_shape_sets_the_scale(tmp_path):
    path = tmp_path / "misc-hull-a.glb"
    write_glb(path, SHORT, FACES, extended=(CUBE, FACES))
    assert problems(path) == []
    assert read_glb(path.read_bytes())[1] != CUBE        # the folded shape is the default
    write_glb(path, SHORT, FACES)
    assert "longest" in " ".join(problems(path))


def test_the_page_would_not_find_another_scene_name(tmp_path):
    path = tmp_path / "misc-hull-a.glb"
    write_glb(path, SHORT, FACES, extended=(CUBE, FACES))
    path.write_bytes(path.read_bytes().replace(b'"Extended"', b'"Deployed"'))
    assert "Extended" in " ".join(problems(path))


def test_each_shape_is_checked(tmp_path):
    path = tmp_path / "misc-hull-a.glb"
    write_glb(path, [(x + .3, y, z) for x, y, z in SHORT], FACES, extended=(CUBE, FACES))
    assert "centred" in " ".join(problems(path))
    write_glb(path, SHORT, FACES * 90, extended=(CUBE, FACES * 90))      # 2,160 together
    assert "triangles" in " ".join(problems(path))
