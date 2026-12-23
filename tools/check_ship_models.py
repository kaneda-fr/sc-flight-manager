"""Check the 3D ship models of the holo view (scfm/ui/static/ships3d/<slug>.glb).

  uv run python tools/check_ship_models.py            all models in the folder
  uv run python tools/check_ship_models.py FILE ...   these files

Rules: original low-poly models drawn for this app (nothing from the game files), named like
the drawing in static/ships (`<slug>-extended` for a Hull A, B or C with its arms out); nose towards +Z, up +Y; centred, longest side 1; geometry only.
The nose direction and the likeness cannot be checked here: look at the result."""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from scfm.ship_art import MODELS as NAMES  # noqa: E402

MODELS = ROOT / "scfm" / "ui" / "static" / "ships3d"
MAX_BYTES, MAX_TRIANGLES, TOLERANCE = 100_000, 2_000, 0.02
_SCALARS = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}


def write_glb(path: Path, vertices, triangles) -> None:
    """One mesh, positions and 16-bit indices only."""
    pos = b"".join(struct.pack("<3f", *v) for v in vertices)
    idx = b"".join(struct.pack("<3H", *t) for t in triangles)
    idx += b"\0" * (-len(idx) % 4)
    axes = list(zip(*vertices))
    doc = {"asset": {"version": "2.0", "generator": "scfm"}, "scene": 0,
           "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
           "buffers": [{"byteLength": len(pos) + len(idx)}],
           "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                           {"buffer": 0, "byteOffset": len(pos), "byteLength": len(idx)}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(vertices),
                          "type": "VEC3", "min": [min(a) for a in axes], "max": [max(a) for a in axes]},
                         {"bufferView": 1, "componentType": 5123, "count": 3 * len(triangles),
                          "type": "SCALAR"}]}
    head = json.dumps(doc, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    body = (struct.pack("<II", len(head), 0x4E4F534A) + head
            + struct.pack("<II", len(pos + idx), 0x004E4942) + pos + idx)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)


def read_glb(data: bytes) -> tuple[dict, list[tuple], list[tuple]]:
    """(document, vertices, triangles). Raises ValueError on what the page cannot draw."""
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
        vertices, triangles = [], []
        for mesh in doc["meshes"]:
            for prim in mesh["primitives"]:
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
    out = [] if path.suffix == ".glb" and path.stem in NAMES else ["no ship uses this name"]
    if len(data) > MAX_BYTES:
        out.append(f"{len(data)} bytes, at most {MAX_BYTES}")
    try:
        doc, vertices, triangles = read_glb(data)
    except ValueError as e:
        return out + [str(e)]
    if len(triangles) > MAX_TRIANGLES:
        out.append(f"{len(triangles)} triangles, at most {MAX_TRIANGLES}")
    extra = [k for k in ("images", "textures", "animations", "skins") if doc.get(k)]
    if extra:
        out.append(f"geometry only, found {', '.join(extra)}")
    axes = [(min(a), max(a)) for a in zip(*(vertices[i] for t in triangles for i in t))]
    if abs(max(hi - lo for lo, hi in axes) - 1) > TOLERANCE:
        out.append("the longest side must be 1")
    if any(abs(lo + hi) / 2 > TOLERANCE for lo, hi in axes):
        out.append("not centred on the origin")
    return out


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or sorted(p for p in MODELS.glob("*") if p.is_file())
    bad = 0
    for path in files:
        found = problems(path)
        bad += bool(found)
        print(f"{path.name}: {'; '.join(found) or 'ok'}")
    print(f"{len(files) - bad} of {len(files)} ok; {len(NAMES)} models can exist")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
