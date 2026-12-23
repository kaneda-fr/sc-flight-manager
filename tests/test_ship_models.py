"""The holo view's 3D models: every packaged file is drawable, and the checker catches bad ones."""
import pytest

from tools.check_ship_models import MODELS, problems, read_glb, write_glb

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


@pytest.mark.parametrize("name, ok", [
    ("misc-hull-a-extended", True), ("misc-hull-b-extended", True), ("misc-hull-c-extended", True),
    ("crus-c2-hercules-extended", False),            # this ship has one shape only
])
def test_only_the_hull_series_has_an_extended_model(tmp_path, name, ok):
    path = tmp_path / f"{name}.glb"
    write_glb(path, CUBE, FACES)
    assert ("no ship uses this name" not in problems(path)) is ok
