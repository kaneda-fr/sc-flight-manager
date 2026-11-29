"""Native Windows shell: tray icon + WebView2 window. Design doc §11.2.

Threads: pywebview owns the main thread (webview.start blocks). pystray runs
detached, which on Windows means its own thread. The core asyncio loop runs on
a third thread.

Rule: nothing here ever raises or focuses the window except a direct user
action (launch, tray click). Closing the window hides it; only Quit exits.

Not exercised on Windows yet: written against pywebview's and pystray's docs.
Run `scfm` on the Windows box to verify the threading and the tray colours.
"""
from __future__ import annotations

from collections.abc import Callable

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
    def __init__(self, url: str, on_reprobe: Callable[[], None], start_hidden: bool = False) -> None:
        self.url, self._on_reprobe, self._start_hidden = url, on_reprobe, start_hidden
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
        webview.start()                 # main thread; returns after window.destroy()
