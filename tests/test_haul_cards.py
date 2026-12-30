"""HAUL cards: the jump gates before a stop, and no room figure that repeats the hold's capacity (user, 2026-12-30)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


def js(name, call):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = re.search(rf"^const {name} = .*?;\n", PAGE, re.S | re.M).group(0)
    out = subprocess.run(["node", "-e", code + f"console.log(JSON.stringify({call}))"], capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def jump(gate, system):
    return {"gate": gate, "exit": "x", "system": system}


NYX_TO_STANTON = [jump("Pyro Gateway", "Pyro"), jump("Stanton Gateway", "Stanton")]


@pytest.mark.parametrize("here, left", [("Nyx System", 2), ("Pyro System", 1), ("Stanton System", 0), (None, 2)])
def test_a_jump_already_made_is_no_longer_shown(here, left):
    assert js("jumpsLeft", f"jumpsLeft({json.dumps(NYX_TO_STANTON)}, {json.dumps(here)})") == NYX_TO_STANTON[2 - left:]


@pytest.mark.parametrize("free, load, before, shown", [
    (512, 66, 512, None),       # an empty hold: the capacity is already at the top
    (400, 66, 400, 400),        # part of it is taken
    (512, 66, 300, 300),
    (40, 66, 512, 40),          # it does not fit now: always said
    (512, 66, None, None),
])
def test_the_room_is_shown_only_when_it_is_not_the_capacity(free, load, before, shown):
    assert js("roomShown", f"roomShown({free}, {load}, {json.dumps(before)}, 512)") == shown


@pytest.mark.parametrize("free, capacity, over, shown", [
    (512, 512, False, False), (446, 512, False, True), (0, 512, False, True), (20, 512, True, True), (None, None, False, True)])
def test_the_free_space_of_an_empty_hold_is_its_capacity(free, capacity, over, shown):
    assert js("freeShown", f"freeShown({json.dumps(free)}, {json.dumps(capacity)}, {json.dumps(over)})") is shown
