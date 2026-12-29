"""WP48: the game refusing the jump."""
from scfm.qt_blocked import QtBlocked

OBSTRUCTED = ('<2026-12-27T14:00:00Z> [Notice] <SHUDEvent_OnNotification> Added notification "Quantum Travel: Your '
              'destination is obstructed and Quantum Travel cannot be initiated." [74] to queue.')
FAILED = "<2026-12-27T14:00:00Z> [Notice] <QT Abort Reason Prep Failed> [QuantumDrive][AbortNotice] PrepForQT failed."


def test_it_ends_a_minute_after_the_last_line():
    b = QtBlocked()
    b.line(FAILED, 1)
    assert b.status(1) == "failed" and b.status(60) == "failed" and b.status(62) is None


def test_obstructed_stays_over_a_later_failure_which_renews_it():
    b = QtBlocked()
    b.line(OBSTRUCTED, 1)
    b.line(FAILED, 30)
    assert b.status(85) == "obstructed" and b.status(91) is None
    b.line(FAILED, 92)                      # nothing is showing any more
    assert b.status(92) == "failed"
    b.line(OBSTRUCTED, 93)
    assert b.status(93) == "obstructed"


def test_a_jump_a_new_target_or_a_reset_clears_it():
    for clear in (lambda b: b.observe("ALIGNING"), lambda b: b.observe("TRAVELING"), lambda b: b.reset(),
                  lambda b: b.line("<Player Selected Quantum Target - Local> Player has selected point 1", 2)):
        b = QtBlocked()
        b.line(OBSTRUCTED, 1)
        b.observe("IDLE")
        assert b.status(1) == "obstructed"
        clear(b)
        assert b.status(2) is None


def test_the_repeats_of_the_notification_do_not_count():
    b = QtBlocked()
    b.line('<2026-12-27T14:00:00Z> [Notice] <UpdateNotificationItem> Notification "Quantum Travel: Your destination is '
           'obstructed and Quantum Travel cannot be initiated." [74], Action: Next', 1)
    b.line('    "Quantum Travel: Your destination is obstructed" [74]', 1)
    assert b.status(1) is None
