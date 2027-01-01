"""The app core: telemetry frames in, LEDs and status out. All on the asyncio loop.

    report ──► (re)start TelemetryClient ──frame──► translate ──► StateStore
                                                                     │ snapshot(now)
    status hub ◄── evaluate(state, page) ◄───────────────────────────┘
                          └── to_configs ──► one DeviceOut per LED-capable VKB device
                                                 (LedWriter, one thread write at a time each)

A 0.2 s tick re-evaluates so latches expire and the no-link signature shows
when no game is running. Nothing here blocks the loop: HID goes through
`asyncio.to_thread`, and writes are coalesced so a slow device only ever sees
the latest desired state.
"""
from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import logging
import math
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from scfm.base_place import BasePlace
from scfm.cargo import CargoBook, load_book, load_sizes, load_table, save_book
from scfm.dev.perf import read_game
from scfm.flight_log import FlightLog
from scfm.landing import LandingGuide, load_brakes, save_brakes
from scfm.gamelog import LogTail, Tracker, parse_line
from scfm.gamedata import reputation, stops
from scfm.gamedata.bases import load as load_bases
from scfm.gamelog.arms import Arms
from scfm.gamelog.cargo_lift import CargoLift, load_calls, save_calls
from scfm.gamelog.notices import Notices
from scfm.mission import MissionOverrides, MissionUnavailable, contract_key, resolve
from scfm.policy import POSITIONS, evaluate, to_configs
from scfm.policy.led import off
from scfm.policy.evaluate import PAGES
from scfm.jump_eta import JumpEta, load_jumps, save_jumps
from scfm.lock_countdown import JumpCountdown
from scfm.places import PlaceBook, load_places, save_places
from scfm.mission_book import MissionBook, load_missions, save_missions
from scfm.mission_eta import MissionEta, load_eta, save_eta
from scfm.qt_blocked import ClimbOut, QtBlocked, in_atmosphere
from scfm.server_health import ServerHealth
from scfm.session import Session
from scfm.qt_fuel import QtFuelMeter, load_rates, save_rates
from scfm.state import StateStore, translate, translate_cockpit
from scfm.state.cockpit import ContractDetails
from scfm.ship_art import size_of
from scfm.state.tri import Known
from scfm.telemetry.actions import (ALLOWLIST, LOCAL_MIN_INTERVAL, ActionClient,
                                    ActionUnavailable)
from scfm.telemetry.client import TelemetryClient
from scfm.telemetry.profile import channel_name, channel_root, find_profile, profile_stamp, valid_passphrase
from scfm.telemetry.recording import replay_events
from scfm.ui.cockpit import AirWatch, SlowAlarms, cockpit_status
from scfm.ui.quantum import duration, quantum_status
from scfm.vkb.device import LedWriter, ScannedDevice, open_device
from scfm.vkb.inventory import KNOWN_PIDS, SEM_LEDS
from scfm.vkb.ledmap import EVO_SLOTS, SEM_SLOTS, LedMap, channel as slot_channel, label as slot_label
from scfm.vkb.protocol import Bicolor, ColorMode, LedConfig, Pattern, bicolor

log = logging.getLogger(__name__)

IDENTIFY_SECONDS = 3.0
_LOG_STAMP = re.compile(r"^<[^<>]*>")                # a Game.log line's time
SEM_UNKNOWN_NAME = "EVO + SEM (PID unknown)"
# Lights whatever channels the LED has (bicolour, mono or RGB), flashing from firmware.
_FULL, _NONE = (7, 7, 7), (0, 0, 0)


def _blink(led_id: int, channels: set[int]) -> LedConfig:
    """Fast blink on the given colour channels, full on every colour slot so it
    lights whatever the LED is (RGB, mono, bicolour)."""
    if channels == {2}:
        return LedConfig(led_id, _NONE, _FULL, Pattern.FAST, ColorMode.COLOR2)
    if channels == {1, 2}:
        return LedConfig(led_id, _FULL, _FULL, Pattern.FAST, ColorMode.COLOR1_PLUS_2)
    return LedConfig(led_id, _FULL, _NONE, Pattern.FAST, ColorMode.COLOR1)
NOT_DRIVEN = ("off", "solid", "not driven by the app")
POSITION_OF_SLOT = {slot: pos for pos, slot in POSITIONS.items()}   # GEAR_L -> G1

LOG_BATCH = 1000            # Game.log lines per recording queue item
PROFILE_RECHECK = 5.0       # s between profile-file stamp checks while the link wants credentials
WAITING_CLEAR_AFTER = 5.0   # s without frames before stale state stops showing as live
# Bare EVO sticks never carry the SEM. The EVO+SEM composite PID is unknown (§2.7).
BARE_EVO_PIDS = frozenset(pid for pid, name in KNOWN_PIDS.items()
                          if "EVO" in name and "SEM" not in name)


def select_sem(devices: list[ScannedDevice], sem_pid: int | None = None
               ) -> tuple[ScannedDevice | None, str]:
    """Pick the device that carries the SEM's LEDs, and say why (or why not).

    Candidates have the LED interface and are not a known bare EVO. Exactly one
    is the SEM; zero or several drive nothing. `sem_pid` overrides the guess.
    """
    leds = [d for d in devices if d.led_interface]
    if sem_pid is not None:
        hits = [d for d in leds if d.info.pid == sem_pid]
        if len(hits) == 1:
            return hits[0], f"SEM: 0x{sem_pid:04X} (--sem-pid)"
        if not hits:
            return None, f"--sem-pid 0x{sem_pid:04X}: no such device with an LED interface"
        return None, f"--sem-pid 0x{sem_pid:04X} matches {len(hits)} interfaces"
    cands = [d for d in leds if d.info.pid not in BARE_EVO_PIDS]
    if len(cands) == 1:
        d = cands[0]
        return d, f"SEM: 0x{d.info.pid:04X} (only LED-capable device that is not a bare EVO)"
    if not cands:
        return None, "no SEM found: no VKB device exposes the LED interface"
    pids = ", ".join(f"0x{d.info.pid:04X}" for d in cands)
    return None, f"several candidates: {pids}, pass --sem-pid"


class ReplayClient:
    """Stands in for TelemetryClient: replays a recording (frames and Game.log lines)
    at `speed` times real time, looping. `on_loop` runs at the start of each pass."""

    def __init__(self, path, pool, on_frame, on_link, on_gamelog=None, on_loop=None,
                 speed: float = 1.0, sleep=asyncio.sleep) -> None:
        self._path, self._pool, self._on_frame, self._on_link = path, pool, on_frame, on_link
        self._on_gamelog, self._on_loop = on_gamelog, on_loop
        self._speed, self._sleep = speed, sleep
        self._task: asyncio.Task | None = None

    def set_passphrase(self, passphrase: str) -> None:
        """Replay has no remote connection to authenticate."""

    async def run(self) -> None:
        self._task = asyncio.current_task()
        events = await asyncio.to_thread(lambda: list(replay_events(self._path, self._pool)))
        if not events:
            log.warning("replay file %s has no frames", self._path)
            self._on_link("waiting")
            await asyncio.Event().wait()
        self._on_link("live")
        while True:
            if self._on_loop is not None:
                self._on_loop()
            prev = 0.0
            for t, kind, payload in events:
                await self._sleep(max(0.0, t - prev) / self._speed)
                prev = t
                if kind == "frame":
                    self._on_frame(payload)
                elif self._on_gamelog is not None:
                    self._on_gamelog(payload)
            await self._sleep(0.5)

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@dataclass(eq=False)
class DeviceOut:
    """One LED-capable VKB device: its handle, its single writer, what it should show."""
    path: bytes
    pid: int
    key: str
    has_sem: bool = False
    dev: object = None
    writer: object = None
    error: str | None = None
    configs: list | None = None      # what compose() last produced
    desired: list | None = None      # next write; coalesced to the latest
    task: asyncio.Task | None = None
    touched: set = field(default_factory=set)       # every id the app has written here
    identify: dict = field(default_factory=dict)    # led id -> clock time the blink ends

    @property
    def name(self) -> str:
        if self.has_sem and self.pid not in KNOWN_PIDS:
            return SEM_UNKNOWN_NAME
        return KNOWN_PIDS.get(self.pid) or f"VKB 0x{self.pid:04X}"


