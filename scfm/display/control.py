"""The Xeneon Edge's backlight, and the switch between iCUE's widgets and the cockpit.

Backlight: the monitor's standard brightness command (DDC/CI, VCP 0x10) through Windows' own API.
It is what iCUE calls "Backlight"; iCUE's "Brightness" is another setting, on an undocumented USB
channel, and is left alone.

Switch: iCUE has no command for it, only its "Switch Display Mode" key, which toggles. So SCFM looks
at which program's window covers the screen first, and presses the key only when that is the wrong one,
once, and only if the player turned this on. The key is Ctrl+Shift+D, typed into iCUE by the player:
iCUE takes it from SCFM, but not F13 or F14 (user's PC, 2026-12-27).

Taskbar: Windows can only remove it from every other screen at once. While the cockpit is open, SCFM
hides the one on this screen, and shows it again afterwards.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

ICUE_KEY = (0x11, 0x10, 0x44)               # Ctrl+Shift+D: virtual-key codes, in the order they go down
LOOK_S = 5.0                                # between two looks at what the screen shows
NO_SWITCH = "iCUE did not switch the screen: check that its Switch Display Mode key is Ctrl+Shift+D."


class ControlUnavailable(Exception):
    """Cannot be done now; the text is for the player."""


class NoPanel:
    """Not Windows: nothing to control."""

    def backlight(self) -> int:
        raise OSError("Windows only")

    def set_backlight(self, percent: int) -> None:
        raise OSError("Windows only")

    def front(self) -> tuple[str | None, str | None]:
        return None, None

    def game_in_front(self) -> bool:
        return False

    def show_taskbar(self, shown: bool) -> None:
        pass

    def press(self) -> None:
        raise OSError("Windows only")


class WindowsPanel:
    """The real screen. Every call blocks; DDC/CI takes tens of milliseconds."""

    def __init__(self, find: Callable[[], object] | None = None) -> None:
        import ctypes
        from ctypes import wintypes
        self._find = find or self._xeneon
        self._c, self._w = ctypes, wintypes
        self._taskbars: set[int] = set()            # hidden by us
        dword, handle = wintypes.DWORD, wintypes.HANDLE

        class PHYSICAL_MONITOR(ctypes.Structure):
            _pack_ = 1
            _fields_ = [("handle", handle), ("name", wintypes.WCHAR * 128)]

        class MOUSEINPUT(ctypes.Structure):         # not used: it gives the union its size
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", dword), ("flags", dword),
                        ("time", dword), ("extra", ctypes.c_size_t)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", dword), ("time", dword),
                        ("extra", ctypes.c_size_t)]

        class EITHER(ctypes.Union):
            _fields_ = [("mouse", MOUSEINPUT), ("key", KEYBDINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", dword), ("u", EITHER)]

        self._monitor_type, self._input, self._either, self._key = PHYSICAL_MONITOR, INPUT, EITHER, KEYBDINPUT
        user32 = self._user32 = ctypes.WinDLL("user32", use_last_error=True)     # own copies: argtypes are ours alone
        dxva2 = self._dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)
        kernel32 = self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, dword]
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, dword]
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowExW.restype = wintypes.HWND
        user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(dword)]
        user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, ctypes.POINTER(dword)]
        dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, dword, ctypes.POINTER(PHYSICAL_MONITOR)]
        dxva2.DestroyPhysicalMonitors.argtypes = [dword, ctypes.POINTER(PHYSICAL_MONITOR)]
        dxva2.GetMonitorBrightness.argtypes = [handle, *[ctypes.POINTER(dword)] * 3]
        dxva2.SetMonitorBrightness.argtypes = [handle, dword]
        kernel32.OpenProcess.argtypes, kernel32.OpenProcess.restype = [dword, wintypes.BOOL, dword], handle
        kernel32.QueryFullProcessImageNameW.argtypes = [handle, dword, wintypes.LPWSTR, ctypes.POINTER(dword)]
        kernel32.CloseHandle.argtypes = [handle]

    @staticmethod
    def _xeneon():
        from scfm.display.xeneon import find_xeneon, list_displays
        return find_xeneon(list_displays())

    def _check(self, ok) -> None:
        if not ok:
            raise self._c.WinError(self._c.get_last_error())

    def _centre(self):
        d = self._find()
        return None if d is None else self._w.POINT(d.x + d.width // 2, d.y + d.height // 2)

    def _on_monitor(self, work):
        """`work(handle)` on the screen's DDC/CI handle. The bus drops a command now and then."""
        c, dword = self._c, self._w.DWORD
        centre, count = self._centre(), dword()
        if centre is None:
            raise OSError("no Xeneon Edge")
        monitor = self._user32.MonitorFromPoint(centre, 2)
        self._check(self._dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(monitor, c.byref(count)))
        if count.value != 1:                        # none, or a picture shown on two screens
            raise OSError(f"{count.value} monitors behind this screen")
        found = (self._monitor_type * 1)()
        self._check(self._dxva2.GetPhysicalMonitorsFromHMONITOR(monitor, 1, found))
        try:
            for left in (2, 1, 0):
                try:
                    return work(found[0].handle)
                except OSError:
                    if not left:
                        raise
                    time.sleep(0.1)
        finally:
            self._dxva2.DestroyPhysicalMonitors(1, found)

    def _range(self, handle) -> tuple[int, int, int]:
        low, now, high = self._w.DWORD(), self._w.DWORD(), self._w.DWORD()
        self._check(self._dxva2.GetMonitorBrightness(handle, *map(self._c.byref, (low, now, high))))
        if high.value <= low.value:
            raise OSError("the screen gives no brightness range")
        return low.value, now.value, high.value

    def backlight(self) -> int:
        low, now, high = self._on_monitor(self._range)
        return round(100 * (now - low) / (high - low))

    def set_backlight(self, percent: int) -> None:
        def work(handle):
            low, _now, high = self._range(handle)
            self._check(self._dxva2.SetMonitorBrightness(handle, round(low + (high - low) * percent / 100)))
        self._on_monitor(work)

    def _program(self, window) -> tuple[int, str]:
        pid = self._w.DWORD()
        self._user32.GetWindowThreadProcessId(window, self._c.byref(pid))
        process = self._kernel32.OpenProcess(0x1000, False, pid.value)      # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:
            return pid.value, ""
        try:
            path, size = self._c.create_unicode_buffer(1024), self._w.DWORD(1024)
            done = self._kernel32.QueryFullProcessImageNameW(process, 0, path, self._c.byref(size))
            return pid.value, path.value if done else ""
        finally:
            self._kernel32.CloseHandle(process)

    def front(self) -> tuple[str | None, str | None]:
        """Whose window covers the middle of the screen: "icue", "scfm" or "other", and its program's name.
        None, None without the screen."""
        centre = self._centre()
        if centre is None:
            return None, None
        window = self._user32.GetAncestor(self._user32.WindowFromPoint(centre), 2)      # GA_ROOT
        pid, path = self._program(window)
        name = path.rsplit("\\", 1)[-1]
        if pid == os.getpid():
            return "scfm", name
        return "icue" if name.lower().startswith("icue") else "other", name

    def game_in_front(self) -> bool:
        path = self._program(self._user32.GetForegroundWindow())[1]
        return path.lower().endswith("\\starcitizen.exe")

    def show_taskbar(self, shown: bool) -> None:
        """This screen's own taskbar; the main one (another window class) is never touched."""
        if shown:
            for bar in self._taskbars:
                self._user32.ShowWindowAsync(bar, 8)        # SW_SHOWNA: without taking the focus
            self._taskbars.clear()
            return
        centre = self._centre()
        if centre is None:
            return
        monitor, bar = self._user32.MonitorFromPoint(centre, 2), None
        while bar := self._user32.FindWindowExW(None, bar, "Shell_SecondaryTrayWnd", None):
            if self._user32.MonitorFromWindow(bar, 2) == monitor:
                self._taskbars.add(bar)     # even if hidden already: a run that crashed left it so
                self._user32.ShowWindowAsync(bar, 0)        # SW_HIDE

    def press(self) -> None:
        def send(code: int, up: bool) -> None:
            scan = self._user32.MapVirtualKeyW(code, 0)
            one = self._input(type=1, u=self._either(key=self._key(vk=code, scan=scan, flags=2 if up else 0)))
            self._check(self._user32.SendInput(1, self._c.byref(one), self._c.sizeof(one)) == 1)

        down = []
        try:
            for code in ICUE_KEY:
                send(code, up=False)
                down.append(code)
            time.sleep(0.05)
        finally:                                    # never leave a key held
            for code in reversed(down):
                send(code, up=True)


