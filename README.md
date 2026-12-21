# SC Flight Manager

Star Citizen telemetry → VKB SEM LEDs, with job-aware controls.
Design: [docs/plans/2026-11-28-sc-flight-manager-design.md](docs/plans/2026-11-28-sc-flight-manager-design.md).

Status: **phase A + 5.0 PU compatibility.** Runtime schema checks, Combat/Hauling LED
policies, hardware discovery/mapping and a quantum travel display are implemented.
See the [5.0 review](docs/plans/2026-12-21-5.0-pu-review.md) for the contract and live checks.

## Setup (Windows)

Install [uv](https://docs.astral.sh/uv/), then in this folder:

```
uv sync
```

## Milestone 0 — run once with the sticks plugged in

Close VKBDevCfg first. Each command appends to `discovery.json`; send that file back.

```
uv run tools/discover_vkb.py list
uv run tools/discover_vkb.py leds    --path "<SEM device path from list>"
uv run tools/discover_vkb.py colors  --path "<same path>" --id <an id that lit a SEM LED>
uv run tools/discover_vkb.py buttons --path "<same path>"
```

If `leds` reports every write as rejected, retry it with `--checksum`.

## Schema check (game installed; it need not be running if you pass the path)

```
uv run tools/dump_schema.py "C:/Program Files/Roberts Space Industries/StarCitizen/LIVE/Bin64/StarCitizen.exe"
```

## The app

```
uv run scfm              # tray + window
uv run scfm --minimized  # tray only
uv run scfm --headless   # status page only, any OS
```

If Windows answers `uv trampoline failed to spawn Python child process ... (os error 4551)`,
Smart App Control is blocking the unsigned `scfm.exe` launcher. Use
`uv run python -m scfm` instead; it takes the same options.

Stop it with **Ctrl-C** in the terminal, **Quit** in the tray menu, or by closing the
terminal. Closing the window only hides it. On the way out the SEM LEDs are turned off,
so a lit panel always means the app is running.

The status page shows every LED of every VKB device (each EVO's grip and base LEDs, plus
the SEM's eight), the telemetry link (down / waiting / live / passphrase required), the SEM chosen for output,
and the page selector (Combat, Hauling; Salvage and Mining are not built yet).

**Telemetry passphrase.** The app reads it automatically from the game profile, `<channel>\USER\Client\0\Profiles\default\attributes.xml` (`GameTelemetryPassphrase`, the same place CIG's StarDeck plugin uses). Enable telemetry in game (Options > Comms, FOIP, VR & Head Tracking) or with `server.game.telemetry.enabled=1` in `user.cfg`. Otherwise paste the passphrase in the app, or set `SCFM_TELEMETRY_PASSPHRASE`. Precedence: entry in the app, then the environment variable, then the profile file. The status page shows only the source, never the value.

For **5.0 PU**, enable **Game Telemetry** in the game's Comms settings. In the app, open
**Telemetry connection · passphrase**, paste the game's passphrase and press **Connect**.
It is kept only for this app session. For headless startup, the optional environment
variable `SCFM_TELEMETRY_PASSPHRASE` supplies the same value. Game Telemetry Actions is
not needed. If the game regenerates the passphrase, the app re-reads the profile file and
reconnects by itself; a passphrase you typed in the app is never replaced automatically.

The **Quantum travel** card shows the current leg's destination, remaining distance/time,
estimated local arrival, spool/calibration progress and quantum fuel. These are game
readings, not a route planner. Missing values show “—”; incompatible fields show
“Unsupported”. Travel estimates clear on interruption, seat exit or stale/disconnected
telemetry. Present zero fuel means empty; an absent fuel field means unavailable.
Older schemas still drive compatible LED rules, but their incompatible quantum fields
are disabled independently.

Click an LED and it blinks on the hardware for a few seconds, then returns to its state.
If the wrong LED blinked, type the right id, press Blink until the right one does, then
Save id (Clear leaves a slot unassigned). Ids are stored per PID in `led_map.json` in the
cache directory (`--cache`).

Options:

```
--exe PATH         use this StarCitizen.exe instead of the running one
--sem-pid 0x2204   drive this PID's LEDs. Without it the SEM is the one LED-capable
                   VKB device that is not a bare EVO; if there are none or several,
                   no LEDs are driven and the status page says why
--record PATH      also write every telemetry frame to PATH (JSONL, by field name)
--replay PATH      replay a recording instead of connecting to the game, looping, in
                   real time. Needs --exe for the schema: develop without the game
```

`POST /api/page {"page": "hauling"}` (JSON only, loopback Origin only) switches the page.

## Game actions

The cockpit can press a fixed set of in-game actions through the game's own telemetry API
(`TriggerGameAction`). Requirements and rules:

- Enable `server.game.telemetry.trigger.actions.enabled=1` in `user.cfg`.
- The app sends an action **only when you press its button** (CIG terms). Never from
  telemetry, a timer or a macro. Each press is one tap, no hold; the same action is
  limited to once per 250 ms.
- Only an allowlist is ever sent, and only the actions the game lists right now (asked after
  each connect and passphrase change); the rest stay disabled. Self destruct, eject and
  emergency exit are not in it. If the game's schema lacks the RPCs, actions are
  Unsupported and telemetry is unaffected.
- `POST /api/action {"action": "v_lights"}` (JSON only, loopback Origin only) answers
  `{"result": ...}`: `ok`, `unknown_action`, `map_inactive`, `rate_limited`, `failed`,
  `hold_not_allowed`, `filtered`, `auth_required`, `unavailable`, `unsupported`.
  400 for a name outside the allowlist, 409 when the game does not list it.

What the cockpit can trigger: master mode (`v_master_mode_set_nav`, `v_master_mode_set_scm`);
operator modes (`v_set_flight_mode`, `v_set_guns_mode`, `v_set_quantum_mode`,
`v_set_scan_mode`, `v_set_mining_mode`, `v_set_salvage_mode`, `v_set_refuel_mode`); quantum
drive (`v_toggle_qdrive_engagement`); power (`v_power_toggle`, `v_power_toggle_shields`,
`v_power_toggle_thrusters`, `v_power_toggle_weapons`); flight (`v_toggle_landing_system`,
`v_vtol_toggle`, `v_lights`, `toggle_flashlight`, `v_ifcs_vector_decoupling_toggle`,
`v_ifcs_throttle_swap_mode`, `v_ifcs_speed_limiter_toggle`, `v_flightready`); comms
(`v_atc_request`, `v_toggle_docking_request`, `v_target_hail`).

## Cockpit screen (Xeneon Edge)

Plug in the Corsair Xeneon Edge and the cockpit opens on it: a frameless window on the
detected display (2560×720), live over the same status stream, touch targets of 48 px or
more. There are no flags and no manual display choice; detection only. If no Xeneon Edge is
found, no cockpit window opens (a log line says so) and the tray item "Open cockpit" is
hidden. Close the window and use "Open cockpit" in the tray to bring it back. The page is
also at `http://127.0.0.1:<port>/cockpit` in any browser (the port is printed with
`--headless`).

Buttons send the game actions listed above, only when pressed, and only when the game lists
them; highlights come from telemetry, never from the press. The pywebview window placement
is untested off Windows.

### Cargo and missions

The telemetry carries no cargo data, so the hold is a manual log: tap load/unload on the
cockpit screen. Hold capacities (SCU per ship class) come from
[api.star-citizen.wiki](https://api.star-citizen.wiki), bundled in `scfm/data/ships.json`
(regenerate with `uv run python tools/build_ship_table.py`); you can override a ship's
capacity on screen. Both are saved in `<cache>/cargo.json`. The mission type (bounty, cargo,
delivery, mining, salvage, rescue) is guessed from the contract's English text, since the
game does not send one; override it on screen (saved in `<cache>/missions.json`). The
stops list is a log of the objectives the HUD showed, not the contract's real route.

## Session recordings and replay

While the game's telemetry is live, the app records the session to
`<cache>/recordings/<UTC yyyymmdd-hhmmss>.jsonl.gz` (cache is `%LOCALAPPDATA%\scfm` on Windows,
`~/.cache/scfm` elsewhere). One file per live session, the 10 newest kept, each capped at 200 MB.
A file holds the frames, the mission-related Game.log lines (player names and ids redacted) and the
game's telemetry schema, so it replays on a machine without the game:

```
uv run scfm --replay path/to/20261221-203000.jsonl.gz            # no game, no --exe
uv run scfm --replay rec.jsonl.gz --replay-speed 4 --headless    # 4x, status page only
uv run scfm --no-record                                          # do not record
uv run scfm --record my-session.jsonl.gz                         # record to this path
```

Replay loops, and the mission tracker starts over on each loop. Nothing is recorded while replaying.
Older recordings without the embedded schema (version 1) still need `--exe`.

Recordings contain the game's telemetry schema and your session data. They are git-ignored
(`recordings/`, `*.jsonl.gz`); do not commit them or share them publicly.

## Tests

```
uv run pytest
```

Everything except the HID calls and the tray/window runs on any OS. The hardware paths
are only checked on Windows with the sticks plugged in.

## Layout

```
scfm/schema/   find StarCitizen.exe, read its embedded telemetry schema, verify, diff
scfm/vkb/      VKB LED report encoder, device inventory, HID access
scfm/ui/       status server (JSON + SSE), status page, tray + window shell
scfm/preflight.py, scfm/supervisor.py   launch checks and the 5 s re-check loop
tools/         discovery and schema-dump scripts
docs/plans/    design doc (source of truth for behaviour and hardware facts)
```

## Contributing

Read [AGENTS.md](AGENTS.md) first; it holds the project rules for people and coding agents.
