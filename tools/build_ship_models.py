"""Build the 3D ship models of the holo view from the shapes in tools/ship_shapes, one file per maker.

  uv run python tools/build_ship_models.py            every ship described there
  uv run python tools/build_ship_models.py SLUG ...   these ships

Each ship is original: a few simple volumes placed by hand, in metres, to give its proportions and
what makes it recognisable. Nothing comes from the game files, and no picture or model is read here.
Axes: z from the nose (0) back to the tail, x to port (the ship's left), y up. The file is then turned
nose towards +Z, centred, and scaled to a longest side of 1 (tools/check_ship_models.py)."""
from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from check_ship_models import MODELS  # noqa: E402
from ship_kit import Ship  # noqa: E402


SHIPS = {slug: shape for file in sorted((Path(__file__).parent / "ship_shapes").glob("*.py"))
         for slug, shape in import_module(f"ship_shapes.{file.stem}").SHIPS.items()}


def build(slug: str) -> Ship:
    ship = Ship()
    SHIPS[slug](ship)
    if extended := getattr(SHIPS[slug], "extended", None):
        ship.extended = Ship()
        extended(ship.extended)
    return ship


if __name__ == "__main__":
    for name in sys.argv[1:] or SHIPS:
        build(name).save(MODELS / f"{name}.glb")
        print(name)
