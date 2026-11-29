import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
from discover_vkb import changed_bits, parse_ids, set_bits  # noqa: E402


def test_parse_ids_accepts_lists_and_ranges():
    assert parse_ids("0,10-12, 15") == [0, 10, 11, 12, 15]


@pytest.mark.parametrize("bad", ["", "a", "12-10", "300"])
def test_parse_ids_rejects_nonsense(bad):
    with pytest.raises(ValueError):
        parse_ids(bad)


def test_changed_bits_reports_byte_bit_and_direction():
    assert changed_bits(bytes([0b0000_0001, 0]), bytes([0b0000_0010, 0b1000_0000])) == [
        (0, 0, False), (0, 1, True), (1, 7, True)]


def test_set_bits_lists_every_held_bit():
    assert set_bits(bytes([0b101, 0, 0b1])) == [(0, 0), (0, 2), (2, 0)]
