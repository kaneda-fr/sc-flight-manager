"""Two things Windows does with a folder's files: say that a name was added, and put a file in the Recycle Bin.

Elsewhere neither exists: `watch` gives None and `recycle` leaves the file alone.
"""
from __future__ import annotations

import sys
from pathlib import Path

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.FindFirstChangeNotificationW.argtypes = wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD
    _kernel32.FindFirstChangeNotificationW.restype = wintypes.HANDLE
    _kernel32.FindNextChangeNotification.argtypes = _kernel32.FindCloseChangeNotification.argtypes = (wintypes.HANDLE,)
    _kernel32.WaitForSingleObject.argtypes = wintypes.HANDLE, wintypes.DWORD
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _FILE_NAME, _INVALID, _SIGNALLED, _TIMEOUT = 0x1, wintypes.HANDLE(-1).value, 0, 0x102

    class _Operation(ctypes.Structure):         # SHFILEOPSTRUCTW
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", wintypes.LPVOID), ("lpszProgressTitle", wintypes.LPCWSTR)]

    _shell32 = ctypes.WinDLL("shell32")
    _shell32.SHFileOperationW.argtypes = (ctypes.POINTER(_Operation),)
    _DELETE = 3
    _QUIET = 0x40 | 0x10 | 0x4 | 0x400          # to the Recycle Bin; no question, no progress window, no error window


class Watch:
    """A folder Windows watches for us: `changed` reads a flag in memory, not the disk."""

    def __init__(self, handle) -> None:
        self._handle = handle

    def changed(self) -> bool:
        """A name was added, removed or changed since the last True. OSError when the watch is lost."""
        got = _kernel32.WaitForSingleObject(self._handle, 0)
        if got == _TIMEOUT:
            return False
        if got != _SIGNALLED or not _kernel32.FindNextChangeNotification(self._handle):
            raise OSError("the folder watch is lost")
        return True

    def close(self) -> None:
        _kernel32.FindCloseChangeNotification(self._handle)


def watch(folder: Path) -> Watch | None:
    """None when Windows cannot: ask the disk instead."""
    if sys.platform != "win32":
        return None
    handle = _kernel32.FindFirstChangeNotificationW(str(folder), False, _FILE_NAME)
    return None if handle in (None, _INVALID) else Watch(handle)


def recycle(path: Path) -> bool:
    """To the Recycle Bin. False when it stays. Blocking."""
    if sys.platform != "win32":
        return False
    names = ctypes.create_unicode_buffer(str(path) + "\0")       # a list: it ends with two zeros
    asked = _Operation(None, _DELETE, ctypes.cast(names, wintypes.LPCWSTR), None, _QUIET, False, None, None)
    return _shell32.SHFileOperationW(ctypes.byref(asked)) == 0 and not asked.fAnyOperationsAborted
