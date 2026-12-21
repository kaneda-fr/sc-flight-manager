from types import SimpleNamespace as NS

from scfm.ui.placement import WindowSpec, plan_cockpit_window


def test_xeneon_found_gives_its_geometry():
    d = NS(name="XENEON EDGE", x=2560, y=-120, width=2560, height=720, primary=False, match="name")
    assert plan_cockpit_window(d) == WindowSpec(2560, -120, 2560, 720)


def test_no_xeneon_no_window():
    assert plan_cockpit_window(None) is None


# ---- a Xeneon that shows up after startup ----

from scfm.ui.placement import cockpit_to_open

DISPLAY = {"name": "XENEON EDGE", "x": 2560, "y": -120, "width": 2560, "height": 720,
           "primary": False, "match": "name"}


def test_late_xeneon_opens_the_cockpit_once():
    status = {"display": DISPLAY, "touch": True}
    assert cockpit_to_open(status, already_offered=False) == WindowSpec(2560, -120, 2560, 720)
    assert cockpit_to_open(status, already_offered=True) is None      # user closed it: stay closed


def test_no_display_or_odd_status_opens_nothing():
    for status in (None, {}, {"display": None, "touch": True}, {"display": "junk"},
                   {"display": {"x": 1}}):
        assert cockpit_to_open(status, already_offered=False) is None
