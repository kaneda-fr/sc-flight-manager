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
MUTEX = "SCFlightManager"   # also AppMutex in packaging/scfm.iss
CLOSING = "SCFlightManagerClosing"      # SCFM started the installer, which waits until it has closed
_held: dict[str, int] = {}              # mutex name -> handle; Windows drops them when the process ends


def mark_running(platform: str = sys.platform, kernel32=None) -> None:
    """Hold a named mutex until the process ends: the installer then asks the user to quit the
    app before it replaces or removes files, so the LEDs are turned off properly."""
    if platform == "win32":
        _hold(MUTEX, kernel32 or _kernel32())


def hand_over(platform: str = sys.platform, kernel32=None) -> None:
    """Before SCFM starts an installer itself: let it run, and make it wait for the end of this process."""
    _swap(MUTEX, CLOSING, None, platform, kernel32)


def take_back(platform: str = sys.platform, kernel32=None) -> None:
    """The installer did not start: SCFM goes on as before."""
    _swap(CLOSING, MUTEX, getattr(sys, "_MEIPASS", None), platform, kernel32)


def _swap(old: str, new: str, libraries: str | None, platform: str, kernel32) -> None:
    if platform != "win32":
        return
    kernel32 = kernel32 or _kernel32()
    _hold(new, kernel32)
    if (handle := _held.pop(old, None)) is not None:
        kernel32.CloseHandle(handle)
    # a program started from the packaged app inherits this folder, whose files the installer replaces
    kernel32.SetDllDirectoryW(libraries)


def _hold(name: str, kernel32) -> None:
    if name not in _held and (handle := kernel32.CreateMutexW(None, False, name)):
        _held[name] = handle


def _kernel32():
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.SetDllDirectoryW.argtypes = (wintypes.LPCWSTR,)
    return kernel32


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
