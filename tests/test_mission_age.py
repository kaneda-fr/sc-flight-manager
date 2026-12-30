"""The minutes since each mission was accepted, on the cockpit."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


def ages(*pairs):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = PAGE[PAGE.index("const ageText ="):PAGE.index("function ageTag(")]
    out = subprocess.run(["node", "-e", code + f"console.log(JSON.stringify({json.dumps(pairs)}.map(([a, b]) => ageText(a, Date.parse(b)))))"],
                         capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_whole_minutes_since_the_acceptance():
    at = "2026-12-30T10:00:00.250Z"
    assert ages([at, "2026-12-30T10:00:59Z"], [at, "2026-12-30T10:42:01Z"], [at, "2026-12-30T12:05:01Z"]) == ["0 min", "42 min", "125 min"]


def test_nothing_when_the_acceptance_was_not_seen_and_never_below_zero():
    now = "2026-12-30T10:00:00Z"
    assert ages([None, now], ["", now], ["junk", now], ["2026-12-30T10:00:05Z", now]) == ["", "", "", "0 min"]
