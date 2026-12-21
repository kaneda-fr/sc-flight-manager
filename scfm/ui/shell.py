"""Native Windows shell: tray icon + WebView2 window. Design doc §11.2.

Threads: pywebview owns the main thread (webview.start blocks). pystray runs
detached, which on Windows means its own thread. The core asyncio loop runs on
a third thread.

Rule: nothing here ever raises or focuses the window except a direct user
action (launch, tray click). Closing the window hides it; only Quit exits.

The cockpit window (second pywebview window, frameless, on the auto-detected Xeneon Edge)
is untested here: no pywebview, no second display. Placement is decided by the pure,
tested `scfm.ui.placement.plan_cockpit_window`.

Not exercised on Windows yet: written against pywebview's and pystray's docs.
Run `scfm` on the Windows box to verify the threading and the tray colours.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

_COLOURS = {"ok": (62, 207, 110), "degraded": (255, 179, 64), "down": (255, 92, 92),
            "starting": (108, 122, 136)}
_TITLES = {"ok": "running", "degraded": "degraded — open for details",
           "down": "no game link — open for details", "starting": "starting"}


def _dot(level: str):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((6, 6, 58, 58), fill=_COLOURS.get(level, _COLOURS["starting"]))
    return img


class Shell:
    def __init__(self, url: str, on_reprobe: Callable[[], None], start_hidden: bool = False,
                 cockpit_url: str | None = None, cockpit_spec=None) -> None:
        self.url, self._on_reprobe, self._start_hidden = url, on_reprobe, start_hidden
        self._cockpit_url, self._cockpit_spec = cockpit_url, cockpit_spec   # spec None: no Xeneon
        self._cockpit_window = None
        self._cockpit_offered = cockpit_spec is not None   # opened (or opening) once per run
        self._lock = threading.Lock()
        self._level = "starting"
        self._icon = None
        self._window = None
        self._quitting = False

    def set_level(self, level: str) -> None:
        """Called from the core thread on every tick."""
        if level == self._level:
            return
        self._level = level
        if self._icon is not None:
            self._icon.icon = _dot(level)
            self._icon.title = f"SC Flight Manager — {_TITLES.get(level, level)}"

    def quit(self) -> None:
        """Close the tray and the window; `run()` then returns. Any thread
        (tray menu, console Ctrl-C handler). Harmless before `run()`."""
        self._quitting = True
        if self._icon is not None:
            self._icon.stop()
        if self._window is not None:
            self._window.destroy()

    def update_xeneon(self, xeneon_status) -> None:
        """A Xeneon scan result, from the core thread (supervisor tick or Check now). The
        first time a display shows up after startup, open the cockpit on it; never again
        on its own, so a window the user closed stays closed. UNTESTED (needs pywebview);
        the decision is the tested `scfm.ui.placement.cockpit_to_open`."""
        from scfm.ui.placement import cockpit_to_open
        with self._lock:
            spec = cockpit_to_open(xeneon_status, self._cockpit_offered)
            if spec is None or self._quitting:
                return
            self._cockpit_spec, self._cockpit_offered = spec, True
        if self._icon is not None:
            self._icon.update_menu()    # shows the "Open cockpit" item
            # pywebview is up (run() started the icon first); create_window may be called
            # from a non-main thread once webview.start() runs. Off the core loop: it can block.
            threading.Thread(target=self.open_cockpit, name="scfm-cockpit", daemon=True).start()
        # else: run() has not started yet and opens the cockpit itself from the stored spec

    def open_cockpit(self) -> None:
        """Open (or reopen) the cockpit on the detected Xeneon. No-op when none was found."""
        import webview
        spec = self._cockpit_spec
        if spec is None or self._cockpit_url is None or self._quitting:
            return
        with self._lock:
            if self._cockpit_window is not None:
                return                  # already open
            self._cockpit_window = True  # reserve: two callers must not both create it
        try:
            win = webview.create_window("SC Flight Manager · Cockpit", self._cockpit_url,
                                        x=spec.x, y=spec.y, width=spec.width, height=spec.height,
                                        frameless=True, easy_drag=False)
        except Exception:  # noqa: BLE001 - the tray item can try again
            self._cockpit_window = None
            log.exception("opening the cockpit window failed")
            return
        self._cockpit_window = win

        def on_closed():
            self._cockpit_window = None   # the tray item can open it again

        win.events.closed += on_closed

    def run(self) -> None:
        import pystray
        import webview

        window = webview.create_window("SC Flight Manager", self.url, width=1040, height=740,
                                       hidden=self._start_hidden)
        self._window = window

        def on_closing():
            if self._quitting:
                return True
            window.hide()               # close = hide; the app stays in the tray
            return False

        window.events.closing += on_closing

        menu = pystray.Menu(
            pystray.MenuItem("Open", lambda *_: window.show(), default=True),
            pystray.MenuItem("Open cockpit", lambda *_: self.open_cockpit(),
                             visible=lambda _item: self._cockpit_spec is not None),
            pystray.MenuItem("Reprobe game", lambda *_: self._on_reprobe()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda *_: self.quit()),
        )
        self._icon = pystray.Icon("scfm", _dot(self._level),
                                  f"SC Flight Manager — {_TITLES[self._level]}", menu)
        self._icon.run_detached()
        if self._quitting:              # Ctrl-C arrived while we were starting up
            self.quit()
            return
        if self._cockpit_spec is None:
            log.info("no Xeneon Edge detected: cockpit window not opened (/cockpit still works in a browser)")
        else:
            self.open_cockpit()         # before start(): both windows exist when the loop begins
        webview.start()                 # main thread; returns after window.destroy()
