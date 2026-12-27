"""Corsair Xeneon Edge detection: the display (Windows monitor enumeration) and the
USB HID touch device.

On macOS (development only) monitors come from CoreGraphics, which is thread-safe and
gives no monitor name, so only the geometry match applies there.

NOTE: the ctypes calls in `_enum_windows` and `_windows_names` are tested on the Windows build
machine, which has no Xeneon; the ones in `_enum_macos` have no automated test; everything else
is tested with injected fakes.
"""
from __future__ import annotations

import sys
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, replace

import hid        # at the top on purpose, see scfm/vkb/device.py

CORSAIR_VID = 0x1B1C
NAME = "XENEON EDGE"
SIZE = (2560, 720)


@dataclass(frozen=True)
class Display:
    name: str
    x: int
    y: int
    width: int
    height: int
    primary: bool
    match: str  # "name" | "geometry" | ""


def _windows_names() -> dict[str, str]:
    """GDI device name (\\\\.\\DISPLAY1) -> the name the monitor gives itself, as in Windows' display settings.
    EnumDisplayDevicesW gives the driver's name instead: "Generic PnP Monitor" for the Xeneon Edge."""
    import ctypes
    from ctypes import wintypes

    uint32, uint16, wchar = ctypes.c_uint32, ctypes.c_uint16, wintypes.WCHAR

    class LUID(ctypes.Structure):
        _fields_ = [("low", uint32), ("high", ctypes.c_int32)]

    class PATH(ctypes.Structure):           # DISPLAYCONFIG_PATH_INFO, 72 bytes
        _fields_ = [("source_adapter", LUID), ("source_id", uint32), ("source_rest", uint32 * 2),
                    ("target_adapter", LUID), ("target_id", uint32), ("target_rest", uint32 * 9),
                    ("flags", uint32)]

    class MODE(ctypes.Structure):           # DISPLAYCONFIG_MODE_INFO, 64 bytes, not read
        _fields_ = [("bytes", ctypes.c_uint64 * 8)]

    header = [("type", uint32), ("size", uint32), ("adapter", LUID), ("id", uint32)]

    class SOURCE_NAME(ctypes.Structure):    # DISPLAYCONFIG_SOURCE_DEVICE_NAME, 84 bytes
        _fields_ = [*header, ("name", wchar * 32)]

    class TARGET_NAME(ctypes.Structure):    # DISPLAYCONFIG_TARGET_DEVICE_NAME, 420 bytes
        _fields_ = [*header, ("flags", uint32), ("technology", uint32), ("edid", uint16 * 2),
                    ("connector", uint32), ("name", wchar * 64), ("path", wchar * 128)]

    active_paths, source_name, target_name = 2, 1, 2
    user32 = ctypes.WinDLL("user32")        # its own copy: argtypes are per copy

    def ask(kind, what: int, adapter: LUID, number: int) -> str:
        box = kind(type=what, size=ctypes.sizeof(kind), adapter=adapter, id=number)
        return "" if user32.DisplayConfigGetDeviceInfo(ctypes.byref(box)) else box.name

    for _ in range(3):                      # a screen can be plugged in between the two calls
        paths, modes = uint32(), uint32()
        if user32.GetDisplayConfigBufferSizes(active_paths, ctypes.byref(paths), ctypes.byref(modes)):
            return {}
        path, mode = (PATH * paths.value)(), (MODE * modes.value)()
        if user32.QueryDisplayConfig(active_paths, ctypes.byref(paths), path, ctypes.byref(modes), mode, None) == 0:
            break
    else:
        return {}
    names: dict[str, list[str]] = {}
    for p in path[:paths.value]:
        name = ask(TARGET_NAME, target_name, p.target_adapter, p.target_id)
        if name:                            # two for one device: the same picture on two screens
            names.setdefault(ask(SOURCE_NAME, source_name, p.source_adapter, p.source_id), []).append(name)
    return {device: " + ".join(n) for device, n in names.items()}


