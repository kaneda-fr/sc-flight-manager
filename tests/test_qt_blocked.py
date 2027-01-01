"""WP48: the game refusing the jump."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_quantum_target import select

from scfm.core import Core
from scfm.qt_blocked import ClimbOut, QtBlocked, in_atmosphere
from scfm.state.tri import Known
from scfm.ui.server import StatusHub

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


# ---- in the atmosphere: the game says so in its HUD only

NYX = ["Nyx System", "Nyx", "Nyx I"]


@pytest.mark.parametrize("places, altitude, low", [
    (NYX, 8999, True), (NYX, 3440.6, True), (NYX, 9006, False), (NYX, 50_000, False),
    (NYX, None, False), (None, 3000, False), ([], 3000, False),
    (["Nyx System", "Nyx", "Levski"], 3000, False),          # a place whose limit is not known: nothing said
])
def test_the_drive_does_not_calibrate_low_over_a_planet(places, altitude, low):
    assert in_atmosphere(places, altitude) is low


def predicted(altitude=3440.0, calibration=0.0, state="IDLE", chosen=True, line=None):
    c = Core(StatusHub(), client_factory=None)
    if chosen:
        select(c.jump_eta, 22, surface=True)
    if line:
        c.qt_blocked.line(line, c._clock())
    q = {"state": state, "calibration_ratio": calibration, "destination": None, "fuel_per_gm": None, "eta_seconds": None,
         "remaining_distance_m": None, "spool_ratio": 1.0, "fuel": .9, "status": "live"}
    c._predict_jump(q, SimpleNamespace(vehicle_class_name=None, altitude=Known(altitude), location_hierarchy=Known(NYX)))
    return q["blocked"]


def test_a_target_picked_too_low_says_to_climb():
    assert predicted() == "atmosphere"
    assert predicted(altitude=9300) is None
    assert predicted(chosen=False) is None                   # no target: nothing to refuse, as on every landing
    assert predicted(calibration=.4) is None                 # it calibrates after all
    assert predicted(state="TRAVELING") is None


def test_the_logs_reason_goes_with_it():
    assert predicted(line=OBSTRUCTED) == "obstructed"
    assert predicted(line=FAILED) == "atmosphere"            # says more than "failed"


def test_the_screen_names_it():
    page = (Path(__file__).parent.parent / "scfm/ui/static/cockpit.html").read_text(encoding="utf-8")
    assert 'atmosphere: "EXIT ATMOSPHERE"' in page


# ---- the time left to climb out

def climbing(rate, start=3000.0, seconds=6.1, target=False, places=NYX, step=.2):
    way, now, got = ClimbOut(), 0.0, None
    while now <= seconds:
        got = way.status(places, start + rate * now, rate, target, now)
        now += step
    return got


def test_the_time_left_is_the_height_left_over_the_climb():
    got = climbing(200)                                      # 6 s later: 4,200 m, 4,800 m left
    assert got["seconds"] == 24 and got["time"] == "00:24" and got["left_m"] == 4800
    assert got["progress"] == pytest.approx(4200 / 9000, abs=.01)


def test_a_jerk_of_the_climb_moves_it_little():
    way = ClimbOut()
    for i in range(50):
        way.status(NYX, 3000, 200, False, i * .2)
    assert way.status(NYX, 3000, 0, False, 10.0)["seconds"] < 45


@pytest.mark.parametrize("rate", [0, 4, -50])
def test_level_or_down_there_is_no_time_and_without_a_target_nothing(rate):
    assert climbing(rate) is None
    got = climbing(rate, target=True)
    assert got["time"] is None and got["seconds"] is None and got["left_m"] > 5000


def test_nothing_above_the_limit_or_where_it_is_not_known():
    assert climbing(200, start=9100, target=True) is None
    assert climbing(200, places=["Nyx System", "Nyx", "Levski"], target=True) is None
    way = ClimbOut()
    assert way.status(NYX, None, 200, True, 0) is None and way.status(NYX, 3000, None, True, 1)["time"] is None


def test_an_old_climb_is_forgotten():
    way = ClimbOut()
    for i in range(20):
        way.status(NYX, 3000, 300, False, i * .2)
    assert way.status(NYX, 3000, 0, False, 60) is None


def test_the_app_gives_it_only_while_the_drive_waits():
    def out(state, calibration=0.0):
        c = Core(StatusHub(), client_factory=None)
        q = {"state": state, "calibration_ratio": calibration, "destination": None, "fuel_per_gm": None, "eta_seconds": None,
             "remaining_distance_m": None, "spool_ratio": 1.0, "fuel": .9, "status": "live"}
        c._predict_jump(q, SimpleNamespace(vehicle_class_name=None, altitude=Known(3000.0), location_hierarchy=Known(NYX), vertical_speed=Known(200.0)))
        return q["exit"]
    assert out("IDLE")["time"] == "00:30" and out("OFF")["time"] == "00:30"
    assert out("TRAVELING") is None and out("IDLE", .5) is None


def test_a_ship_still_gaining_speed_is_given_less_time():
    def left(gain):
        way, got, height, rate = ClimbOut(), None, 3000.0, 100.0
        for i in range(20):
            got = way.status(NYX, height, rate, False, i * .1)
            height, rate = height + rate * .1, rate + gain * .1
        return got["seconds"], (9000 - height) / rate
    steady, plain = left(0)
    assert steady == pytest.approx(plain, abs=2)
    gaining, plain = left(20)
    assert plain * .6 < gaining < plain - 5
    braking, plain = left(-4)
    assert braking > plain + 3


def test_a_hard_brake_gives_no_endless_time():
    way = ClimbOut()
    for i in range(10):
        got = way.status(NYX, 5000, 300 - 25 * i, False, i * .2)
    assert got["seconds"] == pytest.approx(4000 / 140, abs=20)


# ---- Hurston: the game gives no altitude there, only the density of the air

HURSTON = ["Stanton System", "Stanton", "Hurston"]
LORVILLE = [*HURSTON, "Lorville"]


def air(height):
    """At a height over Lorville, as measured in one climb."""
    return 1 / (1 / 2.02 + 3.4e-5 * height)


@pytest.mark.parametrize("places, density, low", [
    (HURSTON, 1.19, True), (LORVILLE, 1.96, True), (HURSTON, 1.17, False), (HURSTON, .387, False),
    (LORVILLE, 1.199991, False),                                     # the air of the hangar, not of the planet
    ([*HURSTON, "Everus Harbor"], 1.9, False), (["Stanton System", "Stanton", "ArcCorp"], 1.9, False),
    (HURSTON, None, False), (HURSTON, 0.0, False),
])
def test_the_density_tells_where_there_is_no_altitude(places, density, low):
    assert in_atmosphere(places, None, density) is low


def test_the_time_out_of_hurston_from_the_density():
    way, now, got = ClimbOut(), 0.0, None
    while now <= 6.1:
        got = way.status(HURSTON, None, 80.0, False, now, air(4000 + 80 * now))
        now += .2
    left = (1 / 1.18 - 1 / 2.02) / 3.4e-5 - 4000 - 480
    assert got["seconds"] == pytest.approx(left / 80, abs=1.5) and got["left_m"] == pytest.approx(left, abs=100)
    assert got["progress"] == pytest.approx(4480 / (4480 + left), abs=.01)
    assert way.status(HURSTON, None, 80.0, True, now, 1.17) is None


def test_the_app_reads_the_density():
    c = Core(StatusHub(), client_factory=None)
    select(c.jump_eta, 22, surface=True)
    q = {"state": "IDLE", "calibration_ratio": 0.0, "destination": None, "fuel_per_gm": None, "eta_seconds": None,
         "remaining_distance_m": None, "spool_ratio": 1.0, "fuel": .9, "status": "live"}
    c._predict_jump(q, SimpleNamespace(vehicle_class_name=None, location_hierarchy=Known(HURSTON), vertical_speed=Known(80.0),
                                       atmospheric_density=Known(air(4000))))
    assert q["exit"]["seconds"] and q["blocked"] == "atmosphere"
