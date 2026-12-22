"""Entry point: `scfm` (or `uv run scfm`).

  scfm                   tray + window
  (a plugged-in Xeneon Edge is detected automatically and the cockpit opens on it)
  scfm --minimized       tray only until you open the window
  scfm --headless        status page only, no GUI (development, any OS)
  scfm --exe <path>      use this StarCitizen.exe instead of the running one
  every live session is recorded to <cache>/recordings/ (last 10 kept, 200 MB each)
  scfm --no-record       do not record
  scfm --record PATH     record to PATH instead (plain JSONL unless it ends in .gz)
  scfm --replay PATH     replay a recording (.jsonl / .jsonl.gz) instead of gRPC; version 2
                         recordings carry their schema, so no game and no --exe are needed
  scfm --replay-speed X  replay X times faster than real time (default 1)
  scfm --sem-pid 0x2204  drive the LEDs of this PID instead of guessing the SEM
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import threading
from pathlib import Path

from scfm.core import Core, ReplayClient
from scfm.schema.locate import running_exe
from scfm.schema.requirements import ACTIONS, ACTOR, COCKPIT, PHASE_A
from scfm.supervisor import Supervisor
from scfm.telemetry.client import TelemetryClient
from scfm.preflight import report_from_pool
from scfm.telemetry.session import RecordingError, RecordingManager, decode_schema, read_header
from scfm.ui import console
from scfm.ui.server import StatusHub, serve
from scfm.vkb.ledmap import LedMap


def default_cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".cache") / "scfm"


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="scfm", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--headless", action="store_true")
    p.add_argument("--minimized", action="store_true")
    p.add_argument("--exe", type=Path)
    p.add_argument("--record", type=Path, metavar="PATH")
    p.add_argument("--no-record", action="store_true")
    p.add_argument("--replay", type=Path, metavar="PATH")
    p.add_argument("--replay-speed", type=float, default=1.0, metavar="X")
    p.add_argument("--sem-pid", type=lambda v: int(v, 0), metavar="0xPID")
    p.add_argument("--port", type=int, default=0, help="0 = any free port")
    p.add_argument("--cache", type=Path, default=default_cache_dir())
    args = p.parse_args(argv)
    if not args.replay_speed > 0:
        p.error("--replay-speed must be greater than 0")
    if args.record and args.no_record:
        p.error("--record and --no-record contradict each other")

    static_report = None            # replaying a v2 recording: its own schema, no exe
    if args.replay:
        try:
            header = read_header(args.replay)
        except (OSError, RecordingError) as e:
            p.error(f"cannot read recording {args.replay}: {e}")
        if header is not None:
            static_report = report_from_pool(
                decode_schema(header["schema"]), PHASE_A + COCKPIT + ACTOR + ACTIONS,
                hashlib.sha256(header["schema"].encode()).hexdigest(), args.replay.name)
        elif not args.exe:
            p.error(f"{args.replay} is a version 1 recording (no embedded schema): "
                    "pass --exe with the StarCitizen.exe it was recorded on")
        if args.record:
            print("SC Flight Manager: --record ignored while replaying", flush=True)

    shell = None   # built once the port is known; the closure below reads it at call time
    hub = StatusHub()
    recording = (None if args.replay or args.no_record
                 else RecordingManager(args.cache / "recordings", forced_path=args.record))
    factory = ((lambda pool, on_frame, on_link: ReplayClient(
                   args.replay, pool, on_frame, on_link, on_gamelog=core.replay_gamelog,
                   on_loop=core.replay_loop, speed=args.replay_speed))
               if args.replay else TelemetryClient)
    core = Core(hub, client_factory=factory, sem_pid=args.sem_pid, recording=recording,
                replay_file=args.replay,
                ledmap=LedMap(args.cache / "led_map.json"),
                passphrase=os.environ.get("SCFM_TELEMETRY_PASSPHRASE", ""),
                cargo_path=args.cache / "cargo.json", mission_path=args.cache / "missions.json",
                qt_fuel_path=args.cache / "qt_fuel.json")
    sup = Supervisor(hub, args.cache, PHASE_A + COCKPIT + ACTOR + ACTIONS,
                     find_exe=(lambda: args.exe) if args.exe else running_exe,
                     on_level=lambda level: shell.set_level(level) if shell else None,
                     on_report=core.on_report, on_devices=core.on_devices,
                     on_check=lambda _: core.check_now(),
                     on_xeneon=lambda x: shell.update_xeneon(x) if shell else None,
                     static_report=static_report)

    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, name="scfm-core", daemon=True).start()

    async def start() -> int:
        _runner, port = await serve(hub, args.port, on_page=core.set_page,
                                  on_identify=core.identify, on_ledmap=core.set_led_id,
                                  on_passphrase=core.set_passphrase,
                                  on_action=core.trigger_action,
                                  on_check=sup.check_now, on_cargo=core.cargo_op,
                                  on_mission=core.set_mission_type,
                                  on_missions_reset=core.reset_missions)
        loop.create_task(core.load_state())
        loop.create_task(core.run_tick())
        loop.create_task(core.run_missions())
        loop.create_task(sup.run_forever())
        return port

    port = asyncio.run_coroutine_threadsafe(start(), loop).result(timeout=15)
    url = f"http://127.0.0.1:{port}/"

    stop, finished = threading.Event(), threading.Event()

    def request_quit() -> None:      # any thread: console handler, tray menu
        stop.set()
        if shell is not None:
            shell.quit()

    console.install(request_quit, finished)
    try:
        if args.headless:
            print(f"SC Flight Manager status page: {url}  (Ctrl-C to stop)", flush=True)
            try:
                while not stop.wait(0.5):   # timed: an untimed wait ignores Ctrl-C on Windows
                    pass
            except KeyboardInterrupt:
                pass
            return

        from scfm.display.xeneon import find_xeneon, list_displays
        from scfm.ui.placement import plan_cockpit_window
        from scfm.ui.shell import Shell
        # Xeneon Edge is auto-detected only; this runs on the main thread, not the loop
        cockpit_spec = plan_cockpit_window(find_xeneon(list_displays()))
        shell = Shell(url, on_reprobe=lambda: loop.call_soon_threadsafe(sup.request_reprobe),
                      start_hidden=args.minimized, cockpit_url=url + "cockpit",
                      cockpit_spec=cockpit_spec)
        if stop.is_set():
            return
        shell.run()
    finally:
        print("SC Flight Manager: stopping, turning the LEDs off", flush=True)
        try:
            asyncio.run_coroutine_threadsafe(core.shutdown(), loop).result(timeout=4)
        except Exception as e:  # noqa: BLE001 - exiting anyway; say why the LEDs may stay lit
            print(f"SC Flight Manager: clean shutdown failed: {e!r}", flush=True)
        finished.set()

if __name__ == "__main__":
    main()
