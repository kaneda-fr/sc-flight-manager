"""The models written as shapes in tools/build_ship_models.py."""
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))

from build_ship_models import SHIPS, build  # noqa: E402
from check_ship_models import MODELS, read_glb  # noqa: E402


@pytest.mark.parametrize("slug", SHIPS)
def test_the_file_is_the_one_its_shapes_give(slug, tmp_path):
    build(slug).save(tmp_path / "new.glb")
    _, points, faces = read_glb((tmp_path / "new.glb").read_bytes())
    _, kept, kept_faces = read_glb((MODELS / f"{slug}.glb").read_bytes())
    assert faces == kept_faces, "run tools/build_ship_models.py"
    assert all(a == pytest.approx(b, abs=1e-5) for a, b in zip(points, kept, strict=True))


@pytest.mark.parametrize("slug", SHIPS)
def test_its_volumes_are_closed_and_turned_outwards(slug, tmp_path):
    build(slug).save(tmp_path / "new.glb")
    _, points, faces = read_glb((tmp_path / "new.glb").read_bytes())
    ways = Counter((f[i], f[(i + 1) % 3]) for f in faces for i in range(3))
    assert all(n == 1 and ways[b, a] == 1 for (a, b), n in ways.items())
    volume = sum(a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2])
                 + a[2] * (b[0] * c[1] - b[1] * c[0]) for a, b, c in ([points[i] for i in f] for f in faces))
    assert volume > 0