def _read(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as error:
        log.warning("%s cannot be read (%s): iCUE is left alone", path.name, error)
        return False
    if not isinstance(data, dict):
        return False
    return data.get("icue") is True or data.get("key") == "Ctrl+Shift+D"     # "key": version 0.1.5


def _write(path: Path, icue: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".tmp")
    part.write_text(json.dumps({"icue": icue}), encoding="utf-8")
    part.replace(path)


class XeneonControl:
    """Publishes `xeneon_control`. Use from the loop thread."""

    def __init__(self, hub, path: Path | None, panel=None, pause: float = 1.0) -> None:
        self._hub, self._path, self._pause = hub, path, pause
        self._panel = panel or (WindowsPanel() if sys.platform == "win32" else NoPanel())
        self._lock = asyncio.Lock()                 # one at a time: a key press between two looks would mislead
        self._switched = False                      # the widgets were left by us: bring them back
        self._open = False                          # the cockpit covers the screen
        self._asked = False                         # the backlight was read since the screen came
        self._state = {"present": False, "backlight": None, "icue": False,
                       "front": None, "program": None, "message": ""}

    def _publish(self, **parts) -> None:
        new = {**self._state, **parts}
        if new != self._state or "xeneon_control" not in self._hub.snapshot():
            self._state = new
            self._hub.publish(xeneon_control=new)

    async def load(self) -> None:
        self._publish(icue=await asyncio.to_thread(_read, self._path))

    async def run(self) -> None:
        while True:
            try:
                await self.look()
            except Exception:  # noqa: BLE001 - the cockpit works without it
                log.exception("looking at the Xeneon failed")
            await asyncio.sleep(LOOK_S)

    async def look(self) -> None:
        async with self._lock:
            await self._look()
            if self._open:
                await self._show_taskbar(False)     # Windows brings it back, after an Explorer restart say

    async def _show_taskbar(self, shown: bool) -> None:
        try:
            await asyncio.to_thread(self._panel.show_taskbar, shown)
        except OSError as error:
            log.warning("the Xeneon's taskbar was not %s: %s", "shown" if shown else "hidden", error)

    async def _look(self) -> str | None:
        front, program = await asyncio.to_thread(self._panel.front)
        present = front is not None
        self._publish(present=present, front=front, program=program,
                      **({} if present else {"backlight": None}))
        if not present:
            self._asked = False
        elif not self._asked:
            self._asked = True
            try:
                self._publish(backlight=await asyncio.to_thread(self._panel.backlight))
            except OSError as error:
                log.info("the Xeneon's backlight cannot be read: %s", error)
        return front

    async def set_backlight(self, percent) -> dict:
        if type(percent) is not int or not 0 <= percent <= 100:
            raise ValueError("the backlight goes from 0 to 100")
        async with self._lock:
            try:
                await asyncio.to_thread(self._panel.set_backlight, percent)
            except OSError as error:
                raise ControlUnavailable(f"The screen did not take the backlight: {error}") from None
            self._publish(backlight=percent)
        return {"backlight": percent}

    async def set_icue(self, on) -> dict:
        if type(on) is not bool:
            raise ValueError("the iCUE switch is true or false")
        async with self._lock:
            self._publish(icue=on, message="")
            saved = True
            if self._path is not None:
                try:
                    await asyncio.to_thread(_write, self._path, on)
                except OSError as error:
                    log.warning("the iCUE choice is not saved: %s", error)
                    saved = False
        return {"icue": on, "saved": saved}

    async def _press(self) -> None:
        if not self._state["icue"]:
            raise ControlUnavailable("Turn the iCUE switch on first.")
        if await asyncio.to_thread(self._panel.game_in_front):
            raise ControlUnavailable("The game is in front and would get Ctrl+Shift+D too.")
        try:
            await asyncio.to_thread(self._panel.press)
        except OSError as error:
            raise ControlUnavailable(f"The key was not sent: {error}") from None

    async def _leave(self, wrong: str) -> bool:
        """Press the key when `wrong` covers the screen. True: it then no longer does."""
        if await self._look() != wrong:
            return False
        await self._press()
        await asyncio.sleep(self._pause)
        left = await self._look() != wrong
        self._publish(message="" if left else NO_SWITCH)
        return left

    async def switch(self) -> dict:
        """The player's button: whatever the screen shows, the other one."""
        async with self._lock:
            before = await self._look()
            if before is None:
                raise ControlUnavailable("No Xeneon Edge.")
            await self._press()
            await asyncio.sleep(self._pause)
            self._switched = False                  # their choice: closing the cockpit does not undo it
            self._publish(message="" if await self._look() != before else NO_SWITCH)
        return {"front": self._state["front"]}

    async def cockpit(self, is_open: bool) -> None:
        """The cockpit window came or went. Never raises."""
        async with self._lock:
            self._open = is_open
            await self._show_taskbar(not is_open)
            if not self._state["icue"]:
                return
            try:
                if is_open:
                    self._switched = await self._leave("icue") or self._switched
                elif self._switched:
                    self._switched = False
                    if await self._look() not in (None, "icue"):
                        await self._press()
            except ControlUnavailable as error:
                self._publish(message=str(error))
            except Exception:  # noqa: BLE001 - a key press must not cost the cockpit
                log.exception("switching iCUE failed")

    async def op(self, name, value) -> dict:
        if name == "backlight":
            return await self.set_backlight(value)
        if name == "icue":
            return await self.set_icue(value)
        if name == "switch":
            return await self.switch()
        raise ValueError("expected op: backlight, icue or switch")
