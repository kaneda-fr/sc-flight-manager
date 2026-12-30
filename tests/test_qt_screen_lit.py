"""The QUANTUM TRAVEL screen is lit in the QT operator mode only (user, 2026-12-30)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("operator, master, drive, lit", [
    ("QUANTUM_NAVIGATION", "NAVIGATION", "IDLE", True),
    ("QUANTUM_NAVIGATION", "SCM", "IDLE", True),
    ("QUANTUM_NAVIGATION", "NAVIGATION", "OFF", True),      # OFF may only mean that the drive is idle
    ("SCANNING", "SCM", "IDLE", False),
    ("COMBAT", "SCM", "IDLE", False),
    ("COMBAT", "NAVIGATION", "IDLE", False),
    ("COMBAT", "SCM", "TRAVELING", True),                   # a jump under way always shows
    ("COMBAT", "SCM", "ALIGNING", True),
    (None, "NAVIGATION", "IDLE", True),                     # no operator mode: NAV decides, as before
    (None, "SCM", "IDLE", False),
    (None, None, "OFF", False),
    (None, None, "IDLE", True),
])
def test_the_quantum_screen_follows_the_operator_mode(operator, master, drive, lit):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = re.search(r"^const qtLit = .*?;\n", PAGE, re.S | re.M).group(0)
    call = f"console.log(JSON.stringify(qtLit({json.dumps(operator)}, {json.dumps(master)}, {json.dumps(drive)})))"
    out = subprocess.run(["node", "-e", code + call], capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) is lit
