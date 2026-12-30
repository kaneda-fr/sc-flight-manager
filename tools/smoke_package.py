"""Start the packaged app and check that it works, without the game.

  uv run python tools/smoke_package.py                         dist/scfm, as built
  uv run python tools/smoke_package.py --setup dist/SCFM-Setup.exe
                                                               Windows: install, update, uninstall

Mock telemetry goes through the bundled protobuf, server and pages. Not covered: Star Citizen,
VKB devices, the Xeneon Edge, and what SmartScreen or Smart App Control say of an unsigned program.
--setup installs into the account that runs it: meant for the build machine."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).parents[1]
WINDOWS = sys.platform == "win32"
EXE = ".exe" if WINDOWS else ""
PAGES = {"/": b"<html", "/cockpit": b"<html", "/static/quiet.js": b"swap",
         "/static/ships/crus-c2-hercules.svg": b"<svg",
         "/static/ships3d/crus-c2-hercules.glb": b"glTF"}
QUIET = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def wait_for(what: str, check, seconds: float = 60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            found = check()
        except OSError:
            found = None
        if found:
            print(f"ok: {what}", flush=True)
            return found
        time.sleep(0.5)
    raise SystemExit(f"FAILED: {what} (waited {seconds:g} s)")


def get(port: int, path: str) -> bytes:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as answer:
        return answer.read()


@contextmanager
def running(folder: Path, name: str, *options: str):
    """The program in mock mode with a throwaway cache; yields (process, port)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as cache:
        process = subprocess.Popen(
            [folder / (name + EXE), "--mock", "--port", str(port), "--cache", cache, *options],
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0)
        try:
            yield process, port
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(10)


def check_reader(folder: Path, name: str) -> None:
    """The price reader's child process (scfm/ocr/worker.py) answers over its pipes and its engine's code loads:
    numpy and onnxruntime are only imported there."""
    done = subprocess.run([folder / (name + EXE), "--read-pictures", folder], input=b'{"check": true}\n',
                          capture_output=True, timeout=60)
    if done.returncode != 0 or done.stdout.strip() != b'{"ok": true}':
        raise SystemExit(f"FAILED: {name}: the price reader's engine does not load")
    print(f"ok: {name}: the price reader's engine loads", flush=True)


def check_console(folder: Path) -> None:
    for name in ("scfm-console", "scfm"):     # the windowed one has no console of its own
        check_reader(folder, name)
    with running(folder, "scfm-console", "--headless") as (process, port):
        wait_for("scfm-console answers", lambda: get(port, "/api/status"))
        for path, start in PAGES.items():
            if start.lower() not in get(port, path)[:2000].lower():
                raise SystemExit(f"FAILED: {path} is not what it should be")
        print(f"ok: {len(PAGES)} pages and files", flush=True)
        wait_for("mock telemetry is live",
                 lambda: json.loads(get(port, "/api/status")).get("link") == "live")
        process.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)
        if process.wait(20) != 0:
            raise SystemExit(f"FAILED: scfm-console ended with {process.returncode}")
        print("ok: scfm-console stops cleanly", flush=True)


def window_title(pid: int) -> str:
    return subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).MainWindowTitle"],
                          capture_output=True, text=True, timeout=30).stdout.strip()


def check_window(folder: Path, setup: Path | None = None) -> None:
    """A start-up error shows a dialog with another title, so the title tells them apart."""
    with running(folder, "scfm") as (process, port):
        wait_for("scfm answers", lambda: get(port, "/cockpit"))
        wait_for("scfm shows its window", lambda: window_title(process.pid) == "SC Flight Manager")
        if setup is not None:
            if subprocess.run([setup, *QUIET], timeout=120).returncode == 0:
                raise SystemExit("FAILED: the installer ran over a running app")
            print("ok: the installer refuses while the app runs", flush=True)


