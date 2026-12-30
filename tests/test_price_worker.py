"""The reading child process: started once, ended with SCFM, never taking SCFM with it."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scfm.ocr import worker

ECHO = """
import json, sys
for n, line in enumerate(sys.stdin, 1):
    asked = json.loads(line)
    print("not a reply")
    print(json.dumps({"side": "buy", "missed": n, "rows": [{"side": "buy", "name": asked["path"],
          "commodity": asked["commodities"][0], "scu": 3, "price": 9, "sure": True}]}), flush=True)
"""


def child(code, **kw):
    return worker.Child(Path("models"), command=[sys.executable, "-c", code], **kw)


def test_one_child_reads_picture_after_picture_and_ends_when_closed():
    async def go():
        reader = child(ECHO)
        first = await reader.read(Path("é.jpg"), ["Tin"])
        process = reader.process
        second = await reader.read(Path("b.jpg"), ["Salt"])
        assert reader.process is process and (first.missed, second.missed) == (1, 2)
        assert first.rows == (worker.Row("buy", "é.jpg", "Tin", 3, 9, True),) and first.side == "buy"
        await reader.close()
        assert reader.process is None and process.returncode == 0           # its input closed: it left
        await reader.close()
        assert (await reader.read(Path("c.jpg"), ["Tin"])).missed == 1     # a new one for the next picture
        await reader.close()
    asyncio.run(go())


@pytest.mark.parametrize("code, timeout", [("import sys; sys.stdin.readline()", 30), ("raise SystemExit(3)", 30),
                                           ("import time; time.sleep(60)", 0.5),
                                           ("import sys; sys.stdin.readline(); print('[1]', flush=True); "
                                            "print(end='')", 30)])
def test_a_child_that_dies_or_hangs_is_ended_and_the_picture_is_unreadable(code, timeout):
    async def go():
        reader = child(code, timeout=timeout)
        with pytest.raises(worker.ReadFailed):
            await reader.read(Path("a.jpg"), [])
        assert reader.process is None
    asyncio.run(go())


def test_closing_during_a_read_ends_the_child_at_once():
    async def go():
        reader = child("import time; time.sleep(60)")
        reading = asyncio.create_task(reader.read(Path("a.jpg"), []))
        for _ in range(200):
            if reader.process is not None:
                break
            await asyncio.sleep(.01)
        process = reader.process
        await asyncio.wait_for(reader.close(), 10)
        assert process.returncode is not None
        with pytest.raises(worker.Closed):
            await reading
    asyncio.run(go())


def test_the_real_child_says_so_when_the_models_are_not_there(tmp_path):
    async def go():
        reader = worker.Child(tmp_path / "none")
        with pytest.raises(worker.EngineFailed):
            await reader.read(tmp_path / "a.jpg", ["Tin"])
        process = reader.process
        await reader.close()
        assert process.returncode == 0
    asyncio.run(go())


def test_the_real_child_loads_the_engine_and_leaves_when_its_input_closes(tmp_path):
    done = subprocess.run([sys.executable, "-m", "scfm", "--read-pictures", str(tmp_path)],
                          input=b'{"check": true}\n', capture_output=True, timeout=60)
    assert done.returncode == 0 and json.loads(done.stdout) == {"ok": True}


def test_scfm_itself_never_loads_numpy_or_onnxruntime():
    code = ("import sys, scfm.app, scfm.price_reader, scfm.ocr.worker, scfm.ocr.models\n"
            "print(sorted({m.split('.')[0] for m in sys.modules} & {'numpy', 'onnxruntime'}))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True)
    assert done.stdout.strip() == "[]"
