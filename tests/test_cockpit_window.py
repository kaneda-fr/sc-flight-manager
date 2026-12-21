from types import SimpleNamespace as NS

from scfm.ui.placement import WindowSpec, plan_cockpit_window


def test_xeneon_found_gives_its_geometry():
    d = NS(name="XENEON EDGE", x=2560, y=-120, width=2560, height=720, primary=False, match="name")
    assert plan_cockpit_window(d) == WindowSpec(2560, -120, 2560, 720)


def test_no_xeneon_no_window():
    assert plan_cockpit_window(None) is None
