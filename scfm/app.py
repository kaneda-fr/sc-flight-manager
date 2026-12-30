"""Entry point: `scfm` (or `uv run scfm`).

  scfm                   tray + window
  (on macOS, development only: windows without a tray icon, cockpit on the Xeneon;
   closing the main window quits and --minimized is ignored)
  (a plugged-in Xeneon Edge is detected automatically and the cockpit opens on it)
  scfm --minimized       tray only until you open the window
  scfm --headless        status page only, no GUI (development, any OS)
  scfm --exe <path>      use this StarCitizen.exe instead of the running one
  every live session is recorded to <cache>/recordings/ (every frame and Game.log line,
                         redacted, in 100 MB segments)
  scfm --record-limit-gb N  all recordings together stay under N GB (default 5), oldest
                         deleted first
  scfm --no-record       do not record
  scfm --record PATH     record to PATH instead (plain JSONL unless it ends in .gz): one
                         file, limited to the same total, nothing pruned
  scfm --mock            synthetic telemetry, no game: a looping hauling run generated into
                         <cache>/mock/ (MOCK on the status page). The default on macOS
                         unless --replay or --exe is given
  scfm --mock trade      the trading mock instead: a round trip between two stations at today's
                         UEX prices (needs the internet), state in <cache>/mock-trade/
  scfm --no-mock         macOS: look for the game instead of mocking
  scfm --replay PATH     replay a recording (.jsonl / .jsonl.gz) instead of gRPC; version 2
                         recordings carry their schema, so no game and no --exe are needed
  scfm --replay-speed X  replay X times faster than real time (default 1)
  scfm --sem-pid 0x2204  drive the LEDs of this PID instead of guessing the SEM
  scfm --dev             start with dev mode on (also a switch in the window): a read-only
                         debug port on the home network (token printed here; `python -m scfm.dev` is the client). --dev-port, default 9242
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import os
import sys
import threading
import time
from pathlib import Path

from scfm.core import Core, ReplayClient
from scfm.dev.mode import DevMode, DevUnavailable
from scfm.dev.server import PORT as DEV_PORT
from scfm.dev.server import app_version
from scfm.gamedata.files import GameFiles
from scfm.display.control import XeneonControl
from scfm.haul_route import UEX_OFF, RouteUnavailable, UexDistances
from scfm.mock import scenario, trading
from scfm.mock.actions import MockActions
from scfm.price_reader import PriceReader
from scfm.schema.locate import running_exe
from scfm.schema.requirements import ACTIONS, ACTOR, COCKPIT, EVENTS, PERF, PHASE_A
from scfm.supervisor import Supervisor
from scfm.telemetry.client import TelemetryClient
from scfm.telemetry.redact import Redactor
from scfm.preflight import report_from_pool
from scfm.telemetry.session import RecordingError, RecordingManager, decode_schema, read_header
from scfm.trade.log_watch import TradeLog
from scfm.trade.read_prices import PriceBook
from scfm.ui import console
from scfm.ui.server import StatusHub, serve
from scfm.uex_setting import read_choice
from scfm.update_check import UpdateCheck
from scfm.update_install import is_installed, start_installer
from scfm.vkb.ledmap import LedMap


def default_cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".cache") / "scfm"


def use_mock(platform: str, *, mock: bool, no_mock: bool, replay, exe) -> bool:
    """Mock telemetry: forced by --mock, else the default on macOS (the game never runs
    there) when neither a recording nor an exe was asked for."""
    if mock:
        return True
    return platform == "darwin" and not (no_mock or replay or exe)


def mock_kind(argument: str | None) -> str:
    """Which mock to play: the hauling run unless --mock names another."""
    return argument or "haul"


async def _find_trade_run() -> trading.Run:
    async with UexDistances().session(timeout=25) as source:
        return await trading.find_run(source, now=time.time())


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="scfm", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--headless", action="store_true")
    p.add_argument("--minimized", action="store_true")
    p.add_argument("--exe", type=Path)
    p.add_argument("--record", type=Path, metavar="PATH")
    p.add_argument("--no-record", action="store_true")
    p.add_argument("--replay", type=Path, metavar="PATH")
    mock_flags = p.add_mutually_exclusive_group()
    mock_flags.add_argument("--mock", nargs="?", const="haul", choices=("haul", "trade"))
    mock_flags.add_argument("--no-mock", action="store_true")
    p.add_argument("--replay-speed", type=float, default=1.0, metavar="X")
    p.add_argument("--sem-pid", type=lambda v: int(v, 0), metavar="0xPID")
    p.add_argument("--port", type=int, default=0, help="0 = any free port")
    p.add_argument("--dev", action="store_true")
    p.add_argument("--dev-port", type=int, default=DEV_PORT)
    p.add_argument("--record-limit-gb", type=float, default=5.0, metavar="N")
    p.add_argument("--cache", type=Path, default=default_cache_dir())
    args = p.parse_args(argv)
    console.mark_running()
    if not args.replay_speed > 0:
        p.error("--replay-speed must be greater than 0")
    if not 0 < args.record_limit_gb < float("inf"):
        p.error("--record-limit-gb must be greater than 0")
    if args.record and args.no_record:
        p.error("--record and --no-record contradict each other")
    if args.mock and (args.replay or args.exe):
        p.error("--mock cannot be combined with --replay or --exe")
    mock = use_mock(sys.platform, mock=bool(args.mock), no_mock=args.no_mock,
                    replay=args.replay, exe=args.exe)
    state_dir = args.cache
    uex_path = args.cache / "uex.json"          # one choice about the internet, mock mode included
    if mock:
        kind = mock_kind(args.mock)          # nothing done in mock mode touches real state
        state_dir = args.cache / ("mock" if kind == "haul" else f"mock-{kind}")
        args.replay_speed = 1.0
        session, started_at = state_dir / "mock-session.jsonl", dt.datetime.now(dt.timezone.utc)
        if kind == "trade":
            if not read_choice(uex_path):
                p.exit(1, f"SC Flight Manager: no trading mock without UEX prices. {UEX_OFF}\n")
            try:
                run = asyncio.run(_find_trade_run())
            except (RouteUnavailable, TimeoutError) as e:
                p.exit(1, f"SC Flight Manager: no trading mock without UEX prices: {e or 'timed out'}\n")
            args.replay = trading.write(session, run, started_at=started_at)
            for leg, to in zip(run.legs, reversed(run.legs)):
                print(f"SC Flight Manager: {leg.scu:g} SCU of {leg.commodity}, {leg.place} -> {to.place}, "
                      f"{leg.cost:,} -> {leg.earned:,} aUEC", flush=True)
        else:
            args.replay = scenario.write(session, started_at=started_at)
        why = " (no game on macOS)" if sys.platform == "darwin" else ""
        print(f"SC Flight Manager: mock mode{why} — synthetic telemetry", flush=True)

    static_report = None            # replaying a v2 recording: its own schema, no exe
    if args.replay:
        try:
            header = read_header(args.replay)
        except (OSError, RecordingError) as e:
            p.error(f"cannot read recording {args.replay}: {e}")
        if header is not None:
            static_report = report_from_pool(
                decode_schema(header["schema"]), PHASE_A + COCKPIT + ACTOR + PERF + EVENTS + ACTIONS,
                hashlib.sha256(header["schema"].encode()).hexdigest(), args.replay.name)
        elif not args.exe:
            p.error(f"{args.replay} is a version 1 recording (no embedded schema): "
                    "pass --exe with the StarCitizen.exe it was recorded on")
        if args.record:
            print("SC Flight Manager: --record ignored while replaying", flush=True)

    shell = None   # built once the port is known; the closure below reads it at call time
    hub = StatusHub()
    redactor = Redactor()           # shared: what one learns, the other removes too
    recording = (None if args.replay or args.no_record
                 else RecordingManager(args.cache / "recordings", forced_path=args.record,
                                       total_limit=int(args.record_limit_gb * 1024 ** 3),
                                       redactor=redactor))
    factory = ((lambda pool, on_frame, on_link: ReplayClient(
                   args.replay, pool, on_frame, on_link, on_gamelog=core.replay_gamelog,
                   on_loop=core.replay_loop, speed=args.replay_speed))
               if args.replay else TelemetryClient)
    trade_log = TradeLog(state_dir / "trade_guids.json")
    core = Core(hub, client_factory=factory, sem_pid=args.sem_pid, recording=recording,
                replay_file=args.replay, mock=mock, log_listener=trade_log,
                **({"actions_factory": lambda _pool: MockActions()} if mock else {}),
                ledmap=LedMap(args.cache / "led_map.json"),
                passphrase=os.environ.get("SCFM_TELEMETRY_PASSPHRASE", ""),
                cargo_path=state_dir / "cargo.json", mission_path=state_dir / "missions.json",
                qt_fuel_path=state_dir / "qt_fuel.json", landing_path=state_dir / "landing.json",
                eta_path=state_dir / "mission_eta.json",
                jump_path=state_dir / "jumps.json", places_path=state_dir / "places",
                bases_path=state_dir / "game_bases.json", stops_path=state_dir / "game_stops.json",
                reputation_path=state_dir / "game_reputation.json",
                loads_path=state_dir / "loads.json",
                book_path=state_dir / "open_missions.json")
    game = GameFiles(lambda: args.exe or core.exe, state_dir / "game_bases.json")
    dev = DevMode(hub, redactor, args.cache / "dev-token", args.cache / "recordings",
                  mode="mock" if mock else "replay" if args.replay else "live",
                  port=args.dev_port, set_tap=core.set_dev,
                  recording_dropped=lambda: recording.dropped if recording else 0,
                  game=game)
    sup = Supervisor(hub, args.cache, PHASE_A + COCKPIT + ACTOR + PERF + EVENTS + ACTIONS,
                     find_exe=(lambda: args.exe) if args.exe else running_exe,
                     on_level=lambda level: shell.set_level(level) if shell else None,
                     on_report=core.on_report, on_devices=core.on_devices,
                     on_check=lambda _: core.check_now(),
                     on_xeneon=lambda x: shell.update_xeneon(x) if shell else None,
                     static_report=static_report)

    loop = asyncio.new_event_loop()
    xeneon = XeneonControl(hub, args.cache / "xeneon.json")
    stop, finished = threading.Event(), threading.Event()

    def request_quit() -> None:      # any thread: console handler, tray menu, an update
        stop.set()
        if shell is not None:
            shell.quit()

    update = UpdateCheck(hub, args.cache / "updates.json", app_version(), folder=args.cache / "update",
                         launch=start_installer if is_installed() else None, close=request_quit)
    # mock and replay watch no real folder: their place is not where a picture was taken
    price_reader = PriceReader(hub, args.cache / "price_reader.json", args.cache / "ocr",
                               PriceBook(state_dir / "prices_read.json"), None if mock or args.replay else game)
    threading.Thread(target=loop.run_forever, name="scfm-core", daemon=True).start()

    background: list[asyncio.Task] = []

    async def start() -> int:
        await xeneon.load()
        await update.load()
        _runner, port = await serve(hub, args.port, on_page=core.set_page,
                                  on_identify=core.identify, on_ledmap=core.set_led_id,
                                  on_passphrase=core.set_passphrase,
                                  on_action=core.trigger_action,
                                  on_check=sup.check_now, on_cargo=core.cargo_op,
                                  on_mission=core.set_mission_type,
                                  on_missions_reset=core.reset_missions, on_missions_clear=core.clear_missions,
                                  trade_path=state_dir / "trade.json",
                                  trade_log=trade_log,
                                  uex_path=uex_path, dev=dev, xeneon=xeneon, update=update,
                                  price_reader=price_reader, on_base=core.layout)
        if args.dev:                # before the first frame: its rings miss nothing
            await start_dev()
        loop.create_task(core.load_state())
        loop.create_task(core.run_tick())
        loop.create_task(core.run_missions())
        loop.create_task(trade_log.run(hub))
        loop.create_task(sup.run_forever())
        loop.create_task(xeneon.run())
        background.append(loop.create_task(update.run()))      # it sleeps between tries: keep a reference
        return port

    async def start_dev() -> None:
        try:
            await dev.set(True)
            connection = await dev.connection()
        except DevUnavailable as e:        # the app is useful without it
            print(f"SC Flight Manager: dev mode is not on: {e}", flush=True)
            return
        # the console only: the token is never written to the app log
        print(f"SC Flight Manager DEV port {connection["port"]} is open to the local network "
              f"(read only, plain HTTP).\nDev token: {connection["token"]}", flush=True)

    port = asyncio.run_coroutine_threadsafe(start(), loop).result(timeout=15)
    url = f"http://127.0.0.1:{port}/"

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
        from scfm.ui.shell import Shell, use_tray
        # Xeneon Edge is auto-detected only; this runs on the main thread, not the loop
        cockpit_spec = plan_cockpit_window(find_xeneon(list_displays()))
        shell = Shell(url, on_reprobe=lambda: loop.call_soon_threadsafe(sup.request_reprobe),
                      start_hidden=args.minimized, cockpit_url=url + "cockpit",
                      cockpit_spec=cockpit_spec, tray=use_tray(sys.platform),
                      on_cockpit=lambda is_open: asyncio.run_coroutine_threadsafe(xeneon.cockpit(is_open), loop))
        if stop.is_set():
            return
        shell.run()
    finally:
        print("SC Flight Manager: stopping, turning the LEDs off", flush=True)
        try:
            asyncio.run_coroutine_threadsafe(core.shutdown(), loop).result(timeout=4)
        except Exception as e:  # noqa: BLE001 - exiting anyway; say why the LEDs may stay lit
            print(f"SC Flight Manager: clean shutdown failed: {e!r}", flush=True)
        try:                        # iCUE's widgets back, if they were left for the cockpit
            asyncio.run_coroutine_threadsafe(xeneon.cockpit(False), loop).result(timeout=3)
        except Exception as e:  # noqa: BLE001 - exiting anyway
            print(f"SC Flight Manager: iCUE was not switched back: {e!r}", flush=True)
        try:                        # its process gone before an installer replaces the files
            asyncio.run_coroutine_threadsafe(price_reader.close(), loop).result(timeout=5)
        except Exception as e:  # noqa: BLE001 - exiting anyway
            print(f"SC Flight Manager: the price reader did not stop: {e!r}", flush=True)
        finished.set()

if __name__ == "__main__":
    main()
