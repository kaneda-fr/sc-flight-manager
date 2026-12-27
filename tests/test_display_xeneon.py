import asyncio
import sys
import threading

import pytest

from scfm.display import xeneon
from scfm.display.xeneon import Display, find_xeneon, list_displays, xeneon_touch
from scfm.supervisor import Supervisor
from scfm.ui.server import StatusHub


def d(name="DELL", x=0, y=0, w=1920, h=1080, primary=False):
    return Display(name=name, x=x, y=y, width=w, height=h, primary=primary, match="")


def test_match_by_name_case_insensitive():
    got = find_xeneon([d(primary=True), d("Corsair Xeneon Edge", 1920, 0, 2560, 720)])
    assert got is not None and got.match == "name" and got.x == 1920


def test_match_by_geometry():
    got = find_xeneon([d(primary=True), d("Generic PnP Monitor", 0, 1080, 2560, 720)])
    assert got is not None and got.match == "geometry"


def test_match_by_geometry_rotated():
    got = find_xeneon([d("Generic PnP Monitor", 0, 0, 720, 2560)])
    assert got is not None and got.match == "geometry"


def test_no_match():
    assert find_xeneon([d(), d("LG", 1920, 0, 2560, 1440)]) is None
    assert find_xeneon([]) is None


def test_name_beats_geometry():
    geo = d("Generic", 0, 0, 2560, 720)
    named = d("XENEON EDGE", 5000, 0, 2560, 720)
    assert find_xeneon([geo, named]) == named.__class__(**{**named.__dict__, "match": "name"})
    assert find_xeneon([named, geo]).x == 5000


def test_touch_detection():
    corsair = {"vendor_id": 0x1B1C, "product_string": "XENEON EDGE Touch"}
    assert xeneon_touch([corsair])
    assert not xeneon_touch([{"vendor_id": 0x1B1C, "product_string": "K70 Keyboard"}])
    assert not xeneon_touch([{"vendor_id": 0x231D, "product_string": "XENEON EDGE"}])
    assert not xeneon_touch([{"vendor_id": 0x1B1C}])
    assert not xeneon_touch([])


def test_list_displays_uses_injected_enum():
    shown = [d("A")]
    assert list_displays(enum=lambda: shown) == shown


def test_list_displays_error_gives_empty():
    def boom():
        raise OSError("no")
    assert list_displays(enum=boom) == []


def test_list_displays_other_platforms_is_empty(monkeypatch):
    monkeypatch.setattr(xeneon.sys, "platform", "linux")
    assert list_displays() == []


def test_list_displays_darwin_uses_the_macos_enumerator(monkeypatch):
    monkeypatch.setattr(xeneon.sys, "platform", "darwin")
    shown = [d("", primary=True, w=1728, h=1117), d("", 1728, 0, 2560, 720)]
    monkeypatch.setattr(xeneon, "_enum_macos", lambda: shown)
    assert list_displays() == shown
    got = find_xeneon(list_displays())
    assert got is not None and (got.match, got.x, got.y) == ("geometry", 1728, 0)


def test_list_displays_darwin_error_gives_empty(monkeypatch):
    def boom():
        raise OSError("no CoreGraphics")
    monkeypatch.setattr(xeneon.sys, "platform", "darwin")
    monkeypatch.setattr(xeneon, "_enum_macos", boom)
    assert list_displays() == []


def test_scan_shape():
    out = xeneon.scan_xeneon(enum=lambda: [d("Xeneon Edge", 0, 0, 2560, 720)],
                             hid_enum=lambda: [{"vendor_id": 0x1B1C, "product_string": "XENEON EDGE"}])
    assert out["touch"] is True
    assert out["display"] == {"name": "Xeneon Edge", "x": 0, "y": 0, "width": 2560,
                              "height": 720, "primary": False, "match": "name"}
    none = xeneon.scan_xeneon(enum=lambda: [], hid_enum=lambda: [])
    assert none == {"display": None, "touch": False}


def test_scan_survives_hid_error():
    def boom():
        raise RuntimeError("hid")
    assert xeneon.scan_xeneon(enum=lambda: [], hid_enum=boom) == {"display": None, "touch": False}


def test_supervisor_publishes_xeneon_off_loop(tmp_path):
    main = threading.get_ident()
    seen = []
    payload = {"display": None, "touch": True}

    def scan_x():
        seen.append(threading.get_ident())
        return payload

    s = Supervisor(StatusHub(), tmp_path, reqs=[], find_exe=lambda: None, scan=lambda: [],
                   scan_xeneon=scan_x)
    asyncio.run(s.tick())
    assert s.hub.snapshot()["xeneon"] == payload
    assert seen and seen[0] != main


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
def test_windows_gives_each_screen_the_monitors_own_name(capsys):
    names, displays = xeneon._windows_names(), xeneon._enum_windows()
    with capsys.disabled():
        print(f"\nscreen names: {names}, {displays}")
    assert displays and all(d.name for d in displays)
    assert all(device.startswith("\\\\.\\DISPLAY") for device in names)
    assert not names or {d.name for d in displays} & set(names.values())
