"""The tracked haul's delivered amount, on the cockpit's MISSION panel."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


def test_the_amount_left_is_not_written_beside_done_and_total():
    """0/146 says it already (user, 2026-12-30)."""
    text = re.search(r"m\.scuV\.textContent = `(.*?)`;", PAGE).group(1)
    assert text == "${fmtScu(dl.done)}/${fmtScu(dl.total)}"


def test_a_stop_s_words_keep_its_total_only():
    """What is done is at the end of the line (user, 2026-12-30)."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = re.search(r"const stopText = .*", PAGE).group(0)
    texts = ["Deliver 0/146 SCU of Waste to Area18", "Collect 12/1,146 SCU of Waste from Port Tressler", "Deliver 0/127 SCU to Area18.",
             "Collect Waste from Lorville.", "Deliver 0/3 boxes to Area18", ""]
    out = subprocess.run(["node", "-e", code + f"\nconsole.log(JSON.stringify({json.dumps(texts)}.map(stopText)))"],
                         capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["Deliver 146 SCU of Waste to Area18", "Collect 1,146 SCU of Waste from Port Tressler",
                                      "Deliver 127 SCU to Area18.", *texts[3:]]
    assert "s.scu && num(s.scu.total) ? stopText(s.text)" in PAGE and "scu ? stopText(c.objective)" in PAGE
