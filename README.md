# SC Flight Manager

[![Windows build](https://github.com/kaneda-fr/sc-flight-manager/actions/workflows/windows.yml/badge.svg?branch=main)](https://github.com/kaneda-fr/sc-flight-manager/actions/workflows/windows.yml)
[![Tests](https://github.com/kaneda-fr/sc-flight-manager/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/kaneda-fr/sc-flight-manager/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/kaneda-fr/sc-flight-manager?label=release)](https://github.com/kaneda-fr/sc-flight-manager/releases)
[![Downloads](https://img.shields.io/github/downloads/kaneda-fr/sc-flight-manager/total)](https://github.com/kaneda-fr/sc-flight-manager/releases)
[![Licence](https://img.shields.io/github/license/kaneda-fr/sc-flight-manager?label=licence)](LICENSE)

**A second instrument panel for your Star Citizen ship.** Live gauges, a hologram of your ship, hauling and trading
plans, and VKB lights that follow what the ship is doing, all driven by the game's own telemetry.

Free, open source, for Windows. [**Download the installer**](https://github.com/kaneda-fr/sc-flight-manager/releases/latest/download/SCFM-Setup.exe)
· [Zip, no install](https://github.com/kaneda-fr/sc-flight-manager/releases/latest/download/SCFM-windows.zip) · [All versions](https://github.com/kaneda-fr/sc-flight-manager/releases) · [What it does](#what-it-does) · [Setup](#setup-windows)

![The SCFM cockpit in quantum travel: hologram and gauges, flight data, a green ENGAGE key and the hauling plan](docs/images/cockpit.png)

*Demo mode, with invented data.*

*Works with Star Citizen 5.0. Some features still need testing in the game.*

## What it is for

SC Flight Manager adds one more instrument to your ship's cockpit. It is meant to look and behave like
a physical part of the ship: metal panels, gauges, guarded switches, warning lamps and small screens
that start up, go dark and come back with the ship's systems.

**It does not replace the game or its HUD.** The game already shows what you need to fly and fight, and
that immersion is worth keeping. This panel sits beside it and adds two things:

- **Another way to read the data.** Speed, altitude, vertical speed and G-force as curves over time,
  shields as a hologram of your ship, and fuel gauges that show what the next quantum leg will use.
- **Features the game does not offer.** A hauling plan with the order of the stops and what to load
  at each, trading help for commodities, and VKB LEDs that follow the state of the ship.

Three rules follow from that:

- **Realistic first.** If it would look out of place in a real cockpit, it does not belong here.
- **A few critical commands only.** Flying stays on the stick and throttle.
- **You stay the pilot.** The app sends a command to the game only when you press its button.

## What it does

### Fly

- **Your ship as a hologram.** More than 200 ship models, with the shield around them. The side that takes a hit flashes.
- **Real gauges.** Hull, hydrogen, quantum fuel and boost at a glance; speed, altitude, vertical speed and
  G-force drawn over time.
- **High-G warning.** The G-SAFE light turns amber when the protection is off, and blinks red when you then pull hard.
- **Guided landing.** Your speed against the path to follow, how fast to come down, a gear reminder and a PULL UP warning.
- **A caution panel that stays dark until something is wrong:** missile, hit, proximity, power, cooling, open doors,
  and the restricted area where your ship would be impounded. A missile warning blinks faster as it gets more serious.

### Travel

- **Quantum travel on its own screen:** destination, calibration, distance and time left, then a guarded key that lights up
  when the drive is ready.
- **Know before you go.** The fuel gauge blinks the part the jump will burn, or turns red if you cannot make it, and
  the time of the jump shows before you engage. Both are learned from your own flights.
- **Why the drive refuses to jump:** a blocked route or a failed start is named on the screen, and a detour is marked.
- **Your place in the hangar queue,** with the longest wait, when the station is busy.
- **A turnaround check when you land:** hull, fuel and countermeasures, each marked OK, recommended or needed.

### Haul

- **All your cargo contracts in one plan:** the order of the stops, what to load and unload at each, and a route that
  never puts more in the hold than it can take.
- **The hold at a glance,** coloured by destination.
- **Loading followed at the freight elevator,** and an estimate of the time left to finish the job.

### Trade

- **What to buy here and where to sell it,** worked out for your wallet, your free space and the box sizes on sale, with
  community prices from [UEX](https://uexcorp.space).
- **Trading loops** over several stops, updated as you fly them.
- **Contracts first:** a trade only uses the space your hauling leaves free.
- **Prices from your own pictures:** press Print Screen at a commodity terminal and the advice uses what it shows.

#### Price reader

In the SCFM window, under *Price reader*, press **Download and activate (31 MB)** once (or tick the box in the installer). At a
commodity terminal, press Print Screen; scroll and press again for the rest. SCFM reads the new pictures in the
game's `ScreenShots` folder on your PC and uses those prices for that terminal in the trade advice and the loops,
until UEX has a newer one or 7 days have passed. A doubtful price waits for you: press *Right*, type the right one,
or drop it. A picture whose rows were all read goes to the Recycle Bin; every other picture stays. Nothing is copied
or sent anywhere.

Text recognition models PP-OCRv6 by PaddlePaddle, converted by RapidAI, Apache-2.0.

### Keep track

- **Every mission in one list,** with its progress and the ones that share a stop with the mission you follow.
- **What the session earned,** by type of mission, with those completed, failed and abandoned, and what it cost: money spent, deaths.
  Blueprints received are counted too.
- **Reputation:** what each open mission gives when completed, and what the session gave by company and guild.
- **Server trouble at a glance:** a light tells a slow server from a problem on your side.
- **On foot too:** health, oxygen, food, water, temperature, jurisdiction and CrimeStat replace the ship's panels.

### Feel it on the stick

- **VKB lights that follow the ship.** Gear, shields, weapons, countermeasures and missile warnings on the SEM module,
  with one set of lights for combat and one for hauling. *Not confirmed on real hardware yet.*

### Built for a cockpit

- **Made for the Corsair Xeneon Edge** (2560×720 touch): plug it in and the cockpit opens on it, full screen. It also
  opens in a browser on the same PC.
- **Nothing to set up for each ship.** It recognises the one you sit in.
- **It never plays for you.** It reads the game's telemetry and log, never its memory, changes no game file, and sends a
  command only when you press its button.
- **Private.** No account, no advertising, no statistics. See [Privacy](#privacy).
- **Try it without the game:** `scfm --mock` flies a demo hauling run.

## Setup (Windows)

**Without Python:** the [releases page](https://github.com/kaneda-fr/sc-flight-manager/releases) offers two downloads:

- `SCFM-Setup.exe` installs for your account only, without administrator rights. A newer version replaces the old
  one; quit SCFM first. Uninstalling keeps your settings, trade journal and recordings unless you say otherwise.
- `SCFM-windows.zip` needs no installation: extract it and start `scfm.exe`. `scfm-console.exe` is the same app
  with its messages visible, for `--headless`, `--dev` and troubleshooting.

Neither is signed: SmartScreen warns the first time, and **Smart App Control, when it is on, blocks them**.

Builds of the latest changes are on the [Windows workflow](https://github.com/kaneda-fr/sc-flight-manager/actions/workflows/windows.yml)
page, for those signed in to GitHub.

**From the source:** install [uv](https://docs.astral.sh/uv/), then in this folder:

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
**Telemetry connection → Passphrase**, paste the game's passphrase and press **Connect**.
It is kept only for this app session. For headless startup, the optional environment
variable `SCFM_TELEMETRY_PASSPHRASE` supplies the same value. Game Telemetry Actions is
not needed. If the game regenerates the passphrase, the app re-reads the profile file and
reconnects by itself; a passphrase you typed in the app is never replaced automatically.

The cockpit's **Quantum travel** panel shows the current leg's destination, remaining distance/time,
spool/calibration progress and quantum fuel. These are game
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

Without the game (the default on macOS), the app plays synthetic telemetry:

```
uv run scfm --mock         # a hauling run, looping every 225 s
uv run scfm --mock trade   # a trading round trip, looping every 6.5 min
```

The trading one picks the best round trip between two Stanton stations at today's UEX prices, so it needs
the internet. The flight, the wallet and the Game.log lines are invented. At each stop, press **SOLD** then
**BOUGHT** when the key lights up; what you record stays in `<cache>/mock-trade/`.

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
them; highlights come from telemetry, never from the press. On Windows the window is then
fitted to the whole display (`scfm/ui/fill_screen.py`).

### Cargo and missions

The telemetry carries no cargo data: what is left to deliver comes from the tracked
contracts. Hold capacities (SCU per ship class) and ship sizes come from
[api.star-citizen.wiki](https://api.star-citizen.wiki), bundled in `scfm/data/ships.json`
(regenerate with `uv run python tools/build_ship_table.py`); you can override a ship's
capacity on screen (DETAILS). It is saved in `<cache>/cargo.json`. The mission type (bounty, cargo,
delivery, mining, salvage, rescue) is guessed from the contract's English text, since the
game does not send one; override it on screen (saved in `<cache>/missions.json`). The
stops list is a log of the objectives the HUD showed, not the contract's real route.

The SCFM window has a section for this screen: its backlight, and a switch for iCUE. iCUE shows either its widgets or
the desktop, and the cockpit needs the desktop. Type Ctrl+Shift+D once in iCUE (Xeneon Edge, Screen Setup, Switch
Display Mode) and turn the switch on: SCFM then leaves the widgets when the cockpit opens and brings them back when it
closes, except while the game is in front. Turned off, it never touches iCUE.

While the cockpit is open, the Windows taskbar is hidden on this screen only; it comes back when the cockpit closes.

## Session recordings and replay

While the game's telemetry is live, the app records the session to
`<cache>/recordings/<UTC yyyymmdd-hhmmss>.jsonl.gz` (cache is `%LOCALAPPDATA%\scfm` on Windows,
`~/.cache/scfm` elsewhere). Every frame and every Game.log line is kept. A file closes at 100 MB
(compressed) and the next opens; all recordings together stay under 5 GB (`--record-limit-gb`),
the oldest deleted first. Each file holds the game's telemetry schema, so it replays on a machine
without the game. Handles, ids, Windows user names and IP addresses are redacted; **names of other
players can still appear in free text** (chat, notifications).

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

## Dev mode (read the app from another machine)

On the gaming PC, tick *Dev mode* under *Troubleshooting* in the SCFM window (versions after 0.1.1).
It opens a read-only port (9242, `--dev-port`) on the home network; *Show token* gives the address
and the token to type on the other machine (several addresses: try them in order);
*Copy token* puts the token on the clipboard without showing it.
While it is on, the same section shows **performance**, now and the worst of the last 5 minutes: the
figures the game reports about itself (frame rate, processor and graphics time per frame, video memory,
ping, server), what SCFM uses (graphics card on Windows, processor by part), and how busy the computer
is. Close the cockpit for a minute and it also compares the frame rate with and without it.
It is off again each time SCFM starts; `--dev` starts with it on and prints the token. Windows may
ask to allow it through the firewall (private networks only). On the other machine, from this repo:

```
uv run python -m scfm.dev connect 192.168.1.20     # asks for the token once, saves it (0600)
uv run python -m scfm.dev connect 192.168.1.20 --token=TOKEN    # does not ask; stays in the shell history
uv run python -m scfm.dev info                     # also: snapshot, schema, actions, recordings
uv run python -m scfm.dev perf --limit 30          # performance, one sample every 2 s
uv run python -m scfm.dev recent --kind gamelog --grep Mission --limit 50
uv run python -m scfm.dev tail --kind frame --hz 1
uv run python -m scfm.dev pull 20261223-203000.jsonl.gz    # to ~/.cache/scfm/remote/
uv run python -m scfm.dev bases                    # the bases' layouts, from the game's files
uv run python -m scfm.dev files nyx1 --limit 50    # names of the game's files that hold this text
uv run python -m scfm.dev file 'Data\ObjectContainers\PU\system\nyx\nyx1.socpak'
uv run python -m scfm.dev screenshots              # pictures taken in the game, newest first
uv run python -m scfm.dev screenshot NAME          # one of them
```

`bases`, `files` and `file` read the game's own archive (`Data.p4k`) on the gaming PC and save into `remote/game/`.
Encrypted files are refused. The content belongs to Cloud Imperium: do not commit or share it.
`screenshots` covers only the game's `ScreenShots` folder; those pictures can show your player name.
No other file of the PC can be asked for.

Output is JSON lines. Kinds: `frame`, `gamelog`, `app`, `state`. The port only answers GET
requests with the token, from private or loopback addresses; it cannot press a key or change a
setting. It is **plain HTTP, not encrypted** (as Node's inspector): use it on a network you trust,
and leave dev mode off otherwise. To revoke the token, delete `dev-token` in the cache folder; a
restart makes a new one. The status page and cockpit show DEV while the port is open.

## Tests

```
uv run pytest
```

Everything except the HID calls and the tray/window runs on any OS. The hardware paths
are only checked on Windows with the sticks plugged in.

## Layout

Design and hardware facts: [the design document](docs/plans/2026-11-28-sc-flight-manager-design.md). Cockpit, feature by
feature: [the cockpit plan](docs/plans/2026-12-21-cockpit-plan.md).

```
scfm/schema/   find StarCitizen.exe, read its embedded telemetry schema, verify, diff
scfm/vkb/      VKB LED report encoder, device inventory, HID access
scfm/ui/       status server (JSON + SSE), status page, tray + window shell
scfm/dev/      dev mode: read-only debug port and its client
scfm/ocr/      the price reader: model files, text recognition, the terminal page
scfm/preflight.py, scfm/supervisor.py   launch checks and the 5 s re-check loop
tools/         discovery and schema-dump scripts
docs/plans/    design doc (source of truth for behaviour and hardware facts)
```

## Contributing

Read [AGENTS.md](AGENTS.md) first; it holds the project rules for people and coding agents.

## Code signing policy

**Releases are not signed today.** We plan to apply to the SignPath Foundation, which signs open-source projects for
free. If the project is accepted, this section will say: "Free code signing provided by
[SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org)".

- **What gets signed:** only the Windows files that GitHub Actions builds from this repository's source.
- **Roles:** [kaneda-fr](https://github.com/kaneda-fr) is the only author, reviewer and approver. Changes from anyone
  else are reviewed before they are merged, and each release is approved by hand before it is signed.

### Privacy

SCFM has no account, no advertising and no usage statistics. It never sends your player name, your wallet or your
recordings over the internet: settings, trade journal and recordings stay in `%LOCALAPPDATA%\scfm` on your PC.

It uses the internet for four things:

- **[UEX](https://uexcorp.space) (`api.uexcorp.uk`)**, a community service, for prices, places and distances. SCFM asks
  it by itself when you are at a trading station, have contracts to deliver or use the trading loop. UEX receives
  your IP address, as any website does, and the numbers of the in-game stations whose distance is needed.
  **To turn it off** (versions after 0.1.0), untick *Use UEX* under *Online data* in the SCFM window: it is never
  contacted again, and only trade prices, station services and the calculated cargo route are missing.
- **GitHub (`api.github.com`)**, to see whether a newer version of SCFM exists: when SCFM starts, and when you press
  *Check for updates*. GitHub receives your IP address, as any website does, and nothing about you or your game.
  SCFM downloads and installs nothing by itself. When a newer version exists you can open its download page, or
  (installed copy, versions after 0.1.9) press *Install*: SCFM downloads the installer from this project's GitHub
  releases, checks it against the checksum GitHub lists, closes, installs it and starts again.
  **To turn off the check at launch** (versions after 0.1.7), untick *Check when SCFM starts* under *Updates*.
- **GitHub (`github.com`)**, once, when you ask for the Price reader's files (31 MB, from this project's releases).
- **Microsoft**, only during installation and only when the WebView2 Runtime is missing: the installer downloads it.
  That component shows SCFM's windows and follows
  [Microsoft's privacy statement](https://privacy.microsoft.com/privacystatement).

[Dev mode](#dev-mode-read-the-app-from-another-machine) is off unless you turn it on, in the SCFM window
or with `--dev`. It then lets another machine on your private network read the app's data, with a token.

## Licence

[MIT](LICENSE) for this project's own code, drawings and 3D models. The libraries shipped in the Windows
download keep their own licences, included with it.

SC Flight Manager is an unofficial fan project, not affiliated with or endorsed by Cloud Imperium Games or VKB.
Star Citizen, its ship names and ship designs belong to their owners; this licence gives no rights to them.