def picture_of_setup(setup: Path) -> None:
    """The installer's first page as it looks on Windows, for a person to judge: dist/setup-page.png."""
    from PIL import ImageGrab
    find = "(Get-Process | Where-Object MainWindowTitle -like 'Setup - SC Flight Manager*').MainWindowTitle"
    process = subprocess.Popen([setup])
    try:
        wait_for("the installer shows its window", lambda: subprocess.run(
            ["powershell", "-NoProfile", "-Command", find], capture_output=True, text=True, timeout=30).stdout.strip())
        time.sleep(1)
        ImageGrab.grab().save(ROOT / "dist" / "setup-page.png")
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, timeout=30)
        process.wait(10)


def check_handover(setup: Path, app: Path) -> None:
    """What the Install button does once the file is there (scfm/update_install.py): the installer runs beside a
    closing app, waits for its end, updates, and starts the app again."""
    from scfm.ui import console
    from scfm.update_install import start_installer
    find = (f"(Get-Process scfm -ErrorAction SilentlyContinue | Where-Object Path -eq '{app / 'scfm.exe'}').Id")

    def pids() -> list[str]:
        return subprocess.run(["powershell", "-NoProfile", "-Command", find], capture_output=True, text=True,
                              timeout=30).stdout.split()
    stale = app / "_internal" / "stale.dll"
    stale.write_text("")
    console.mark_running()                      # this script stands for the app
    started = []
    start_installer(setup, popen=lambda *a, **k: started.append(subprocess.Popen(*a, **k)))
    time.sleep(8)
    if started[0].poll() is not None or not stale.exists():
        raise SystemExit("FAILED: the installer did not wait for the app to close")
    print("ok: the installer waits for the app to close", flush=True)
    console._kernel32().CloseHandle(console._held.pop(console.CLOSING))      # it has closed
    if started[0].wait(180) != 0 or stale.exists():
        raise SystemExit(f"FAILED: the update ended with {started[0].returncode}")
    pid = wait_for("the updated app starts by itself", pids)[0]
    wait_for("it shows its window", lambda: window_title(int(pid)) == "SC Flight Manager")
    subprocess.run(["taskkill", "/F", "/T", "/PID", pid], capture_output=True, timeout=30)
    wait_for("it is stopped", lambda: not pids())


def check_setup(setup: Path) -> None:
    local, roaming = Path(os.environ["LOCALAPPDATA"]), Path(os.environ["APPDATA"])
    app, data = local / "Programs" / "SC Flight Manager", local / "scfm"
    menu = roaming / "Microsoft/Windows/Start Menu/Programs"
    shortcut, autostart = menu / "SC Flight Manager.lnk", menu / "Startup" / "SC Flight Manager.lnk"
    if app.exists() or data.exists():
        raise SystemExit(f"{app} or {data} exists: run this on a machine without SCFM")

    def install(*options: str) -> None:
        subprocess.run([setup, *QUIET, f"/LOG={ROOT / 'dist' / 'setup.log'}", *options], check=True, timeout=300)

    picture_of_setup(setup)
    install()
    if not shortcut.exists() or autostart.exists():
        raise SystemExit("FAILED: the Start menu needs its shortcut, Windows start-up must have none")
    print("ok: installed", flush=True)
    check_console(app)
    check_window(app, setup)
    data.mkdir()
    (data / "kept.json").write_text("{}")
    stale = app / "_internal" / "stale.dll"
    stale.write_text("")
    install("/TASKS=autostart")
    if stale.exists() or not autostart.exists() or not (data / "kept.json").exists():
        raise SystemExit("FAILED: an update must drop old libraries, honour the task and keep user data")
    install("/TASKS=")
    if autostart.exists():
        raise SystemExit("FAILED: start with Windows stayed on")
    print("ok: updated", flush=True)
    check_handover(setup, app)
    subprocess.run([app / "unins000.exe", *QUIET], check=True, timeout=120)
    wait_for("uninstalled", lambda: not app.exists() and not shortcut.exists())
    if not (data / "kept.json").exists():
        raise SystemExit("FAILED: uninstalling deleted the user data")
    shutil.rmtree(data)                         # absent when this script began: see above
    print("ok: user data kept", flush=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--setup", type=Path)
    args = p.parse_args()
    if args.setup:
        check_setup(args.setup.resolve())
        return
    folder = ROOT / "dist" / "scfm"
    check_console(folder)
    if WINDOWS:
        check_window(folder)


if __name__ == "__main__":
    main()