def device_keys(devices: list[ScannedDevice]) -> list[str]:
    """`0x%04X` per device; `0x%04X#n` (n = 0-based, scan order) when pids repeat."""
    counts: dict[int, int] = {}
    for d in devices:
        counts[d.info.pid] = counts.get(d.info.pid, 0) + 1
    seen: dict[int, int] = {}
    keys = []
    for d in devices:
        pid = d.info.pid
        keys.append(f"0x{pid:04X}" + (f"#{seen.get(pid, 0)}" if counts[pid] > 1 else ""))
        seen[pid] = seen.get(pid, 0) + 1
    return keys


DESTINATION_KEEP_S = 15 * 60


@contextlib.contextmanager
def _spare_leds(what: str):
    """An extra that fails must not cost the LEDs."""
    try:
        yield
    except Exception:  # noqa: BLE001
        log.exception("%s failed", what)


def find_game_log(exe) -> Path | None:
    """<channel root>/Game.log, the name matched case-insensitively. Blocking."""
    root = channel_root(Path(exe))
    try:
        for entry in os.scandir(root):
            if entry.name.lower() == "game.log" and entry.is_file():
                return Path(entry.path)
    except OSError:
        pass
    return None


_NEVER = object()                 # nothing published yet (None is a value too)


class Core:
    def __init__(self, hub, *, clock: Callable[[], float] = time.monotonic,
                 client_factory=TelemetryClient, tick: float = 0.2,
                 writer_factory=LedWriter, open_device=open_device,
                 sem_pid: int | None = None, tap: Callable | None = None,
                 ledmap: LedMap | None = None, passphrase: str = "",
                 profile_finder=find_profile, profile_stamper=profile_stamp,
                 actions_factory=ActionClient.for_pool,
                 cargo_path=None, mission_path=None, cargo_table: dict | None = None,
                 qt_fuel_path=None, landing_path=None, eta_path=None, jump_path=None, places_path=None,
                 book_path=None, loads_path=None, bases_path=None, reputation_path=None, stops_path=None,
                 recording=None, replay_file: Path | None = None, mock: bool = False,
                 log_listener=None, dev=None,
                 wall_clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)) -> None:
        self.hub, self._clock, self._factory, self._tick = hub, clock, client_factory, tick
        self._writer_factory, self._open, self._sem_pid, self._tap = (
            writer_factory, open_device, sem_pid, tap)
        self.ledmap = ledmap if ledmap is not None else LedMap(None)
        self.store = StateStore()
        self.page = "combat"
        self._unsupported: set = set()
        self._link = "down"
        self._waiting_since: float | None = None
        self._fingerprint: str | None = None
        self._passphrase = ""
        self._source = "none"            # none | env | manual | profile: <channel>
        self._exe = None
        self._profile_finder, self._profile_stamper = profile_finder, profile_stamper
        self._profile_stamp: tuple | None = None
        self._profile_checked = float("-inf")
        self._frame_received_at: float | None = None
        self._quantum_published = None
        self._cockpit_published = None
        self._cargo_path, self._mission_path, self._cargo_table = cargo_path, mission_path, cargo_table
        self._ship_sizes: dict[str, float] = {}
        self.cargo = CargoBook(cargo_table)
        self.missions = MissionOverrides()
        self._cargo_status = None
        self._cargo_published = False       # nothing published yet (None is a value too)
        self._cargo_lock = asyncio.Lock()
        self.qt_fuel = QtFuelMeter()
        self._qt_fuel_path = qt_fuel_path
        self.landing = LandingGuide(fixed_brakes=mock)       # WP38: approach speed and PULL UP
        self._landing_path = landing_path
        self.landing.is_planet = lambda name: self.places.is_planet(name)
        self._landing_published: object = _NEVER
        self.eta = MissionEta()             # WP40: time left to finish the tracked delivery
        self._eta_path = eta_path
        self._eta_published = None
        self.places = PlaceBook()           # what the game's numbers are called, on each server
        self._places_path = places_path
        self.bases: list[dict] = []         # WP49: the bases' layouts, from the player's own game files
        self._bases_path = None if mock or replay_file is not None else bases_path
        self._reputation_path = None if mock or replay_file is not None else reputation_path
        self._stops_path = None if mock or replay_file is not None else stops_path
        self.stops: dict[str, list] = {}    # planet -> its stations and cities (scfm/gamedata/stops.py)
        self.reputation: dict[str, list] = {}       # contract -> what it gives (scfm/gamedata/reputation.py)
        self.jump_eta = JumpEta(self.places)    # WP41: time of the selected jump, before it starts
        self._jump_path = jump_path
        self._jumped = False                # out of a jump, its calibration not cleared yet
        self._air = AirWatch()
        self.notices = Notices()            # WP42: ship delivery, restricted area, impound
        self._notices_published = None
        self.arms = Arms()                  # the Hulls' arms, which the telemetry leaves out
        self._arms_published = None
        self.base = BasePlace()             # the ground base landed at
        self._base_published: object = _NEVER
        self._hubs_published: dict = {}     # part of a hub -> its core: one place
        self.qt_blocked = QtBlocked()       # WP48: why the jump was refused
        self.jump_countdown = JumpCountdown()
        self.climb_out = ClimbOut()         # the way left up to where the drive calibrates
        self.session = Session()            # WP48: deaths, blueprints, aUEC spent
        self._session_published = None
        self.server_health = ServerHealth()
        self._server_health_published: object = _NEVER
        self.cargo_lift = CargoLift()       # WP47: the freight elevator, and the cargo called up with it
        self._loads_path = loads_path
        self._cargo_lift_published = None
        self._earnings_published = None
        self.book = MissionBook()           # WP45: every mission seen, until it ends
        self._book_path = book_path
        self._book_published = None
        self._slow_alarms = SlowAlarms()    # caution lamps that turn red after a while
        self._learned_lock = asyncio.Lock()
        self._learned_saves: set[asyncio.Task] = set()
        self._tracker = Tracker()           # WP7: missions from Game.log
        self._log_status = "no_game"
        self._log_path: Path | None = None
        self._log_tail: LogTail | None = None
        self._log_caught_up = False         # False while reading lines written in the past
        self._missions_published = None
        self.flight = FlightLog()           # WP29: landed / airborne times of the game session
        self._flight_published = None
        self._last_run: str | None = None   # start of the latest run, kept after it ends
        self._log_seen = False              # a Game.log was read before: another one is a restart
        self._recording, self._replay_file = recording, replay_file   # WP8
        self._mock = mock                    # the replay file is synthetic (mock mode)
        self._utcnow = wall_clock
        self._log_listener = log_listener    # .line(str) for new lines, .reset()
        self._dev = dev                      # DevTap while dev mode is on, else None
        self._listed = None                  # (client, status, names): the game's last action list
        self._recording_published = None
        self._mission_lock = asyncio.Lock()
        self._dest_name: str | None = None      # last quantum destination, kept after arrival
        self._dest_seen = 0.0
        self._client = None
        self._actions_factory = actions_factory
        self._actions = None             # ActionClient, None = unsupported / no exe schema yet
        self._available: set[str] = set()
        self._action_sent: dict[str, float] = {}
        self._actions_task: asyncio.Task | None = None
        self._publish_actions("unavailable")
        if passphrase:
            self._apply_passphrase(passphrase, "env")
        self._client_task: asyncio.Task | None = None
        # LED output: one DeviceOut per LED-capable device, in scan order
        self._outs: dict[bytes, DeviceOut] = {}
        self._sem_path: bytes | None = None
        self._leds: dict = {}
        self._published = None
        self._hw_published = None
        self._sem_base: dict = {"pid": None, "reason": "no device scan yet"}
        self._closed = False
        hub.publish(link=self._link, passphrase_source=self._source)
        if replay_file is not None:
            self._log_status = "ok"       # lines come from the recording
        self._publish_recording()
        self._publish_cargo()
        self._publish_sem()
        self.refresh()

    # ---- telemetry side ----

    @property
    def exe(self):
        """The game's program, once found."""
        return self._exe

    async def on_report(self, report) -> None:
        if self._closed:
            return
        self._unsupported = set(report.unsupported)
        if self._recording is not None and report.pool is not None:
            self._recording.set_pool(report.pool)
        self._exe = getattr(report, "exe", None)
        if self._exe is not None and (self._bases_path or self._stops_path or self._reputation_path):
            task = asyncio.get_running_loop().create_task(self._load_game_files(self._exe))
            self._learned_saves.add(task)
            task.add_done_callback(self._learned_saves.discard)
        if self._source in ("none", "profile"):
            await self._load_profile()
        if not report.telemetry_ok:
            self._actions = None
            await self._stop_client()
            self._fingerprint = None
            self._set_link("down")
        elif report.fingerprint != self._fingerprint or self._client is None:
            await self._stop_client()
            self._set_link("down")
            self._fingerprint = report.fingerprint
            self._client = self._factory(report.pool, self.on_frame, self.on_link)
            if self._passphrase:
                self._client.set_passphrase(self._passphrase)
            self._actions = self._actions_factory(report.pool)
            if self._actions is not None and self._passphrase:
                self._actions.set_passphrase(self._passphrase)
            self._publish_actions("unavailable" if self._actions else "unsupported")
            self._client_task = asyncio.get_running_loop().create_task(self._client.run())
        self.refresh()

    async def _stop_client(self) -> None:
        client, task = self._client, self._client_task
        self._client = self._client_task = None
        if task is not None:
            task.cancel()          # also covers a task that has not started yet
        if client is not None:
            await client.stop()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    def on_frame(self, msg) -> None:
        """Called by the client per frame. Never raises: a bad frame must not
        kill the telemetry stream."""
        started = time.perf_counter()
        self._handle_frame(msg)
        if self._dev is not None:
            try:
                self._dev.handled(msg, time.perf_counter() - started, self._unsupported)
            except Exception:  # noqa: BLE001
                log.exception("performance figures failed")

    def _handle_frame(self, msg) -> None:
        try:
            if self._tap is not None:
                try:
                    self._tap(msg)
                except Exception:  # noqa: BLE001 - a recorder failure must not cost the LEDs
                    log.exception("frame tap failed")
            if self._recording is not None:
                try:
                    self._recording.frame(msg)
                except Exception:  # noqa: BLE001
                    log.exception("recording failed")
            if self._dev is not None:
                try:
                    self._dev.frame(msg)
                except Exception:  # noqa: BLE001
                    log.exception("dev tap failed")
            state = translate(msg, self._unsupported)
            view = translate_cockpit(msg, self._unsupported)
            self._frame_received_at = time.time()
            now = self._clock()
            self.store.update(state, now, view)
            if self._link == "live":
                landed = state.is_landed
                self.flight.observe(landed.value if isinstance(landed, Known) else None, now)
                self.cargo_lift.flying(landed == Known(False), now)
            uec = view.uec_balance
            # published by the refresh below
            balance = uec.value if isinstance(uec, Known) and self._link == "live" else None
            self._tracker.balance(balance, now)
            self._follow_session(msg, balance, now)
            self._measure_qt_fuel(state, view)
            self._guide_landing(state, view, now)
            self.refresh()
        except Exception:  # noqa: BLE001
            log.exception("frame handling failed")

    def _follow_session(self, msg, balance: int | None, now: float) -> None:
        with _spare_leds("the session figures"):
            self.session.frame(msg, self._unsupported)
            self.session.balance(balance)
        with _spare_leds("the server health"):
            self.server_health.observe(read_game(msg, self._unsupported).get("server_fps"), now)

    def _session_line(self, line: str, live: bool = True) -> None:
        with _spare_leds("reading a line for the session"):
            self.session.line(line)
        with _spare_leds("reading a line for the arms"):
            self.arms.line(line)
        with _spare_leds("reading a line for the quantum drive"):
            if live:
                self.qt_blocked.line(line, self._clock())

    def _reset_session(self) -> None:
        self.session.reset()
        self.qt_blocked.reset()

    def _measure_qt_fuel(self, state, view) -> None:
        """Learn fuel per Gm from the raw frame; a new sample is saved off the loop."""
        try:
            name = view.vehicle_class_name
            learned = self.qt_fuel.observe(state, name.value if isinstance(name, Known) else None)
        except Exception:  # noqa: BLE001 - the estimate must not cost the LEDs
            log.exception("quantum fuel measurement failed")
            return
        if learned:
            self._save_learned(save_rates, self.qt_fuel, self._qt_fuel_path)

    def _guide_landing(self, state, view, now: float) -> None:
        """Follow a descent (WP38); what it taught about the ship's braking is saved off the loop."""
        try:
            if self._link != "live":
                return
            learned = self.landing.observe(state, view, now)
        except Exception:  # noqa: BLE001 - the advice must not cost the LEDs
            log.exception("the landing guide failed")
            self.landing.abandon()
            return
        if learned:
            self._save_learned(save_brakes, self.landing, self._landing_path)

    def _save_learned(self, save, meter, path) -> None:
        # what a replay teaches must not be saved as the player's own
        if path is None or self._replay_file is not None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        async def run() -> None:
            async with self._learned_lock:
                try:
                    await save(meter, path)
                except OSError:
                    log.exception("saving %s failed", path.name)

        task = loop.create_task(run())
        self._learned_saves.add(task)
        task.add_done_callback(self._learned_saves.discard)

    def on_link(self, state: str) -> None:
        try:
            self._set_link(state)
            self.refresh()
        except Exception:  # noqa: BLE001
            log.exception("link handling failed")

    def _set_link(self, state: str) -> None:
        previous = self._link
        if self._recording is not None:
            try:
                self._recording.on_link(state)
            except Exception:  # noqa: BLE001
                log.exception("recording failed")
            self._publish_recording()
        if state != previous:
            self._waiting_since = self._clock() if state == "waiting" else None
        self._link = state
        if state != "live":
            self.qt_fuel.abandon()
            self.landing.abandon()
            self.flight.unlink()
            self._tracker.balance(None, self._clock())
            with _spare_leds("the session figures"):
                self.session.balance(None)
                self.server_health.reset()
        if state == "live" and previous != "live":
            self._refresh_actions()
        elif state != "live" and self._actions is not None and previous == "live":
            self._publish_actions("unavailable")
        if state in ("down", "auth_required"):
            self.store.clear()
        self.hub.publish(link=state)

    # ---- game actions (user-pressed only; see scfm/telemetry/actions.py) ----

    def _publish_actions(self, status: str, available: set[str] | None = None) -> None:
        self._available = available if available is not None else set()
        self.hub.publish(actions={"status": status, "available": sorted(self._available)})

    def _refresh_actions(self) -> None:
        """Ask the game what it lets us trigger: on each connect to live and after a
        passphrase change. Async, never blocks the loop; a newer refresh replaces an older."""
        if self._actions is None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._actions_task is not None and not self._actions_task.done():
            self._actions_task.cancel()
        self._actions_task = loop.create_task(self._list_actions(self._actions))

    def set_dev(self, tap) -> None:
        """Dev mode turned on (its DevTap) or off (None) while the app runs."""
        self._dev = tap
        if tap is not None and self._listed is not None and self._listed[0] is self._actions:
            tap.actions_listed(*self._listed[1:])

    async def _list_actions(self, client) -> None:
        status, names = await client.list_actions()
        if client is not self._actions:
            return
        self._listed = (client, status, names)
        if self._dev is not None:
            self._dev.actions_listed(status, names)     # everything the game lists
        self._publish_actions(status, names & ALLOWLIST if status == "ok" else set())

    async def trigger_action(self, name: str) -> str:
        """One tap of `name`, because the user pressed its button. ValueError if the
        name is not allowlisted, ActionUnavailable if the game has not listed it."""
        if name not in ALLOWLIST:
            raise ValueError(f"action {name!r} is not allowed")
        if self._actions is None:
            return "unsupported"
        if name not in self._available:
            raise ActionUnavailable(f"the game does not list {name!r} right now")
        now = self._clock()
        last = self._action_sent.get(name)
        if last is not None and now - last < LOCAL_MIN_INTERVAL:
            return "rate_limited"
        self._action_sent[name] = now
        result = await self._actions.trigger(name)
        if result == "auth_required":
            self._publish_actions("auth_required")
        return result

    # ---- cargo and mission type (WP5) ----

    async def load_state(self) -> None:
        """Read the ship table, the saved hold and the mission overrides, off the loop."""
        if self._cargo_table is None:
            self._cargo_table = await load_table()
        self._ship_sizes = await load_sizes()
        book = await load_book(self._cargo_path, self._cargo_table)
        seen = self.cargo.status()
        if seen is not None:                 # a frame arrived while the files were loading
            book.follow(seen["class_name"], seen["ship_name"])
        self.cargo = book
        await self.missions.load(self._mission_path)
        await load_rates(self.qt_fuel, self._qt_fuel_path)
        await load_brakes(self.landing, self._landing_path)
        await load_eta(self.eta, self._eta_path)
        await load_jumps(self.jump_eta, self._jump_path)
        if self._replay_file is None:
            await load_places(self.places, self._places_path)
            await load_calls(self.cargo_lift, self._loads_path)
            await load_missions(self.book, self._book_path)
        self._publish_cargo()
        self.refresh()

    def _publish_cargo(self) -> None:
        status = self.cargo.status()
        if not self._cargo_published or status != self._cargo_status:
            self._cargo_published, self._cargo_status = True, status
            self.hub.publish(cargo=status)
        self._publish_missions()

    # ---- recording (WP8) ----

    def _publish_recording(self) -> None:
        if self._replay_file is not None:
            try:
                size = self._replay_file.stat().st_size
            except OSError:
                size = None
            status = {"state": "replay", "file": self._replay_file.name, "bytes": size}
            if self._mock:
                status["mock"] = True
        elif self._recording is not None:
            status = self._recording.status()
        else:
            status = {"state": "off", "file": None, "bytes": None}
        if status != self._recording_published:
            self._recording_published = status
            self.hub.publish(recording=status)

    def replay_gamelog(self, line: str) -> None:
        """Replay mode: a recorded Game.log line goes to the tracker, as a tail would."""
        # the listener compares the stamp with the wallet's movements, which happen now
        now = self._utcnow().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
        self._notify_log("line", _LOG_STAMP.sub(f"<{now}Z>", line, count=1))
        if self._dev is not None:
            self._dev.gamelog((line,))
        self.jump_eta.line(line, now=self._clock())
        self.notices.line(line, self._clock())
        self.cargo_lift.line(line, self._clock())
        self._session_line(line)
        event = parse_line(line)
        if event is not None:
            self._tracker.apply(event, where=self._live_place(), now=self._clock())
            self._publish_missions()

    def replay_loop(self) -> None:
        """Replay mode: the recording starts over, so does what it built."""
        self._notify_log("reset")
        self._tracker.reset()
        self.book.reset()
        self.eta.reset()
        self.jump_eta.reset()
        self.notices.reset()
        self.cargo_lift.reset()
        self._reset_session()
        self.arms.reset()
        self.places.leave()
        self.base.reset()
        self.server_health.reset()
        self._last_run = None
        self._dest_name = None
        self.qt_fuel.abandon()
        self.landing.abandon()
        self.flight.reset()
        self._publish_missions()
        self._publish_flight()

    # ---- flight data while landed (WP29) ----

    def _publish_flight(self) -> None:
        now = self._clock()
        missions = self._missions_published or {}
        active = missions.get("active", [])
        started = min((m["accepted_at"] for m in active if m["accepted_at"]), default=None)
        # once its last contract is handed in, the run stays shown until a new one is accepted
        if started is None and self._last_run is None:
            self._last_run = self._tracker.last_ended_accepted_at()
        over = started is None and self._last_run is not None
        if started is not None:
            self._last_run = started
        elif over:
            started = self._last_run
        ended_at = max((m["ended_at"] for m in missions.get("ended", [])
                        if over and m.get("ended_at") and m["ended_at"] >= started), default=None)
        delivered, done = self._tracker.ended_since(started)
        landed_for = self.flight.landed_for(now)
        payload = {
            "landed": self.flight.landed,
            # whole seconds: one publish a second, not one a frame
            "landed_for_s": None if landed_for is None else int(landed_for),
            "airborne_s": int(self.flight.airborne_s),
            "run_started_at": started,
            "run_over": over, "run_ended_at": ended_at,
            # a telemetry-only entry is left out: it can repeat a contract that just ended
            "delivered_scu": delivered + (sum(m["scu_done"] for m in active
                                              if m["source"] == "log") if started else 0),
            "contracts_done": done,
            "earned_auec": missions.get("totals", {}).get("earned_auec", 0)}
        if payload != self._flight_published:
            self._flight_published = payload
            self.hub.publish(flight_log=payload)

    # ---- missions from Game.log (WP7) ----

    def _publish_missions(self) -> None:
        payload = self._tracker.snapshot(self.cargo.status(), self._log_status,
                                         self._dest_name, self._tracked_for_missions())
        if payload != self._missions_published:
            self._missions_published = payload
            self.hub.publish(missions=payload)
            self._publish_flight()
        earnings = {**self._tracker.earnings(self.missions.get), "outcomes": self._tracker.outcomes(),
                    "reputation": reputation.total(self.reputation, self._tracker.completed_contracts())}
        if earnings != self._earnings_published:
            self._earnings_published = earnings
            self.hub.publish(earnings=earnings)
        self._publish_book()

    def _publish_book(self) -> None:
        details = self._tracked_contract()
        tracked = None if details is None else {
            **self._tracked_for_missions(),
            **{key: value if type(value) is int else None
               for key, value in (("completed", details.completed), ("total", details.total))}}
        self._tracker.hear(tracked)
        if self.book.observe(self._tracker.open_missions(), self._tracker.ended_missions(), tracked):
            self._save_learned(save_missions, self.book, self._book_path)
        contracts = self.book.contracts()
        status = [{**row, "reputation": self.reputation.get((contracts.get(row["id"]) or "").lower(), [])}
                  for row in self.book.status()]
        if status != self._book_published:
            self._book_published = status
            self.hub.publish(open_missions=status)

    async def clear_missions(self, mission_id: str | None) -> dict:
        """Take one mission off the list, or with None all but the tracked one."""
        cleared = self.book.clear(mission_id)
        if cleared:
            self._save_learned(save_missions, self.book, self._book_path)
        self._publish_book()
        return {"cleared": cleared}

    def _publish_eta(self, tracked: dict | None, quantum: dict, now: float) -> None:
        try:
            learned = self.eta.observe(self._missions_published, tracked, quantum, now,
                                       self._log_caught_up or self._replay_file is not None)
        except Exception:  # noqa: BLE001 - the estimate must not cost the LEDs
            log.exception("the mission ETA failed")
            return
        if learned:
            self._save_learned(save_eta, self.eta, self._eta_path)
        status = self.eta.status()
        if status != self._eta_published:
            self._eta_published = status
            self.hub.publish(mission_eta=status)

    def _predict_jump(self, quantum: dict, view) -> None:
        """Adds `locked` (on the target and calibrated) and, then, the time the jump will take."""
        # The game says IDLE while it calibrates and once it is done; ALIGNING lasts 0.1 s, just before the jump
        phase, ready = quantum["state"], (quantum["calibration_ratio"] or 0) >= .995
        self._jumped = phase == "TRAVELING" or self._jumped and ready
        quantum["locked"] = phase in ("IDLE", "ALIGNING") and ready and not self._jumped
        quantum["jump_seconds"] = quantum["jump_time"] = quantum["target"] = quantum["jump_in"] = None
        quantum["target_set"] = quantum["surface"] = quantum["detour"] = False
        quantum["blocked"] = quantum["fuel_need"] = quantum["exit"] = None
        with _spare_leds("the refused jump"):
            self.qt_blocked.observe(phase)
            quantum["blocked"] = self.qt_blocked.status(self._clock())
        try:
            name = getattr(view, "vehicle_class_name", None)
            learned = self.jump_eta.observe(quantum, name.value if isinstance(name, Known) else None, self._clock())
            seconds = self.jump_eta.seconds() if quantum["locked"] else None
            chosen, quantum["target"] = self.jump_eta.target
            quantum["surface"] = self.jump_eta.surface
            if (quantum["destination"] or phase == "TRAVELING") and quantum["surface"] and quantum["target"]:
                quantum["destination"] = quantum["target"]          # the game gives only the planet, or nothing
            # it calibrates only on a target; IDLE alone does not say that there is none
            quantum["target_set"] = phase in ("IDLE", "ALIGNING") and not self._jumped and (
                chosen or (quantum["calibration_ratio"] or 0) > 0)
            quantum["detour"] = self.jump_eta.detour
            # a target can be calibrated on while the drive cools down; what a jump left of its calibration is no target
            aimed = quantum["target_set"] or phase == "COOLDOWN" and not self._jumped and (
                chosen or (quantum["calibration_ratio"] or 0) > 0)
            quantum["jump_in"] = self.jump_countdown.seconds(
                quantum.get("spool_ratio"), quantum["calibration_ratio"], phase == "COOLDOWN", bool(aimed), self._clock())
            gm, rate = self.jump_eta.route_gm(), quantum["fuel_per_gm"]
            if gm and rate and (quantum["target_set"] or quantum["locked"]):
                quantum["fuel_need"] = gm * rate
            places, altitude, climb, air = (x.value if isinstance(x, Known) else None for x in (
                getattr(view, k, None) for k in ("location_hierarchy", "altitude", "vertical_speed", "atmospheric_density")))
            out = self.climb_out.status(places, altitude, climb, quantum["target_set"], self._clock(), air)
            if phase in ("IDLE", "OFF", "COOLDOWN") and not quantum["calibration_ratio"]:
                quantum["exit"] = out
                if quantum["target_set"] and quantum["blocked"] != "obstructed" and in_atmosphere(places, altitude, air):
                    quantum["blocked"] = "atmosphere"
        except Exception:  # noqa: BLE001 - the estimate must not cost the LEDs
            log.exception("the jump time failed")
            return
        if learned:
            self._save_learned(save_jumps, self.jump_eta, self._jump_path)
        if seconds is not None:
            quantum["jump_seconds"], quantum["jump_time"] = math.ceil(seconds), duration(seconds)

    def _tracked_for_missions(self) -> dict | None:
        details = self._tracked_contract()
        if details is None:
            return None
        objective = details.objective.value if isinstance(details.objective, Known) else None
        return {"contract_id": details.contract_id, "title": details.title,
                "giver": details.giver, "objective": objective}

    def _update_destination(self, quantum: dict, now: float) -> None:
        name = quantum.get("destination")
        if isinstance(name, str) and name.strip():
            self._dest_name, self._dest_seen = name.strip(), now
        elif self._dest_name is not None and now - self._dest_seen > DESTINATION_KEEP_S:
            self._dest_name = None

    async def reset_missions(self) -> dict:
        """Forget every tracked contract; the log is read on from its current end."""
        async with self._mission_lock:
            self._tracker.reset()
            self.eta.reset()
            self.jump_eta.reset()
            self.notices.reset()
            self.cargo_lift.reset()
            self.cargo_lift.changed = True
            self._reset_session()
            self._last_run = None
            self._dest_name = None
            if self._log_tail is not None:
                try:
                    await asyncio.to_thread(self._log_tail.skip_to_end)
                except OSError:
                    pass
            self._publish_missions()
        return self._missions_published

    async def poll_missions(self) -> None:
        async with self._mission_lock:
            await self._poll_missions()

    async def _poll_missions(self) -> None:
        """One read of Game.log (off the loop); publishes `missions` when it changed."""
        if self._replay_file is not None:
            return                      # lines come from the recording, not Game.log
        exe = self._exe
        if exe is None:
            self._set_log(None, "no_game")
            return
        path = await asyncio.to_thread(find_game_log, exe)
        if path is None:
            self._set_log(None, "not_found")
            return
        if path != self._log_path:
            if self._log_seen:
                self.flight.reset()
            self._log_seen = True
            self._tracker.reset()
            self.eta.reset()
            self.jump_eta.reset()
            self.notices.reset()
            self.cargo_lift.new_log()
            self._reset_session()
            self._last_run = None
            self._recorded_reset()
            self._log_path, self._log_tail = path, LogTail(path)
            self._log_caught_up = False
        try:
            lines, reset = await asyncio.to_thread(self._log_tail.poll)
        except FileNotFoundError:
            self._set_log(None, "not_found")
            return
        except OSError:
            self._log_status = "unreadable"
            self._publish_missions()
            return
        if reset:
            self.flight.reset()
            self._tracker.reset()
            self.eta.reset()
            self.jump_eta.reset()
            self.notices.reset()
            self.cargo_lift.new_log()
            self._reset_session()
            self._last_run = None
            self._recorded_reset()
            self._log_caught_up = False
        self._log_status = "ok"
        live = self._log_caught_up          # else these lines were written in the past
        where = self._live_place() if live else None
        self._log_caught_up = self._log_caught_up or not self._log_tail.behind
        pairs = []
        for line in lines:
            if live:
                self._notify_log("line", line)
                self.notices.line(line, self._clock())
            self.jump_eta.line(line, live, self._clock())
            self.cargo_lift.line(line, self._clock(), live)
            self._session_line(line, live)
            event = parse_line(line)
            if event is not None:
                self._tracker.apply(event, where=where, now=self._clock() if live else None)
            pairs.append((line, event is not None))
        if self.places.changed:
            self._save_learned(save_places, self.places, self._places_path)
        if self._recording is not None:
            # batches: a very long first poll must not overflow the writer's queue
            for i in range(0, len(pairs), LOG_BATCH):
                self._recording.gamelog_batch(pairs[i:i + LOG_BATCH])
        if self._dev is not None:
            self._dev.gamelog(lines)
        self._publish_missions()
        listed = self._tracker.settle(self._utcnow().timestamp()) if self._log_caught_up else None
        if listed is not None:
            if self.book.keep_only(listed):
                self._save_learned(save_missions, self.book, self._book_path)
            self._publish_missions()
        self._publish_flight()

    def _recorded_reset(self) -> None:
        self.base.reset()
        self.arms.reset()                   # another log: another run of the game
        self.places.leave()
        if self._recording is not None:
            self._recording.gamelog_reset()
        self._notify_log("reset")

    def _notify_log(self, method: str, *args) -> None:
        if self._log_listener is None:
            return
        try:
            getattr(self._log_listener, method)(*args)
        except Exception as error:  # noqa: BLE001 - type only: a line holds player ids
            log.warning("log listener failed (%s)", type(error).__name__)

    def _set_log(self, path: Path | None, status: str) -> None:
        if path is None and self._log_path is not None:
            self._log_path = self._log_tail = None
            self._tracker.reset()
            self.eta.reset()
            self.jump_eta.reset()
            self.notices.reset()
            self.cargo_lift.new_log()
            self._reset_session()
            self._last_run = None
            self._recorded_reset()
        self._log_status = status
        self._publish_missions()

    async def run_missions(self, interval: float = 1.0) -> None:
        while not self._closed:
            try:
                await self.poll_missions()
            except Exception:  # noqa: BLE001
                log.exception("mission poll failed")
            await asyncio.sleep(interval)

    def _follow_ship(self, view) -> None:
        """The hold follows the last ship the player was in; no ship in a frame keeps it."""
        name, class_name = ((getattr(view, f, None) if view else None)
                            for f in ("vehicle_name", "vehicle_class_name"))
        if isinstance(class_name, Known):
            self.cargo.follow(class_name.value, name.value if isinstance(name, Known) else "")
            self._publish_cargo()

    def _where(self, view) -> str | None:
        names = view.location_hierarchy if view else None
        return names.value[-1] if isinstance(names, Known) and names.value else None

    def _live_place(self) -> str | None:
        """Where the player is now; None without a live link (the last place may be stale)."""
        return self._where(self.store.cockpit_snapshot()) if self._link == "live" else None

    async def cargo_op(self, op: str, scu) -> dict:
        """ValueError on a bad op or amount, CargoUnavailable when no ship is known."""
        view = self.store.cockpit_snapshot()
        async with self._cargo_lock:
            result = self.cargo.apply(op, scu, at=time.time(), where=self._where(view))
            self._publish_cargo()
            await save_book(self.cargo, self._cargo_path)
        return result

    def _tracked_contract(self):
        view = self.store.cockpit_snapshot()
        tracked = view.tracked_contract if view else None
        return tracked.value if isinstance(tracked, Known) and isinstance(
            tracked.value, ContractDetails) else None

    def _mission_override(self) -> str | None:
        details = self._tracked_contract()
        return None if details is None else self.missions.get(
            contract_key(details.contract_id, details.title))

    async def set_mission_type(self, kind: str | None) -> dict:
        """Set or clear the type override of the tracked contract. ValueError on a bad type,
        MissionUnavailable when no contract is tracked."""
        details = self._tracked_contract()
        key = None if details is None else contract_key(details.contract_id, details.title)
        if key is None:
            raise MissionUnavailable("no contract is tracked")
        self.missions.set(key, kind)
        objective = details.objective.value if isinstance(details.objective, Known) else None
        out = dict(zip(("type", "type_source"),
                       resolve(details.title, objective, self.missions.get(key))))
        self.refresh()
        await self.missions.save(self._mission_path)
        return out

    # ---- policy side ----

    def set_passphrase(self, passphrase: str) -> None:
        """An explicit entry (the UI). Beats the env var and the profile file for this session."""
        self._apply_passphrase(passphrase, "manual")

    def _apply_passphrase(self, passphrase: str, source: str) -> None:
        if not valid_passphrase(passphrase):
            raise ValueError("Passphrase must contain 1–128 printable ASCII characters.")
        changed = passphrase != self._passphrase
        self._passphrase = passphrase
        if source != self._source:
            self._source = source
            self.hub.publish(passphrase_source=source)
        if self._actions is not None:
            self._actions.set_passphrase(passphrase)
        if self._client is not None and (changed or source == "manual"):
            self._client.set_passphrase(passphrase)   # a manual entry always retries
            if self._link == "live":
                self._refresh_actions()

    def approaching(self, quantum: dict) -> str | None:
        """The name of the ground base just arrived at, until the landing or the next target. The calibration does not
        count as one: what is left of it lingers after the jump."""
        if quantum.get("state") == "TRAVELING" or self.jump_eta.target[0] or not self.base.near:
            return None
        return self.jump_eta.base_name(self.base.near)

    def base3d(self, quantum: dict) -> str | None:
        """The ground base to draw: only on approach (user, 2026-12-30). A part of a hub is drawn as its
        hub. None unless the layout is known."""
        name = self.approaching(quantum)
        drawn = self.places.hubs().get(name, name)
        return drawn if drawn and self.layout(drawn) else None

    def ship_side(self, ship) -> float | None:
        """The longest side of the ship flown, metres; None when it is not in the table."""
        return size_of(ship.value, self._ship_sizes) if isinstance(ship, Known) else None

    def layout(self, name: str) -> dict | None:
        """What the cockpit draws of the base `name`; None when there is none, or more than one."""
        found = [b for b in self.bases if b["name"] == name]
        return {k: found[0][k] for k in ("name", "pad", "blocks", "alt", "ground") if k in found[0]} if len(found) == 1 else None

    async def _load_game_files(self, exe) -> None:
        if self._bases_path is not None:            # one after the other: the game may be running
            await self._load_bases(exe)
        if self._stops_path is not None:
            await self._load_stops(exe)
        if self._reputation_path is not None:
            await self._load_reputation(exe)

    async def _load_stops(self, exe) -> None:
        """The stations and cities, read once per patch, off the loop. Without them a stop keeps the game's words."""
        try:
            got = await asyncio.to_thread(stops.load, exe, self._stops_path)
        except Exception:  # noqa: BLE001 - an extra must not stop telemetry
            log.exception("reading the places of the stations failed")
            return
        self.stops = got.stops
        self._tracker.name_spots(self._stop_at)
        what = f"stations of {len(got.stops)} planets" + (f" ({got.error})" if got.error else "")
        log.info("game files: %s %s", what, "from the cache" if got.seconds is None else f"read in {got.seconds:.1f} s")
        with _spare_leds("the stations"):
            self._publish_missions()

    def _stop_at(self, spots: dict[str, tuple]) -> str | None:
        """The station of a marker, {zone: its position there}. Far away the zone is the station's own, a number without
        a name: it is learned when the same marker is also given from the planet."""
        name = next(filter(None, (stops.name(self.stops, self.places.name(z), at) for z, at in spots.items())), None)
        if name is None:
            return next((self.places.name(z) for z in spots if self.places.is_station(z)), None)
        for zone, at in spots.items():
            if self.places.name(zone) is None and math.hypot(*at) <= stops.STATION_M:
                self.places.learn(zone, name, "station")
        return name

    async def _load_reputation(self, exe) -> None:
        """What the contracts give, read once per patch, off the loop. The app works the same without it."""
        try:
            got = await asyncio.to_thread(reputation.load, exe, self._reputation_path)
        except Exception:  # noqa: BLE001 - an extra must not stop telemetry
            log.exception("reading the reputation of the contracts failed")
            return
        self.reputation = got.contracts
        what = f"no reputation ({got.error})" if got.error else f"reputation of {len(got.contracts)} contracts"
        log.info("game files: %s %s", what, "from the cache" if got.seconds is None else f"read in {got.seconds:.1f} s")
        with _spare_leds("the reputation"):
            self._publish_missions()

    async def _load_bases(self, exe) -> None:
        """The layouts of the bases, read once per patch, off the loop. The app works the same without them."""
        try:
            got = await asyncio.to_thread(load_bases, exe, self._bases_path)
        except Exception:  # noqa: BLE001 - an extra must not stop telemetry
            log.exception("reading the base layouts failed")
            return
        self.bases = got.bases
        what = f"no base layouts ({got.error})" if got.error else f"{len(got.bases)} bases"
        log.info("game files: %s %s", what, "from the cache" if got.seconds is None else f"read in {got.seconds:.1f} s")

    async def _load_profile(self) -> None:
        """Look for the passphrase in the game profile (off the loop). Never overrides a
        manual entry; an env value is only replaced by `_recheck_profile` after a rejection."""
        exe = self._exe
        if exe is None or self._source == "manual":
            return
        try:
            found = await asyncio.to_thread(self._profile_finder, exe)
        except Exception:  # noqa: BLE001 - a broken profile must not stop telemetry
            log.exception("reading the telemetry profile failed")
            return
        self._profile_stamp = found.stamp
        if self._source == "manual" or not found.passphrase:
            return
        if self._source == "env" and self._passphrase:
            return
        self._apply_passphrase(found.passphrase, f"profile: {channel_name(found.path)}")

    async def check_now(self) -> None:
        """The "Check now" button: look for a (regenerated) passphrase in the game profile
        and make a client that is down or refused retry at once, instead of waiting for
        its backoff. A manual passphrase is never replaced."""
        if self._closed or self._link == "live":
            return
        if self._exe is not None and self._source != "manual":
            await self._reload_profile(force=True)
        retry = getattr(self._client, "retry_now", None)
        if retry is not None and self._link in ("down", "auth_required"):
            retry()

    async def _recheck_profile(self) -> None:
        """While the game rejects our credentials, pick up a regenerated passphrase."""
        if self._link != "auth_required" or self._source == "manual" or self._exe is None:
            return
        now = self._clock()
        if now - self._profile_checked < PROFILE_RECHECK:
            return
        self._profile_checked = now
        await self._reload_profile(force=False)

    async def _reload_profile(self, force: bool) -> None:
        try:
            if not force:
                stamp = await asyncio.to_thread(self._profile_stamper, self._exe)
                if stamp == self._profile_stamp:
                    return
            found = await asyncio.to_thread(self._profile_finder, self._exe)
        except Exception:  # noqa: BLE001
            log.exception("re-reading the telemetry profile failed")
            return
        self._profile_stamp = found.stamp
        if (found.passphrase and found.passphrase != self._passphrase
                and self._source != "manual"):
            self._apply_passphrase(found.passphrase, f"profile: {channel_name(found.path)}")

    def set_page(self, page: str) -> None:
        if page not in PAGES:
            raise ValueError(f"unknown page {page!r}; expected one of {sorted(PAGES)}")
        self.page = page
        self.refresh()

    def refresh(self) -> None:
        if self._closed:
            return
        now = self._clock()
        if (self._link == "waiting" and self._waiting_since is not None
                and now - self._waiting_since > WAITING_CLEAR_AFTER):
            self.store.clear()     # menus for too long: stale state must not look live
        state = self.store.snapshot(now)
        quantum = quantum_status(state, self._link, self._frame_received_at)
        (quantum["fuel_per_gm"], quantum["fuel_samples"],
         quantum["fuel_rate_live"]) = self.qt_fuel.estimate()
        view = self.store.cockpit_snapshot()
        self._predict_jump(quantum, view)
        quantum["base"] = quantum["approach"] = quantum["ship_side_m"] = None
        with _spare_leds("the base in 3D"):
            quantum["approach"] = self.approaching(quantum)
            quantum["base"] = self.base3d(quantum)
            if quantum["base"]:
                quantum["ship_side_m"] = self.ship_side(getattr(view, "vehicle_class_name", None))
        if quantum != self._quantum_published:
            self._quantum_published = quantum
            self.hub.publish(quantum=quantum)
        with _spare_leds("the notices"):
            landed, where = getattr(state, "is_landed", None), getattr(view, "jurisdiction", None)
            self.notices.observe(landed.value if isinstance(landed, Known) else None,
                                 where.value if isinstance(where, Known) else None,
                                 quantum["state"] == "TRAVELING", now)
        notices = self.notices.status(now)
        if notices != self._notices_published:
            self._notices_published = notices
            self.hub.publish(notices=notices)
        with _spare_leds("the base landed at"):
            landed, places = getattr(state, "is_landed", None), getattr(view, "location_hierarchy", None)
            self.base.observe(self.jump_eta.take_arrival(), landed.value if isinstance(landed, Known) else None,
                              quantum["state"] == "TRAVELING",
                              list(places.value) if isinstance(places, Known) else None, now)
            base = self.base.name(self.jump_eta.base_name)
            if base != self._base_published:
                self._base_published = base
                self.hub.publish(base=base)
            self.places.landed(self.base.point)
            hubs = self.places.hubs()
            if hubs != self._hubs_published:
                self._hubs_published = self.book.hubs = hubs
                self.hub.publish(hubs=hubs)
                self._publish_book()
        arms = self.arms.status()
        if arms != self._arms_published:
            self._arms_published = arms
            self.hub.publish(arms=arms)
        with _spare_leds("publishing the session figures"):
            session = self.session.status()
            if session != self._session_published:
                self._session_published = session
                self.hub.publish(session=session)
        with _spare_leds("publishing the server health"):
            health = self.server_health.status(now) if self._link == "live" else None
            if health != self._server_health_published:
                self._server_health_published = health
                self.hub.publish(server_health=health)
        cargo_lift = self.cargo_lift.status(now)
        if cargo_lift != self._cargo_lift_published:
            self._cargo_lift_published = cargo_lift
            self.hub.publish(cargo_lift=cargo_lift)
        if self.cargo_lift.changed:
            self.cargo_lift.changed = False
            self._save_learned(save_calls, self.cargo_lift, self._loads_path)
        landing = self.landing.status()
        if landing != self._landing_published:
            self._landing_published = landing
            self.hub.publish(landing=landing)
        self._follow_ship(view)
        self._update_destination(quantum, now)
        self._publish_missions()
        self._publish_flight()
        details = self._tracked_contract()
        self._publish_eta(None if details is None else
                          {"title": details.title, "completed": details.completed}, quantum, now)
        cockpit = cockpit_status(state, view, self._link, self._frame_received_at,
                                 self._mission_override(), slow=self._slow_alarms, now=now,
                                 air=self._air)
        if cockpit != self._cockpit_published:
            self._cockpit_published = cockpit
            self.hub.publish(cockpit=cockpit)
        self._leds = leds = evaluate(state, self.page)
        sem_ids = self._sem_ids()
        payload = {sem_ids[POSITIONS[pos]]: {"color": led.color, "pattern": led.pattern,
                                             "reason": led.reason, "position": pos}
                   for pos, led in leds.items() if sem_ids[POSITIONS[pos]] is not None}
        if (payload, self.page) != self._published:
            self._published = (payload, self.page)
            self.hub.publish(leds=payload, page=self.page)
        for out in self._outs.values():
            out.identify = {i: t for i, t in out.identify.items() if t > now}
            configs = self._compose(out)
            if configs != out.configs:
                out.configs = configs
                self._push(out)
        self._publish_hardware()

    async def run_tick(self) -> None:
        while True:
            await asyncio.sleep(self._tick)
            self._publish_recording()
            await self._recheck_profile()
            try:
                self.refresh()
            except Exception:  # noqa: BLE001
                log.exception("tick failed")

    # ---- LED ids and what each device should show ----

    def _sem_out(self) -> DeviceOut | None:
        return self._outs.get(self._sem_path) if self._sem_path is not None else None

    def _sem_ids(self) -> dict[str, int | None]:
        """SEM LED name -> id: the SEM device's map, or MobiFlight's ids before one is known."""
        out = self._sem_out()
        if out is None:
            return dict(SEM_LEDS)
        full = self.ledmap.get(out.pid, True)
        return {name: full[name] for name in SEM_SLOTS}

    def _compose(self, out: DeviceOut) -> list[LedConfig]:
        """Policy (SEM device only), then identify blinks over it, then dark for
        every id the app wrote before and no longer drives (expired blink, moved LED)."""
        want: dict[int, LedConfig] = {}
        if out.has_sem:
            for c in to_configs(self._leds, led_ids=self._sem_ids()):
                want[c.led_id] = c
        blinking: dict[int, set[int]] = {}
        for led_id, ch in out.identify:
            blinking.setdefault(led_id, set()).add(ch)
        for led_id, channels in blinking.items():
            want[led_id] = _blink(led_id, channels)
        out.touched |= want.keys()
        for led_id in sorted(out.touched - want.keys()):
            want[led_id] = bicolor(led_id, Bicolor.OFF)
        return list(want.values())

    def _hardware_leds(self, out: DeviceOut) -> list[dict]:
        ids = self.ledmap.get(out.pid, out.has_sem)
        rows = []
        for slot, led_id in ids.items():
            color, pattern, reason = NOT_DRIVEN
            pos = POSITION_OF_SLOT.get(slot, slot if slot in SEM_SLOTS else None)
            if out.has_sem and slot in SEM_SLOTS and pos in self._leds:
                led = self._leds[pos]
                color, pattern, reason = led.color, led.pattern, led.reason
            rows.append({"slot": slot, "label": slot_label(slot), "id": led_id, "color": color,
                         "pattern": pattern, "reason": reason,
                         "channel": slot_channel(slot),
                         "identifying": led_id is not None and (led_id, slot_channel(slot)) in out.identify})
        return rows

    def _publish_hardware(self) -> None:
        hardware = [{"key": o.key, "name": o.name, "has_sem": o.has_sem,
                     "driving": o.writer is not None, "error": o.error,
                     "leds": self._hardware_leds(o)} for o in self._outs.values()]
        if hardware != self._hw_published:
            self._hw_published = hardware
            self.hub.publish(hardware=hardware)

    # ---- identify / id map (called on the loop thread, from the status server) ----

    def _out_for(self, device_key) -> DeviceOut:
        for out in self._outs.values():
            if out.key == device_key:
                return out
        raise ValueError(f"unknown device {device_key!r}")

    def identify(self, device_key: str, led_id: int, seconds: float = IDENTIFY_SECONDS,
                 channel: int = 1) -> None:
        """Blink `led_id` on a device for `seconds`, then back to its policy state
        (or dark if the policy does not drive it). A newer call restarts the timer."""
        out = self._out_for(device_key)
        if not isinstance(led_id, int) or isinstance(led_id, bool) or not 0 <= led_id <= 255:
            raise ValueError(f"LED id must be 0..255, got {led_id!r}")
        if channel not in (1, 2):
            raise ValueError(f"channel must be 1 or 2, got {channel!r}")
        if self._closed:
            raise ValueError("shutting down")
        if out.writer is None:
            raise ValueError(f"device {device_key} is not open ({out.error or 'waiting for the next scan'})")
        out.identify[(led_id, channel)] = self._clock() + seconds
        self.refresh()

    def set_led_id(self, device_key: str, slot: str, led_id: int | None) -> None:
        out = self._out_for(device_key)
        if slot not in EVO_SLOTS and not (out.has_sem and slot in SEM_SLOTS):
            raise ValueError(f"device {device_key} has no LED slot {slot!r}")
        self.ledmap.set(out.pid, slot, led_id)      # validates the id
        self.refresh()       # recomposes: the old id goes dark, the new one takes over

    # ---- LED output ----

    async def on_devices(self, devices: list[ScannedDevice]) -> None:
        if self._closed:
            return
        chosen, reason = select_sem(devices, self._sem_pid)
        self._sem_base = {"pid": f"0x{chosen.info.pid:04X}" if chosen else None,
                          "reason": reason}
        await self._sync([d for d in devices if d.led_interface], chosen)

    async def set_device(self, scanned: ScannedDevice | None) -> None:
        """Drive `scanned` as the SEM device (None: nobody, and nothing else is open)."""
        await self._sync([scanned] if scanned is not None else [], scanned)

    async def _sync(self, led_devices: list[ScannedDevice], sem: ScannedDevice | None) -> None:
        """Make the open devices match the scan. Reopens only devices that are new
        or whose writer was dropped after a failure."""
        keys = device_keys(led_devices)
        wanted = {d.info.path for d in led_devices}
        for path in [p for p in self._outs if p not in wanted]:
            await self._close_out(self._outs.pop(path))
        self._sem_path = sem.info.path if sem is not None else None
        ordered: dict[bytes, DeviceOut] = {}
        for d, key in zip(led_devices, keys):
            out = self._outs.get(d.info.path) or DeviceOut(d.info.path, d.info.pid, key)
            out.pid, out.key, out.has_sem = d.info.pid, key, d.info.path == self._sem_path
            ordered[out.path] = out
        self._outs = ordered
        for out in ordered.values():
            if out.writer is None:
                await self._open_out(out)
        self._publish_sem()
        self.refresh()

    async def _open_out(self, out: DeviceOut) -> None:
        out.error = None
        try:
            dev = await asyncio.to_thread(self._open, out.path)
        except Exception as e:  # noqa: BLE001 - retried on the next scan
            log.warning("could not open LED device %s: %s", out.key, e)
            out.error = f"could not open device: {e}"
            return
        if self._closed or self._outs.get(out.path) is not out:   # shut down / vanished meanwhile
            with contextlib.suppress(Exception):
                await asyncio.to_thread(dev.close)
            return
        writer = self._writer_factory(dev)
        writer.reset()      # a fresh connection: resend every LED
        out.dev, out.writer = dev, writer
        self._push(out)

    async def _close_out(self, out: DeviceOut) -> None:
        dev, task = out.dev, out.task
        out.writer = out.dev = out.desired = None
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        if dev is not None:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(dev.close)

    @property
    def writer(self):
        """The SEM device's writer (None: not driving)."""
        out = self._sem_out()
        return out.writer if out else None

    def _push(self, out: DeviceOut) -> None:
        if out.writer is None or not out.configs:     # nothing to say: no write
            return
        out.desired = out.configs
        if out.task is None:
            out.task = asyncio.get_running_loop().create_task(self._write_loop(out))

    async def _write_loop(self, out: DeviceOut) -> None:
        """This device's only writer: always applies the latest desired configs."""
        try:
            while out.desired is not None:
                configs, out.desired = out.desired, None
                writer = out.writer
                if writer is None:
                    break
                try:
                    ok = await asyncio.to_thread(writer.apply, configs)
                except Exception:  # noqa: BLE001
                    log.exception("LED write to %s failed", out.key)
                    ok = False
                if not ok and out.writer is writer:
                    out.error = "LED write failed; reopening on the next scan"
                    await self._drop_writer(out)
        finally:
            out.task = None

    async def _drop_writer(self, out: DeviceOut) -> None:
        dev = out.dev
        out.writer = out.dev = out.desired = None
        self._publish_sem()
        self._publish_hardware()
        if dev is not None:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(dev.close)

    def _publish_sem(self) -> None:
        out = self._sem_out()
        self.hub.publish(sem={**self._sem_base, "error": out.error if out else None,
                              "driving": out is not None and out.writer is not None})
        self._publish_hardware()

    async def drain(self) -> None:
        """Wait for pending LED writes, if any (tests, shutdown)."""
        while True:
            tasks = [o.task for o in self._outs.values() if o.task is not None]
            if not tasks:
                return
            await asyncio.gather(*tasks, return_exceptions=True)

    async def shutdown(self) -> None:
        """Quit: stop the stream, turn every LED dark, release the devices.

        Dark means "app not running" (design doc §6.6); leaving the last state
        lit would show a frozen panel as if it were live. Every id the app wrote
        on any device goes dark, not only the SEM's. After this nothing relights
        the LEDs or reopens a device. Safe to call twice.
        """
        if self._closed:
            return
        self._closed = True
        await self._stop_client()
        await asyncio.gather(*self._learned_saves, return_exceptions=True)
        if self._recording is not None:
            await asyncio.to_thread(self._recording.close)
        dark = to_configs({pos: off("app stopped") for pos in POSITIONS}, led_ids=self._sem_ids())
        for out in self._outs.values():
            out.identify.clear()
            configs = dark if out.has_sem else []
            have = {c.led_id for c in configs}
            configs = configs + [bicolor(i, Bicolor.OFF) for i in sorted(out.touched - have)]
            out.configs = configs
            if configs:
                self._push(out)
        await self.drain()
        for out in list(self._outs.values()):
            await self._close_out(out)

    async def aclose(self) -> None:
        await self.shutdown()
