"""The speed in FLIGHT DATA: Mm/s in quantum, where km/s has six digits (user, 2026-12-30)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


def test_the_unit_follows_the_speed():
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = re.search(r"const speedText = .*", PAGE).group(0)
    speeds = [None, 0, 212.4, 999.4, 1234, 999_940, 1_000_000, 12_345_678, 198_000_000, 1_234_000_000]
    out = subprocess.run(["node", "-e", code + f"\nconsole.log(JSON.stringify({json.dumps(speeds)}.map(speedText)))"],
                         capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [[None], ["0", "m/s"], ["212", "m/s"], ["999", "m/s"], ["1.2", "km/s"], ["999.9", "km/s"],
                                      ["1.00", "Mm/s"], ["12.3", "Mm/s"], ["198", "Mm/s"], ["1234", "Mm/s"]]
    assert 'put("speed", speedText(spd),' in PAGE
