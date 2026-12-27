"""Shell logic with a fake `webview` module; the real GUI is not exercised."""
import sys
import threading
from types import SimpleNamespace as NS

import pytest

from scfm.ui.placement import WindowSpec
from scfm.ui.shell import Shell, use_tray

SPEC = WindowSpec(1728, 0, 2560, 720)
STATUS = {"display": {"x": 1728, "y": 0, "width": 2560, "height": 720}, "touch": True}


class FakeEvent:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, fn):
        self.handlers.append(fn)
        return self

    def wait(self, timeout=None):
        return True


class FakeWindow:
    def __init__(self, title, url, **kwargs):
        self.title, self.kwargs = title, kwargs
        self.destroyed = self.hidden = False
        self.events = NS(closing=FakeEvent(), closed=FakeEvent(), shown=FakeEvent())

    def destroy(self):
        self.destroyed = True

    def hide(self):
        self.hidden = True


@pytest.fixture
def webview(monkeypatch):
    windows = []

    def create_window(title, url, **kwargs):
        windows.append(FakeWindow(title, url, **kwargs))
        return windows[-1]

    fake = NS(windows=windows, create_window=create_window, screens=[NS(x=0, y=0, width=1728, height=1117)],
              during_start=lambda: None)

    def start(func=None):
        if func:
            func()
        fake.during_start()

    fake.start = start
    monkeypatch.setitem(sys.modules, "webview", fake)
    return fake


def shell(tray=False, **kwargs):
    return Shell("http://x/", on_reprobe=lambda: None, cockpit_url="http://x/cockpit",
                 tray=tray, **kwargs)


def test_tray_on_windows_only():
    assert use_tray("win32")
    assert not use_tray("darwin")
    assert not use_tray("linux")


def test_tray_default_follows_the_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert Shell("http://x/", on_reprobe=lambda: None)._tray is False


def test_set_level_without_icon():
    shell().set_level("ok")


def test_no_tray_closing_the_main_window_quits_and_closes_the_cockpit(webview):
    s = shell(cockpit_spec=SPEC)
    seen = []

    def close_main():
        main, cockpit = webview.windows
        # vetoed: quit() destroys both windows itself, so app-quit (Cmd-Q, Ctrl-C) ends
        # in the same clean way instead of the process exiting under us
        seen.append(main.events.closing.handlers[0]())
        seen.append((main.destroyed, cockpit.destroyed, main.hidden))
        seen.append(main.events.closing.handlers[0]())

    webview.during_start = close_main
    s.run()
    assert seen == [False, (True, True, False), True]


def test_tray_closing_the_main_window_hides_it(webview):
    s = shell(tray=True)
    s._window = main = webview.create_window("m", "u")
    assert s._on_main_closing() is False
    assert main.hidden and not main.destroyed


def test_no_tray_ignores_minimized(webview, caplog):
    s = shell(start_hidden=True)
    s.run()
    assert webview.windows[0].kwargs["hidden"] is False
    assert "--minimized" in caplog.text


def test_no_tray_late_xeneon_opens_the_cockpit_once_started(webview, monkeypatch):
    s = shell()
    monkeypatch.setattr("scfm.ui.shell.threading.Thread",
                        lambda target, args=(), **_: NS(start=lambda: target(*args)))
    monkeypatch.setattr("scfm.ui.fill_screen.fill_screen", lambda window: None)     # started on Windows
    webview.during_start = lambda: s.update_xeneon(STATUS)
    s.run()
    assert len(webview.windows) == 2 and webview.windows[1].kwargs["x"] == 1728


def test_xeneon_seen_before_start_is_opened_by_run(webview):
    s = shell()
    s.update_xeneon(STATUS)
    assert webview.windows == []
    s.run()
    assert len(webview.windows) == 2


PRIMARY, XENEON = NS(x=0, y=0, width=1728, height=1117), NS(x=1728, y=397, width=2560, height=720)


def test_macos_cockpit_is_fullscreen_on_the_xeneon_screen(webview, monkeypatch):
    # cocoa keeps a normal window under the menu bar (it landed at y=30, 690 tall);
    # native fullscreen on the Xeneon's own screen hides it
    monkeypatch.setattr(sys, "platform", "darwin")
    webview.screens = [PRIMARY, XENEON]
    shell(cockpit_spec=SPEC).open_cockpit()
    kw = webview.windows[0].kwargs
    assert kw["screen"] is XENEON and kw["fullscreen"] is True
    assert (kw["x"], kw["y"], kw["width"], kw["height"]) == (0, 0, 2560, 720)


def test_macos_cockpit_without_a_matching_screen_uses_global_coordinates(webview, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    webview.screens = [PRIMARY]
    shell(cockpit_spec=SPEC).open_cockpit()
    kw = webview.windows[0].kwargs
    assert kw["screen"] is PRIMARY and not kw.get("fullscreen")
    assert (kw["x"], kw["y"]) == (1728, 0)


def test_windows_cockpit_has_no_screen_or_fullscreen(webview, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    shell(cockpit_spec=SPEC).open_cockpit()
    kw = webview.windows[0].kwargs
    assert "screen" not in kw and "fullscreen" not in kw
    assert (kw["x"], kw["y"]) == (1728, 0)


@pytest.mark.parametrize("platform, times", [("win32", 1), ("darwin", 0)])
def test_the_cockpit_is_fitted_to_its_screen_on_windows(webview, monkeypatch, platform, times):
    fitted = []
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr("scfm.ui.fill_screen.fill_screen", fitted.append)
    shell(cockpit_spec=SPEC).open_cockpit()
    cockpit = webview.windows[0]
    for thread in threading.enumerate():
        if thread.name == "scfm-fit":
            thread.join(5)
    assert fitted == [cockpit] * times
