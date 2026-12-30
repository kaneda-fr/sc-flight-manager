"""The seconds left until the quantum drive is locked on its target."""
from types import SimpleNamespace

import pytest

from scfm.core import Core
from scfm.lock_countdown import LockCountdown
from scfm.state.tri import Known
from scfm.ui.server import StatusHub


def run(readings):
    count = LockCountdown()
    return [count.seconds(ratio, now) for now, ratio in readings]


def test_a_usual_calibration_counts_five_to_one():
    got = run((t / 10, t / 50) for t in range(50))
    assert got[0] is None                                       # nothing has moved yet
    assert [got[t] for t in (1, 9, 11, 21, 31, 41, 49)] == [5, 5, 4, 3, 2, 1, 1]
    assert got[1:] == sorted(got[1:], reverse=True)             # it never goes back up


def test_a_slower_drive_is_followed():
    got = run((t / 10, t / 100) for t in range(100))            # 10 s
    assert got[50] == pytest.approx(5, abs=1) and got[80] in (2, 3)


def test_off_the_target_it_waits_and_goes_on():
    count = LockCountdown()
    for t in range(21):
        before = count.seconds(t / 50, t / 10)
    assert count.seconds(.4, 4) == before == 3                  # 2 s without a move
    assert count.seconds(.42, 4.1) == 3


def test_it_says_nothing_when_locked_falling_or_unknown():
    assert run([(0, .9), (.1, .996)])[-1] is None
    assert run([(0, .9), (.1, .7), (.2, .7)])[1:] == [None, None]   # cleared after a jump
    assert run([(0, .2), (.1, .22), (.2, None), (.3, .5)])[-1] is None
    assert run([(0, 0), (.1, 0)]) == [None, None]


def test_a_new_calibration_starts_again():
    got = run([(0, .7), (.1, .72), (.2, 0), (.3, .02)])
    assert got[1] == 2 and got[2] is None and got[3] == 5


def test_the_core_gives_it_only_before_the_lock():
    core, now = Core(StatusHub()), [0.0]
    core._clock = lambda: now[0]

    def at(t, ratio, state="IDLE"):
        now[0] = t
        quantum = {"state": state, "calibration_ratio": ratio, "destination": None, "fuel_per_gm": None}
        core._predict_jump(quantum, SimpleNamespace(vehicle_class_name=Known("X")))
        return quantum["lock_seconds"]

    assert at(0, 0) is None and at(.1, .02) == 5 and at(2.1, .42) == 3
    assert at(5, 1.0) is None                                   # LOCK
    assert at(6, 1.0, "TRAVELING") is None
    assert at(7, .02) is None and at(7.1, .04, "COOLDOWN") is None
