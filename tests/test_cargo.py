"""WP5: CargoBook (pure), its persistence and the packaged ship table."""
import asyncio
import json

import pytest

from scfm.cargo import CargoBook, CargoUnavailable, load_book, load_table, save_book

TABLE = {"DRAK_Cutlass_Black": 46, "MISC_Freelancer": 66}


def book(**kw):
    b = CargoBook(TABLE, **kw)
    b.follow("DRAK_Cutlass_Black", "Drake Cutlass Black")
    return b


def test_no_ship_known_is_unavailable():
    b = CargoBook(TABLE)
    assert b.status() is None
    with pytest.raises(CargoUnavailable):
        b.load(5, at=0)


def test_capacity_is_override_then_table_then_none():
    b = book()
    s = b.status()
    assert (s["capacity_scu"], s["capacity_source"]) == (46, "table")
    b.set_capacity(60, at=0)
    s = b.status()
    assert (s["capacity_scu"], s["capacity_source"]) == (60, "override")
    b.clear_capacity(at=0)
    assert b.status()["capacity_source"] == "table"
    b.follow("RSI_Unknown", "Mystery")
    s = b.status()
    assert (s["capacity_scu"], s["capacity_source"]) == (None, None) and s["over_capacity"] is False


def test_status_shape_and_load_unload():
    b = book()
    out = b.load(10, at=100.0, where="Lorville")
    assert set(out) == {"class_name", "ship_name", "capacity_scu", "capacity_source",
                        "loaded_scu", "over_capacity", "log", "hull", "art"}
    assert out["class_name"] == "DRAK_Cutlass_Black" and out["ship_name"] == "Drake Cutlass Black"
    assert out["loaded_scu"] == 10 and out["log"] == [
        {"at": 100.0, "delta": 10, "loaded_scu": 10, "where": "Lorville"}]
    out = b.unload(4, at=101.0)
    assert out["loaded_scu"] == 6 and out["log"][-1]["delta"] == -4 and out["log"][-1]["where"] is None


def test_unload_never_goes_below_zero_and_logs_the_real_change():
    b = book()
    b.load(3, at=0)
    out = b.unload(10, at=1)
    assert out["loaded_scu"] == 0 and out["log"][-1]["delta"] == -3


def test_set_loaded_logs_the_difference_and_over_capacity():
    b = book()
    out = b.set_loaded(50, at=0)
    assert out["loaded_scu"] == 50 and out["over_capacity"] is True and out["log"][-1]["delta"] == 50
    out = b.set_loaded(46, at=1)
    assert out["over_capacity"] is False


def test_log_keeps_the_last_ten():
    b = book()
    for i in range(15):
        b.load(1, at=i)
    log = b.status()["log"]
    assert len(log) == 10 and log[0]["at"] == 5 and log[-1]["at"] == 14


@pytest.mark.parametrize("bad", [-1, 100001, float("nan"), float("inf"), "5", None, True])
def test_validation(bad):
    b = book()
    for op in (b.load, b.unload, b.set_loaded, b.set_capacity):
        with pytest.raises(ValueError):
            op(bad, at=0)


def test_boundaries_and_rounding():
    b = book()
    assert b.set_loaded(0, at=0)["loaded_scu"] == 0
    assert b.set_loaded(100000, at=0)["loaded_scu"] == 100000
    b.set_loaded(0, at=0)
    b.load(0.1, at=0)
    assert b.load(0.2, at=0)["loaded_scu"] == 0.3


def test_ships_are_independent_and_follow_the_last_one():
    b = book()
    b.load(10, at=0)
    b.follow("MISC_Freelancer", "MISC Freelancer")
    assert b.status()["loaded_scu"] == 0 and b.status()["capacity_scu"] == 66
    b.follow("DRAK_Cutlass_Black", "Drake Cutlass Black")
    assert b.status()["loaded_scu"] == 10


def test_follow_reports_change():
    b = CargoBook(TABLE)
    assert b.follow("A", "a") is True and b.follow("A", "a") is False
    assert b.follow("A", "A renamed") is True and b.status()["ship_name"] == "A renamed"


def test_persistence_round_trip(tmp_path):
    path = tmp_path / "cargo.json"
    b = book()
    b.load(12, at=5.0, where="X")
    b.set_capacity(70, at=6.0)
    asyncio.run(save_book(b, path))
    again = asyncio.run(load_book(path, TABLE))
    s = again.status()
    assert s["class_name"] == "DRAK_Cutlass_Black" and s["loaded_scu"] == 12
    assert (s["capacity_scu"], s["capacity_source"]) == (70, "override") and len(s["log"]) == 1


def test_missing_or_corrupt_file_gives_an_empty_book(tmp_path):
    assert asyncio.run(load_book(tmp_path / "nope.json", TABLE)).status() is None
    p = tmp_path / "c.json"
    for junk in ("{nope", "[]", json.dumps({"ships": 5}),
                 json.dumps({"ships": {"A": {"loaded_scu": "x", "log": 3}}, "last": "A"})):
        p.write_text(junk)
        b = asyncio.run(load_book(p, TABLE))
        s = b.status()
        assert s is None or s["loaded_scu"] == 0


def test_corrupt_entries_do_not_poison_good_ones(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"last": "B", "ships": {
        "A": "junk", "B": {"loaded_scu": 5, "capacity_override": -3, "ship_name": "Bee",
                           "log": [{"at": 1, "delta": 5, "loaded_scu": 5, "where": None}, "x"]}}}))
    s = asyncio.run(load_book(p, TABLE)).status()
    assert s["loaded_scu"] == 5 and s["capacity_source"] is None and len(s["log"]) == 1


def test_packaged_table_loads_and_is_positive():
    table = asyncio.run(load_table())
    assert table and all(isinstance(v, (int, float)) and v > 0 for v in table.values())


def test_missing_table_is_empty(tmp_path):
    assert asyncio.run(load_table(tmp_path / "none.json")) == {}
    bad = tmp_path / "t.json"
    bad.write_text('{"ships": {"A": -1, "B": 4, "C": "x"}}')
    assert asyncio.run(load_table(bad)) == {"B": 4}