def _enum_windows() -> list[Display]:
    """EnumDisplayMonitors + GetMonitorInfoW, with the names from `_windows_names`, else EnumDisplayDevicesW."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                    ("szDevice", wintypes.WCHAR * 32)]

    class DISPLAY_DEVICEW(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                    ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                    ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]

    found: list[Display] = []
    try:
        names = _windows_names()
    except Exception:  # noqa: BLE001 - the size still tells the Xeneon
        names = {}

    def friendly(adapter: str) -> str:
        if adapter in names:
            return names[adapter]
        dev = DISPLAY_DEVICEW()
        dev.cb = ctypes.sizeof(dev)
        if user32.EnumDisplayDevicesW(adapter, 0, ctypes.byref(dev), 0):
            return dev.DeviceString
        return ""

    MonitorEnumProc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                                         ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hmon, _hdc, _rect, _lp):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            found.append(Display(friendly(info.szDevice) or info.szDevice, r.left, r.top,
                                 r.right - r.left, r.bottom - r.top,
                                 bool(info.dwFlags & 1), ""))  # MONITORINFOF_PRIMARY
        return 1

    user32.EnumDisplayMonitors(None, None, MonitorEnumProc(cb), 0)
    return found


def _enum_macos() -> list[Display]:
    """CGGetActiveDisplayList + CGDisplayBounds: global top-left coordinates in points."""
    import ctypes
    import ctypes.util

    cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics"))

    class CGPoint(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

    class CGSize(ctypes.Structure):
        _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]

    class CGRect(ctypes.Structure):
        _fields_ = [("origin", CGPoint), ("size", CGSize)]

    cg.CGGetActiveDisplayList.restype = ctypes.c_int32
    cg.CGGetActiveDisplayList.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                          ctypes.POINTER(ctypes.c_uint32)]
    cg.CGDisplayBounds.restype = CGRect
    cg.CGDisplayBounds.argtypes = [ctypes.c_uint32]
    cg.CGDisplayIsMain.restype = ctypes.c_uint32
    cg.CGDisplayIsMain.argtypes = [ctypes.c_uint32]

    ids = (ctypes.c_uint32 * 16)()
    count = ctypes.c_uint32()
    error = cg.CGGetActiveDisplayList(len(ids), ids, ctypes.byref(count))
    if error:
        raise OSError(f"CGGetActiveDisplayList failed: {error}")
    found = []
    for display_id in ids[:count.value]:
        r = cg.CGDisplayBounds(display_id)
        found.append(Display("", int(r.origin.x), int(r.origin.y), int(r.size.width),
                             int(r.size.height), bool(cg.CGDisplayIsMain(display_id)), ""))
    return found


def list_displays(enum: Callable[[], list[Display]] | None = None) -> list[Display]:
    """Every monitor; [] on platforms other than Windows and macOS, or on any error."""
    try:
        if enum is not None:
            return list(enum())
        if sys.platform == "win32":
            return _enum_windows()
        if sys.platform == "darwin":
            return _enum_macos()
        return []
    except Exception:  # noqa: BLE001 - detection is best effort
        return []


def find_xeneon(displays: list[Display]) -> Display | None:
    for disp in displays:
        if NAME in disp.name.upper():
            return replace(disp, match="name")
    for disp in displays:
        if (disp.width, disp.height) in (SIZE, SIZE[::-1]):
            return replace(disp, match="geometry")
    return None


def xeneon_touch(hid_entries: Iterable[dict]) -> bool:
    return any(e.get("vendor_id") == CORSAIR_VID
               and NAME in (e.get("product_string") or "").upper() for e in hid_entries)


def _hid_enum() -> list[dict]:
    return list(hid.enumerate(CORSAIR_VID))


def scan_xeneon(enum: Callable[[], list[Display]] | None = None,
                hid_enum: Callable[[], list[dict]] = _hid_enum) -> dict:
    """Blocking; call through asyncio.to_thread. Hub shape: {"display": {...}|None, "touch": bool}."""
    found = find_xeneon(list_displays(enum))
    try:
        touch = xeneon_touch(hid_enum())
    except Exception:  # noqa: BLE001
        touch = False
    display = None
    if found:
        display = asdict(found)
    return {"display": display, "touch": touch}
