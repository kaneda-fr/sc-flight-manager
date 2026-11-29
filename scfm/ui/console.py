"""Ctrl-C (and closing the console) must quit the app, on Windows too.

Python's own Ctrl-C handling cannot reach us there: in window mode the main
thread sits inside pywebview's native message loop, and in headless mode an
untimed `Event.wait()` is not interruptible on Windows. So on Windows we
register a console control handler, which the system calls on a thread of its
own whatever the main thread is doing. Elsewhere a SIGINT handler is enough.

`request_quit` must be thread-safe and return quickly. When the console window
itself is closed, Windows kills the process as soon as the handler returns, so
the handler waits (bounded) for `finished`, giving shutdown time to turn the
LEDs dark.
"""
from __future__ import annotations

import signal
import sys
import threading
from collections.abc import Callable

_CTRL_C, _CTRL_BREAK, _CTRL_CLOSE = 0, 1, 2
_CLOSE_GRACE = 4.5          # s; Windows allows about 5 before it kills us
_keep = []                  # the ctypes callback must outlive this module's caller


def install(request_quit: Callable[[], None], finished: threading.Event) -> None:
    if sys.platform == "win32":
        _install_windows(request_quit, finished)
    else:
        signal.signal(signal.SIGINT, lambda *_: request_quit())


def _install_windows(request_quit, finished) -> None:
    import ctypes
    from ctypes import wintypes

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
    def handler(ctrl_type):
        if ctrl_type not in (_CTRL_C, _CTRL_BREAK, _CTRL_CLOSE):
            return False            # logoff/shutdown: let the default handler run
        request_quit()
        if ctrl_type == _CTRL_CLOSE:
            finished.wait(_CLOSE_GRACE)
        return True

    _keep.append(handler)
    if not ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True):
        raise ctypes.WinError()
