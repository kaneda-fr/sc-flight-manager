"""Windows: make the cockpit window cover its whole screen.

pywebview sizes a window with its border, then takes the border off, and Windows keeps the inside
size: the window ends up about 16 x 39 pixels too small. It also multiplies the position and size by
the scale of the screen it was created on, which need not be the Xeneon's. So once the window is
there, it is put exactly over the screen."""
from __future__ import annotations

import logging
import sys
import time

log = logging.getLogger(__name__)

Bounds = tuple[int, int, int, int]      # x, y, width, height
_TRIES = 5


def cover(desktop, pause: float = 0.2) -> tuple[Bounds, Bounds]:
    """Place the window until it fits. Moved to a screen of another scale, it is resized by
    Windows on the way: hence more than once. Returns its bounds before and after."""
    before = now = desktop.rect()
    for _ in range(_TRIES):
        target = desktop.screen()
        if now == target:
            break
        desktop.place(target)
        time.sleep(pause)
        now = desktop.rect()
    return before, now


class _Desktop:
    """One window and the screen it belongs on, in the pixels of the calling thread."""

    def __init__(self, handle: int) -> None:
        import ctypes
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        user32 = ctypes.WinDLL("user32", use_last_error=True)      # its own copy: argtypes are ours alone
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, wintypes.UINT]
        self._ctypes, self._rect, self._info = ctypes, wintypes.RECT, MONITORINFO
        self._user32, self._handle = user32, handle

    def _check(self, ok) -> None:
        if not ok:
            raise self._ctypes.WinError(self._ctypes.get_last_error())

    @staticmethod
    def _bounds(r) -> Bounds:
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def rect(self) -> Bounds:
        r = self._rect()
        self._check(self._user32.GetWindowRect(self._handle, self._ctypes.byref(r)))
        return self._bounds(r)

    def screen(self) -> Bounds:
        """The Xeneon, looked for again: this thread may count pixels differently than at startup."""
        from scfm.display.xeneon import find_xeneon, list_displays
        found = find_xeneon(list_displays())
        if found is not None:
            return found.x, found.y, found.width, found.height
        info = self._info(cbSize=self._ctypes.sizeof(self._info))
        nearest = self._user32.MonitorFromWindow(self._handle, 2)       # MONITOR_DEFAULTTONEAREST
        self._check(self._user32.GetMonitorInfoW(nearest, self._ctypes.byref(info)))
        return self._bounds(info.rcMonitor)

    def place(self, bounds: Bounds) -> None:
        # SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED: never takes the focus from the game
        self._check(self._user32.SetWindowPos(self._handle, None, *bounds, 0x0004 | 0x0010 | 0x0020))


def fill_screen(window) -> None:
    """`window`: a pywebview window of this app. Blocks until it is shown; call off the main thread."""
    if sys.platform != "win32":
        return
    try:
        if not window.events.shown.wait(60):
            return
        desktop = _Desktop(window.native.Handle.ToInt64())
        before, after = cover(desktop)
        level = logging.INFO if after == desktop.screen() else logging.WARNING
        log.log(level, "cockpit window: %s at first, now %s", before, after)
    except Exception:  # noqa: BLE001 - a cockpit a little too small is better than none
        log.exception("fitting the cockpit window to its screen failed")
