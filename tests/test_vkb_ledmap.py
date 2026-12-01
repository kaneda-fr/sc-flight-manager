import json
import logging
import os

import pytest

from scfm.vkb import ledmap
from scfm.vkb.inventory import SEM_LEDS
from scfm.vkb.ledmap import EVO_SLOTS, SEM_SLOTS, LedMap

EVO_PID, NXT_PID, COMPOSITE = 0x0200, 0x2204, 0xBEEF


def test_evo_defaults_for_a_device_without_sem(tmp_path):
    m = LedMap(tmp_path / "m.json")
    assert m.get(EVO_PID, False) == {"GRIP_OVAL": 10, "GRIP_ROUND": 11, "BASE_1": 0, "BASE_2": 0}
    assert list(EVO_SLOTS) == ["GRIP_OVAL", "GRIP_ROUND", "BASE_1", "BASE_2"]
    assert EVO_SLOTS["BASE_2"] == "Base left"


def test_sem_slots_on_a_known_nxt_pid_use_the_inventory_ids(tmp_path):
    m = LedMap(tmp_path / "m.json")
    for pid in (0x2204, 0x2214):
        got = m.get(pid, True)
        assert {s: got[s] for s in SEM_SLOTS} == SEM_LEDS


def test_sem_slots_on_any_other_pid_are_shifted_by_two(tmp_path):
    got = LedMap(tmp_path / "m.json").get(COMPOSITE, True)
    assert got["A1"] == 12 and got["GEAR_L"] == 17 and got["GEAR_R"] == 19
    assert got["GRIP_OVAL"] == 10 and got["BASE_1"] == 0     # EVO slots come along


def test_a_device_without_sem_has_no_sem_slots(tmp_path):
    assert not set(SEM_SLOTS) & set(LedMap(tmp_path / "m.json").get(COMPOSITE, False))


def test_overrides_merge_over_defaults_and_persist(tmp_path):
    path = tmp_path / "m.json"
    m = LedMap(path)
    m.set(COMPOSITE, "GEAR_L", 15)
    m.set(COMPOSITE, "BASE_2", 1)
    m.set(COMPOSITE, "BASE_1", None)
    again = LedMap(path).get(COMPOSITE, True)
    assert again["GEAR_L"] == 15 and again["BASE_2"] == 1 and again["BASE_1"] is None
    assert again["A1"] == 12                                  # untouched default
    assert json.loads(path.read_text())["0xBEEF"]["GEAR_L"] == 15
    assert LedMap(path).get(EVO_PID, False)["BASE_2"] == 0  # per PID: the default


def test_set_validates(tmp_path):
    m = LedMap(tmp_path / "m.json")
    for bad in (-1, 256, "3", 1.5, True):
        with pytest.raises(ValueError):
            m.set(EVO_PID, "BASE_1", bad)
    with pytest.raises(ValueError):
        m.set(EVO_PID, "NOPE", 3)
    assert m.get(EVO_PID, False)["BASE_1"] == 0
    assert not (tmp_path / "m.json").exists()


def test_save_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / "m.json"
    m = LedMap(path)
    m.set(EVO_PID, "BASE_2", 1)
    before = path.read_text()
    real = os.replace
    calls = []
    monkeypatch.setattr(ledmap.os, "replace", lambda a, b: (calls.append((a, b)), real(a, b))[1])
    m.set(EVO_PID, "BASE_2", 2)
    assert calls and calls[0][1] == path and calls[0][0] != path   # temp file, then replace
    assert sorted(p.name for p in tmp_path.iterdir()) == ["m.json"]
    # a crash before the replace leaves the old file whole
    monkeypatch.setattr(ledmap.os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("boom")))
    m.set(EVO_PID, "BASE_2", 3)
    assert json.loads(path.read_text())["0x0200"]["BASE_2"] == 2 and before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["m.json"]


def test_corrupt_or_missing_file_gives_defaults(tmp_path, caplog):
    path = tmp_path / "m.json"
    assert LedMap(path).get(EVO_PID, False)["GRIP_OVAL"] == 10      # missing
    for junk in ("{not json", "[1, 2]", '{"0x0200": 5}', '{"zzz": {"BASE_1": 3}}'):
        path.write_text(junk)
        with caplog.at_level(logging.WARNING):
            got = LedMap(path).get(EVO_PID, False)
        assert got == {"GRIP_OVAL": 10, "GRIP_ROUND": 11, "BASE_1": 0, "BASE_2": 0}, junk
    assert caplog.records


def test_bad_values_inside_a_valid_file_are_ignored(tmp_path):
    path = tmp_path / "m.json"
    path.write_text('{"0x0200": {"BASE_1": 999, "BASE_2": 4, "WHAT": 1, "GRIP_OVAL": "x"}}')
    got = LedMap(path).get(EVO_PID, False)
    assert got["BASE_1"] == 0 and got["BASE_2"] == 4 and got["GRIP_OVAL"] == 10


def test_without_a_path_it_is_memory_only():
    m = LedMap(None)
    m.set(EVO_PID, "BASE_2", 1)
    assert m.get(EVO_PID, False)["BASE_2"] == 1


@pytest.mark.parametrize("pid", [0x0204, 0x0205])
def test_evo_sem_pids_use_mobiflights_evo_sem_ids(pid):
    # MobiFlight vkbsim_gladiator_evo_{r,l}_sem.joystick.json: SEM A1..Gear R = 12..19
    ids = LedMap(None).get(pid, True)
    assert [ids[s] for s in ("A1", "A2", "B1", "B2", "B3", "GEAR_L", "GEAR_C", "GEAR_R")] == list(range(12, 20))


def test_base_slots_share_id_0():
    ids = LedMap(None).get(0x0200, False)
    assert ids["BASE_1"] == 0 and ids["BASE_2"] == 0
