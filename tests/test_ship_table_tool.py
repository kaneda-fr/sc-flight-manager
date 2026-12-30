import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_ship_table as tool  # noqa: E402


def test_extract_keeps_positive_capacities_sorted_and_ignores_junk():
    got = tool.extract([
        {"class_name": "B_Ship", "cargo_capacity": 96},
        {"class_name": "A_Ship", "cargo_capacity": 2.5},
        {"class_name": "Z_None", "cargo_capacity": 0},
        {"class_name": "Y_Null", "cargo_capacity": None},
        {"class_name": "", "cargo_capacity": 4},
        {"cargo_capacity": 4},
        {"class_name": "T", "cargo_capacity": True},
    ])
    assert list(got) == ["A_Ship", "B_Ship"] and got["A_Ship"] == 2.5


def test_build_pages_until_last_page():
    pages = {1: {"meta": {"last_page": 2}, "data": [{"class_name": "B", "cargo_capacity": 2}]},
             2: {"meta": {"last_page": 2}, "data": [{"class_name": "A", "cargo_capacity": 1}]}}
    seen = []
    table = tool.build(lambda n: seen.append(n) or pages[n], datetime.date(2026, 12, 21))
    assert seen == [1, 2]
    assert table == {"source": "api.star-citizen.wiki", "generated": "2026-12-21",
                     "ships": {"A": 1, "B": 2}, "longest_side_m": {}}


def test_the_sizes_are_the_longest_side_of_every_ship_that_has_one():
    got = tool.sizes([
        {"class_name": "B_Long", "sizes": {"length": 71.04, "beam": 16.7}},
        {"class_name": "A_Wide", "sizes": {"length": 20, "beam": 31.5}},
        {"class_name": "C_None", "sizes": None},
        {"class_name": "D_Half", "sizes": {"length": 20, "beam": None}},
        {"class_name": "E_Zero", "sizes": {"length": 0, "beam": 0}},
        {"sizes": {"length": 9, "beam": 9}},
    ])
    assert list(got.items()) == [("A_Wide", 31.5), ("B_Long", 71.0)]
