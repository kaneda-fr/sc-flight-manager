"""One signal for where to go: the stop's number, cyan for the next one; green is for what is done (cockpit, MISSION; user, 2026-12-30)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")


def leg(action, place, goods="Food", done=False):
    return {"action": action, "place": place, "goods": goods, "done": done}


def row(mid, *legs):
    return {"id": mid, "legs": list(legs)}


def route(stops, **n):
    return {"approx": False, "stops": stops, "missions": {k: {"n": v, "next": f"Deliver Food to {stops[v - 1]}", "parcels": []} for k, v in n.items()}}


def plan(rows, way, near):
    """near: {place: 0 where the player is, 1 where they are flying to}"""
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    code = re.search(r"^const canDo = .*?^}\n", PAGE, re.S | re.M).group(0)
    call = (f"const near = {json.dumps(near)}, p = stopPlan({json.dumps(rows)}, {json.dumps(way)}, x => x, x => near[x] ?? null);"
            "console.log(JSON.stringify({of: p.of, renum: [1, 2, 3].map(p.renum)}))")
    out = subprocess.run(["node", "-e", code + call], capture_output=True, encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def seen(result):
    return {k: (v["n"], v["place"], [s["action"] for s in v["steps"]]) for k, v in result["of"].items()}


A, B = row("a", leg("pickup", "Area18")), row("b", leg("dropoff", "Covalex"))


def test_the_numbers_are_those_of_the_route():
    got = plan([A, B], route(["Covalex", "Area18"], a=2, b=1), {})
    assert seen(got) == {"a": (2, "Area18", ["pickup"]), "b": (1, "Covalex", ["dropoff"])} and got["renum"] == [1, 2, 3]


def test_where_the_player_is_or_flies_to_becomes_the_first_stop():
    got = plan([A, B], route(["Covalex", "Area18"], a=2, b=1), {"Area18": 1})
    assert seen(got) == {"a": (1, "Area18", ["pickup"]), "b": (2, "Covalex", ["dropoff"])} and got["renum"] == [2, 1, 3]
    assert seen(plan([A, B], route(["Covalex", "Area18"], a=2, b=1), {"Area18": 1, "Covalex": 0}))["b"][0] == 1   # here, before the target
    got = plan([A, row("c", leg("pickup", "Seraphim"))], route(["Area18"], a=1), {"Seraphim": 1})
    assert seen(got)["c"][0] == 1 and seen(got)["a"][0] == 2                     # a stop of its own, not on the route


def test_a_drop_off_whose_pickup_is_left_does_not_make_a_stop():
    late = row("a", leg("pickup", "Covalex"), leg("dropoff", "Area18"))
    assert seen(plan([late], route(["Covalex", "Area18"], a=1), {"Area18": 0})) == {"a": (1, "Covalex", ["pickup"])}


def test_goods_already_loaded_leave_their_place_to_the_others():
    legs = leg("pickup", "Area18", "Waste", done=True), leg("pickup", "Area18", "Iron"), leg("pickup", "Area18", "Tin")
    got = plan([row("a", *legs)], route(["Area18"], a=1), {})
    assert [s["goods"] for s in got["of"]["a"]["steps"]] == ["Iron", "Tin"]


def test_without_an_order_a_shared_place_has_no_number():
    got = plan([A, row("d", leg("pickup", "Area18")), B], None, {})
    assert seen(got) == {"a": (None, "Area18", ["pickup"]), "d": (None, "Area18", ["pickup"]), "b": (None, None, [])}


def test_the_goods_and_the_colour_are_for_the_next_stop_only():
    assert "if (s.n === 1 && goods.length)" in PAGE
    body = PAGE[PAGE.index("function paintOpenMissions"):PAGE.index("function paintMission(")]
    assert '"meet"' not in body and "goingTo(" not in body


def test_the_number_is_between_the_arrow_and_the_place_as_on_the_tracked_mission():
    assert 'where.append(flag, ...(s.n ? [stopNo(s.n)] : []), el("em", null, s.place || text));' in PAGE
    assert ".rows.routed" not in PAGE                        # no column of its own
