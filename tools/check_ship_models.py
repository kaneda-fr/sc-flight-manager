"""Check the 3D ship models of the holo view (scfm/ui/static/ships3d/<slug>.glb).

  uv run python tools/check_ship_models.py            all models in the folder
  uv run python tools/check_ship_models.py FILE ...   these files

Rules: original low-poly models drawn for this app (nothing from the game files), named like
the drawing in static/ships (a model may wait for its ship's entry in scfm/ship_art.py);
nose towards +Z, up +Y; centred, longest side 1; geometry only.
A ship that extends has two scenes at one scale: `Retracted`, the default, then `Extended`.
The nose direction and the likeness cannot be checked here: look at the result."""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from scfm.ship_art import SLUGS  # noqa: E402

MODELS = ROOT / "scfm" / "ui" / "static" / "ships3d"
DRAWINGS = MODELS.parent / "ships"
MAX_BYTES, MAX_TRIANGLES, TOLERANCE = 100_000, 2_000, 0.02
SHAPES = ("Retracted", "Extended")            # scene names, also read by cockpit.html
_SCALARS = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}


def write_glb(path: Path, vertices, triangles, extended=None) -> None:
    """Positions and 16-bit indices only. `extended`: a second (vertices, triangles), as a second scene."""
    blob, views, accessors, meshes = b"", [], [], []
    for points, faces in [(vertices, triangles)] + ([extended] if extended else []):
        pos = b"".join(struct.pack("<3f", *v) for v in points)
        idx = b"".join(struct.pack("<3H", *t) for t in faces)
        idx += b"\0" * (-len(idx) % 4)
        axes, n = list(zip(*points)), len(views)
        views += [{"buffer": 0, "byteOffset": len(blob), "byteLength": len(pos)},
                  {"buffer": 0, "byteOffset": len(blob) + len(pos), "byteLength": len(idx)}]
        accessors += [{"bufferView": n, "componentType": 5126, "count": len(points), "type": "VEC3",
                       "min": [min(a) for a in axes], "max": [max(a) for a in axes]},
                      {"bufferView": n + 1, "componentType": 5123, "count": 3 * len(faces), "type": "SCALAR"}]
        meshes.append({"primitives": [{"attributes": {"POSITION": n}, "indices": n + 1}]})
        blob += pos + idx
    names = SHAPES if extended else (None,)
    doc = {"asset": {"version": "2.0", "generator": "scfm"}, "scene": 0,
           "scenes": [{**({"name": name} if name else {}), "nodes": [i]} for i, name in enumerate(names)],
           "nodes": [{"mesh": i} for i in range(len(meshes))], "meshes": meshes,
           "buffers": [{"byteLength": len(blob)}], "bufferViews": views, "accessors": accessors}
    head = json.dumps(doc, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    body = (struct.pack("<II", len(head), 0x4E4F534A) + head
            + struct.pack("<II", len(blob), 0x004E4942) + blob)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)


def read_glb(data: bytes, scene: str | None = None) -> tuple[dict, list[tuple], list[tuple]]:
    """(document, vertices, triangles) of the named scene, or of the default one. Raises ValueError on what the page cannot draw."""
    try:
        magic, version, _ = struct.unpack_from("<4sII", data)
        if magic != b"glTF" or version != 2:
            raise ValueError("not a binary glTF 2 file")
        size, kind = struct.unpack_from("<II", data, 12)
        doc = json.loads(data[20:20 + size])
        blob = data[28 + size:]

        def column(i: int, width: int) -> list[tuple]:
            a = doc["accessors"][i]
            if "sparse" in a:
                raise ValueError("sparse accessors are not supported")
            view, code = doc["bufferViews"][a["bufferView"]], _SCALARS[a["componentType"]]
            at = view.get("byteOffset", 0) + a.get("byteOffset", 0)
            step = view.get("byteStride") or struct.calcsize(code) * width
            return [struct.unpack_from(f"<{width}{code}", blob, at + k * step)
                    for k in range(a["count"])]

        if doc.get("extensionsRequired"):
            raise ValueError(f"needs extensions {doc['extensionsRequired']}")
        if any({"matrix", "translation", "rotation", "scale"} & set(n) for n in doc.get("nodes", [])):
            raise ValueError("node transforms must be applied to the vertices")
        if any("children" in n for n in doc["nodes"]):
            raise ValueError("nested nodes are not supported")
        shown = (doc["scenes"][doc.get("scene", 0)] if scene is None
                 else next((s for s in doc["scenes"] if s.get("name") == scene), None))
        if shown is None:
            raise ValueError(f"no scene named {scene}")
        vertices, triangles = [], []
        for node in shown["nodes"]:
            for prim in doc["meshes"][doc["nodes"][node]["mesh"]]["primitives"]:
                if prim.get("mode", 4) != 4:
                    raise ValueError("only triangle lists are supported")
                base, points = len(vertices), column(prim["attributes"]["POSITION"], 3)
                order = ([i for i, in column(prim["indices"], 1)] if "indices" in prim
                         else range(len(points)))
                order = [base + i for i in order]
                vertices += points
                triangles += zip(order[::3], order[1::3], order[2::3])
        if not triangles or max(map(max, triangles)) >= len(vertices):
            raise ValueError("no usable triangles")
        return doc, vertices, triangles
    except (KeyError, IndexError, TypeError, struct.error, UnicodeDecodeError) as e:
        raise ValueError(f"damaged or unsupported file: {e!r}") from None


def problems(path: Path) -> list[str]:
    data = path.read_bytes()
    out = [] if path.suffix == ".glb" and (DRAWINGS / f"{path.stem}.svg").is_file() else ["no drawing has this name"]
    if len(data) > MAX_BYTES:
        out.append(f"{len(data)} bytes, at most {MAX_BYTES}")
    try:
        doc, *shape = read_glb(data)
        shapes = [shape]
        if len(doc["scenes"]) > 1:                       # the ships that extend: folded first, then out
            if doc.get("scene", 0) != 0 or tuple(s.get("name") for s in doc["scenes"]) != SHAPES:
                raise ValueError(f"two scenes must be named {' and '.join(SHAPES)}, in this order")
            shapes.append(read_glb(data, SHAPES[1])[1:])
    except ValueError as e:
        return out + [str(e)]
    count = sum(len(triangles) for _, triangles in shapes)
    if count > MAX_TRIANGLES:
        out.append(f"{count} triangles, at most {MAX_TRIANGLES}")
    extra = [k for k in ("images", "textures", "animations", "skins") if doc.get(k)]
    if extra:
        out.append(f"geometry only, found {', '.join(extra)}")
    boxes = [[(min(a), max(a)) for a in zip(*(vertices[i] for t in triangles for i in t))]
             for vertices, triangles in shapes]
    if abs(max(hi - lo for box in boxes for lo, hi in box) - 1) > TOLERANCE:
        out.append("the longest side must be 1 (of the larger shape, if there are two)")
    if any(abs(lo + hi) / 2 > TOLERANCE for box in boxes for lo, hi in box):
        out.append("not centred on the origin")
    return out


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or sorted(p for p in MODELS.glob("*") if p.is_file())
    bad = 0
    for path in files:
        found = problems(path)
        bad += bool(found)
        print(f"{path.name}: {'; '.join(found) or 'ok'}")
    print(f"{len(files) - bad} of {len(files)} ok; the app can show {len(SLUGS)} ships")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
