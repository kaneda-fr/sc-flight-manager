import dataclasses

import pytest

from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known, describe, is_known, value_or


def test_known_wraps_a_value_and_compares_by_value():
    assert Known(3) == Known(3) and Known(3) != Known(4)
    assert Known(False) != UNKNOWN


def test_known_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Known(1).value = 2


def test_markers_are_distinct_singletons():
    assert UNKNOWN is not UNSUPPORTED and UNKNOWN != UNSUPPORTED
    assert repr(UNKNOWN) == "UNKNOWN" and repr(UNSUPPORTED) == "UNSUPPORTED"


def test_is_known():
    assert is_known(Known(False))
    assert not is_known(UNKNOWN) and not is_known(UNSUPPORTED)


def test_value_or_never_turns_a_marker_into_a_value_except_the_default():
    assert value_or(Known(0), 9) == 0
    assert value_or(UNKNOWN, 9) == 9 and value_or(UNSUPPORTED, 9) == 9


def test_describe_keeps_unsupported_distinct_in_reasons():
    assert describe(Known("DEPLOYED")) == "DEPLOYED"
    assert describe(Known(False)) == "False"
    assert describe(UNKNOWN) == "unknown"
    assert describe(UNSUPPORTED) == "unsupported"
