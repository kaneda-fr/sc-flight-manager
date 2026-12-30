"""The Price reader's two model files: fetched once, checked, removed. Made-up bytes from a local server."""
import asyncio
import hashlib
import re
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from scfm.ocr import models
from scfm.update_check import newest

DET, REC = b"det" * 40_000, b"rec" * 90_000
FILES = tuple(models.Model(name, len(data), hashlib.sha256(data).hexdigest())
              for name, data in (("det.onnx", DET), ("rec.onnx", REC)))
BODIES = {"det.onnx": DET, "rec.onnx": REC}


def served(test, bodies=BODIES):
    async def go():
        asked = []

        async def get(request):
            asked.append(request.match_info["name"])
            body = bodies.get(request.match_info["name"])
            return web.Response(status=404) if body is None else web.Response(body=body)
        app = web.Application()
        app.add_routes([web.get("/m/{name}", get)])
        async with TestServer(app) as server:
            await test(str(server.make_url("/m/")), asked)
    asyncio.run(go())


def fetch(folder, base, seen=None):
    return models.download(folder, (seen if seen is not None else []).append, base=base, hosts=("127.0.0.1",),
                           files=FILES)


def test_both_files_are_fetched_and_progress_is_over_both(tmp_path):
    async def go(base, asked):
        seen = []
        await fetch(tmp_path / "ocr", base, seen)
        assert asked == ["det.onnx", "rec.onnx"]
        assert seen == sorted(set(seen)) and seen[-1] == 100
        assert any(20 < p <= 31 for p in seen)          # the first file is about 30 % of both
        assert sorted(f.name for f in (tmp_path / "ocr").iterdir()) == ["det.onnx", "rec.onnx"]
        assert models.installed(tmp_path / "ocr", FILES)
    served(go)


def test_files_already_right_are_never_fetched_again(tmp_path):
    (tmp_path / "det.onnx").write_bytes(DET)
    (tmp_path / "rec.onnx").write_bytes(REC)

    async def go(base, asked):
        await fetch(tmp_path, base)
        assert asked == []
    served(go)


def test_only_the_missing_or_wrong_file_is_fetched(tmp_path):
    (tmp_path / "det.onnx").write_bytes(DET)
    (tmp_path / "rec.onnx").write_bytes(b"x" * len(REC))         # right size, wrong bytes

    async def go(base, asked):
        seen = []
        await fetch(tmp_path, base, seen)
        assert asked == ["rec.onnx"] and (tmp_path / "rec.onnx").read_bytes() == REC
        assert seen[0] >= 30 and seen[-1] == 100
    served(go)


@pytest.mark.parametrize("body", [REC[:-1] + b"x", REC[:-9], REC + b"more", None])
def test_a_bad_download_is_refused_and_nothing_is_left(tmp_path, body):
    async def go(base, asked):
        with pytest.raises(models.DownloadFailed) as error:
            await fetch(tmp_path, base)
        assert "install" not in str(error.value).lower()
        assert [f.name for f in tmp_path.iterdir()] == ["det.onnx"]
    served(go, {**BODIES, "rec.onnx": body})


def test_installed_looks_at_the_size_and_verify_at_the_bytes(tmp_path):
    assert not models.installed(tmp_path, FILES)
    (tmp_path / "det.onnx").write_bytes(DET)
    (tmp_path / "rec.onnx").write_bytes(b"x" * len(REC))
    assert models.installed(tmp_path, FILES)
    assert not models.verify(tmp_path, FILES)
    assert not (tmp_path / "rec.onnx").exists() and (tmp_path / "det.onnx").exists()
    assert not models.installed(tmp_path, FILES)
    (tmp_path / "rec.onnx").write_bytes(REC)
    assert models.verify(tmp_path, FILES)


def test_remove_deletes_both_and_their_parts(tmp_path):
    for name in ("det.onnx", "rec.onnx", "rec.onnx.part", "mine.txt"):
        (tmp_path / name).write_bytes(b"x")
    models.remove(tmp_path, FILES)
    assert [f.name for f in tmp_path.iterdir()] == ["mine.txt"]


def test_the_published_files():
    assert models.BASE == "https://github.com/kaneda-fr/sc-flight-manager/releases/download/ocr-models-1/"
    assert [(f.name, f.size, f.sha256[:8]) for f in models.FILES] == [
        ("PP-OCRv6_det_small.onnx", 9929594, "090f04ab"), ("PP-OCRv6_rec_small.onnx", 21234383, "6f327246")]


def test_the_installer_fetches_the_same_files():
    script = (Path(__file__).parents[1] / "packaging" / "scfm.iss").read_text(encoding="utf-8")
    defines = dict(re.findall(r'^#define (Ocr\w+) "?([^"\n]*?)"?\s*$', script, re.M))
    for label, model in zip(("Det", "Rec"), models.FILES):
        assert (defines[f"Ocr{label}"], int(defines[f"Ocr{label}Size"]), defines[f"Ocr{label}Hash"]) == (
            model.name, model.size, model.sha256)
    assert defines["OcrUrl"] == models.BASE
    assert re.search(r"Name: pricereader; .*Flags: unchecked; Check: NeedsPriceReader", script)


def test_the_models_tag_is_not_a_version():
    assert newest([{"tag_name": "ocr-models-1"}]) is None
    assert newest([{"tag_name": "ocr-models-1"}, {"tag_name": "v0.2.3"}]) == (0, 2, 3)
