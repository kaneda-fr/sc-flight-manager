"""The seconds left until the quantum drive is locked on its target."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from scfm.core import Core
from scfm.lock_countdown import SPOOL_PACE, JumpCountdown, LockCountdown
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
        quantum = {"state": state, "calibration_ratio": ratio, "spool_ratio": 1.0, "destination": None, "fuel_per_gm": None}
        core._predict_jump(quantum, SimpleNamespace(vehicle_class_name=Known("X")))
        return quantum["jump_in"]

    assert at(0, 0) is None and at(.1, .02) == 5 and at(2.1, .42) == 3
    assert at(5, 1.0) is None                                   # LOCK
    assert at(6, 1.0, "TRAVELING") is None
    assert at(7, .02) is None


# ---- JUMP IN: the spool, the lock and the cooldown run together, the longest one decides

def jump(readings):
    """[(time, spool, calibration, cooling, target)] -> the seconds shown at each."""
    count = JumpCountdown()
    return [count.seconds(spool, ratio, cooling, target, now) for now, spool, ratio, cooling, target in readings]


def test_the_spool_decides_when_it_ends_last():
    got = jump((t / 10, min(1, t / 10 * SPOOL_PACE), min(1, t / 50), False, True) for t in range(72))
    assert [got[t] for t in (1, 12, 30, 52, 71)] == [8, 6, 5, 2, 1]      # 7.2 s in all, locked after 5
    assert got[1:] == sorted(got[1:], reverse=True)


def test_the_lock_decides_with_the_drive_spooled():
    got = jump((t / 10, 1.0, t / 50, False, True) for t in range(50))
    assert [got[t] for t in (1, 11, 41)] == [5, 4, 1]


def test_a_target_not_locked_yet_counts_for_a_whole_lock():
    got = jump((t / 10, t / 10 * SPOOL_PACE, 0.0, False, True) for t in range(60))
    assert got[10] == 7 and got[59] == 5


def test_the_cooldown_decides_after_a_jump():
    got = jump((t / 10, min(1, t / 10 * SPOOL_PACE), min(1, t / 50), t < 95, True) for t in range(96))
    assert got[20] == 8 and got[60] == 4 and got[94] == 1 and got[95] is None


def test_a_longer_cooldown_stays_at_one():
    assert jump((t / 10, 1.0, 1.0, True, True) for t in range(119))[-1] == 1


def test_the_flicker_of_a_cooldown_is_not_counted():
    got = jump((t / 10, 1.0, t / 50, 5 <= t < 13, True) for t in range(20))
    assert max(x for x in got if x) == 5


def test_nothing_without_a_target_or_a_start():
    assert jump((t / 10, t / 10 * SPOOL_PACE, 0.0, False, False) for t in range(30))[-1] is None
    assert jump((t / 10, 0.0, 0.0, False, True) for t in range(30))[-1] is None      # not in NAV: nothing spools
    assert jump((t / 10, 1.0, 0.0, False, True) for t in range(30))[-1] is None      # the nose is elsewhere
    assert jump((t / 10, None, None, False, True) for t in range(5))[-1] is None


def test_the_core_counts_through_the_cooldown_but_not_on_what_the_jump_left():
    core, now = Core(StatusHub()), [0.0]
    core._clock = lambda: now[0]

    def at(t, spool, ratio, state):
        now[0] = t
        quantum = {"state": state, "calibration_ratio": ratio, "spool_ratio": spool, "destination": None, "fuel_per_gm": None}
        core._predict_jump(quantum, SimpleNamespace(vehicle_class_name=Known("X")))
        return quantum["jump_in"]

    assert at(0, 1.0, 1.0, "TRAVELING") is None and at(.1, 0, 1.0, "IDLE") is None
    assert at(.2, .01, 1.0, "COOLDOWN") is None                  # still the last jump's calibration
    assert at(.3, .02, 0, "COOLDOWN") is None                    # no target yet
    for i in range(1, 31):
        got = at(.3 + i / 10, .02 + i / 72, max(0, i - 20) / 50, "COOLDOWN")
    assert got == 7                                             # 3.1 s into it


def test_the_screen_says_jump_in():
    page = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")
    assert '"JUMP IN"' in page and '"LOCK IN"' not in page and "lock_seconds" not in page
