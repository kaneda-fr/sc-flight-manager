"""The game stops sending both fuel levels while the engines are cut in quantum: the gauges keep the last ones, greyed (user, 2026-12-30)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


def seen(*readings):
    """What the gauge shows after each (ship, level): [level, old]."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = re.search(r"^const fuelSeen = .*?^};\n", PAGE, re.S | re.M).group(0)
    call = (f"const kept = {{}}; console.log(JSON.stringify({json.dumps(readings)}"
            ".map(([ship, x]) => { const s = fuelSeen(kept, ship, x); return [s.x, s.old]; })))")
    out = subprocess.run(["node", "-e", code + call], capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_last_level_stays_until_the_game_sends_one_again():
    assert seen(("Hull B", .91), ("Hull B", None), ("Hull B", .84)) == [[.91, False], [.91, True], [.84, False]]


def test_an_empty_tank_is_a_reading():
    assert seen(("Hull B", .1), ("Hull B", 0), ("Hull B", None)) == [[.1, False], [0, False], [0, True]]


def test_nothing_is_kept_for_another_ship_nor_shown_without_one():
    assert seen(("Hull B", .91), (None, None), ("Hull B", None), ("Wolf", None)) == [[.91, False], [None, False], [.91, True], [None, False]]
