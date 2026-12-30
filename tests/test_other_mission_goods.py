"""What to carry at a common place, in short, after its name (cockpit, OTHERS OPEN; user, 2026-12-30)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


def run(calls, fit="99"):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = "\n".join(re.search(rf"const {name} = .*", PAGE).group(0) for name in ("shortGoods", "goodsText"))
    out = subprocess.run(["node", "-e", f"{code}\nconsole.log(JSON.stringify({json.dumps(calls)}.map(g => goodsText(g, {fit}))))"],
                         capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_words_that_say_little_go():
    assert run([["Food Supplies"], ["Food nonperishable"], ["Medical Supply"], ["Construction Materials"], ["HLX99 Processors"],
                ["Iron (Ore)"], ["Supplies"]]) == ["Food", "Food", "Medical", "Construction", "HLX99 Processors", "Iron (Ore)", "Supplies"]


def test_as_many_goods_as_fit_then_how_many_more():
    three = ["Food Supplies", "Waste", "Iron (Ore)"]
    assert run([three], "3") == ["Food · Waste · Iron (Ore)"]
    assert run([three], "2") == ["Food · Waste +1"]
    assert run([three], "1") == ["Food +2"]
    assert run([three, ["Waste"]], "0") == ["+3", "+1"]


def test_the_same_goods_once_and_none_when_unknown():
    assert run([["Food Supplies", "Food nonperishable"], ["Waste", None, "Waste"], [None], []]) == ["Food", "Waste", "", ""]


def test_the_short_bar_is_full_only_when_done_and_empty_only_at_the_start():
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = re.search(r"const shortPart = .*", PAGE).group(0)
    out = subprocess.run(["node", "-e", code + "\nconsole.log(JSON.stringify([[0,12],[1,12],[6,12],[11,12],[12,12]].map(([d, t]) => Math.round(shortPart(d, t) * 6))))"],
                         capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [0, 1, 3, 5, 6]
    assert "bar = r.total ? segs(6," in PAGE and "bar.set(shortPart(r.done, r.total))" in PAGE
