# Cockpit screen (Xeneon Edge) — implementation plan

Date 2026-12-21. Target: Star Citizen 5.0 PU, official CIG telemetry contract. Mockup:
<https://claude.ai/artifact/UyuMStJJoq4doqRHY97Wp9> (2560×720, touch, English UI).

Built without a live game test: every new field goes through `requirements.py`, degrades to
Unsupported/Unknown, and is covered by descriptor-built fixtures. Windows and live-game
behaviour stay unverified until the user runs it.

Field reference: the official SDK (`cig-oss/starcitizen-sdk`, `api.proto`, `types.proto`).
Its licence forbids vendoring: read it, never copy it into the repo; fixtures build
descriptors in code.

## WP1 — 5.0 state

Extend `requirements.py`, `translate.py`, `ShipState` (or a sibling `PilotState` for actor
data) with tri-state fields. Every read listed in requirements; absent optional → Unknown;
incompatible → Unsupported.

| Group | Fields |
|---|---|
| Vehicle identity | `VehicleState.name`, `manufacturer`, `class_name`, `type` |
| Status | `shields.level`, `shields.faces[]`, `health`, `master_mode.mode`, `master_mode.spooled`, `lights_enabled` |
| Flight state | `vtol` (gear, transformation exist) |
| Flight settings | `flight.settings`: `ifcs_coupled`, `ifcs_cruise_mode`, `ifcs_speed_limiter`, `ifcs_esp`, `g_safe`, `proximity_assist` (`Availability{enabled, active}`) |
| Instruments | `speed`, `altitude` (optional), `vertical_speed_indicator`, `heading`, `g_meter`, `boost` (engaged, reserves, critical) |
| Power | all `VehiclePowerState` bools |
| Annunciators | all ten |
| Actor | `player_name`, `crime_stat`, `operator_mode`, `location.hierarchy[]`, `location.armistice_zone`, `jurisdiction`, `tracked_contract` (title, current objective, completed/total; details only sent when `revision` changes → cache by revision, clear when the contract disappears) |
| Quantum progress | derived, not read: `1 − remaining / remaining at the first TRAVELING frame of this jump`; reset when the state leaves TRAVELING or the destination changes; Unknown when either distance is missing |

The cockpit status (one JSON object, like `quantum_status`) is published on the hub and is
null-filled when the link is not live.

## WP2 — game actions

`TriggerGameAction` and `ListTriggerableActions`, unary, same channel target and Bearer
passphrase. Rules (CIG licence + AGENTS.md):

- An action is only sent because the user pressed a button. Never from telemetry, timers or
  macros chained by the app.
- Server allowlist of action names used by the cockpit; anything else is refused (400).
- `POST /api/action {"action": name}` behind the existing CSRF/Host/JSON guard.
- Availability: list actions after each (re)connect; buttons for actions the game did not
  list are disabled. Status codes surfaced to the UI (OK, UNKNOWN_ACTION, MAP_INACTIVE,
  RATE_LIMITED, FAILED, HOLD_NOT_ALLOWED, FILTERED, auth).
- `RpcReq` requirements for both RPCs; missing RPC → actions Unsupported, telemetry unaffected.
- `v_self_destruct` and eject are never in the allowlist.

Allowlist: master mode (`v_master_mode_set_nav`, `v_master_mode_set_scm`); operator modes
(`v_set_flight_mode`, `v_set_guns_mode`, `v_set_quantum_mode`, `v_set_scan_mode`,
`v_set_mining_mode`, `v_set_salvage_mode`, `v_set_refuel_mode`); quantum
(`v_toggle_qdrive_engagement`); power (`v_power_toggle`, `v_power_toggle_shields`,
`v_power_toggle_thrusters`, `v_power_toggle_weapons`); flight (`v_toggle_landing_system`,
`v_vtol_toggle`, `v_lights`, `toggle_flashlight`, `v_ifcs_vector_decoupling_toggle`,
`v_ifcs_throttle_swap_mode`, `v_ifcs_speed_limiter_toggle`, `v_flightready`); comms
(`v_atc_request`, `v_toggle_docking_request`, `v_target_hail`). Exact names are checked against
the runtime list, never assumed.

## WP3 — cockpit screen

- `GET /cockpit`: static page, 2560×720 fixed design that scales to the window, English,
  dark HUD (mockup tokens), touch targets ≥ 48 px, live via the existing SSE stream.
- Panels: Ship (master mode, operator mode, shields by face, hull/H2/QT gauges), Power
  (system on/off from `VehiclePowerState`, toggles via actions — telemetry has no power
  pips, so the mockup's pip allocation is dropped), Flight (speed, altitude, radar alt,
  vertical speed, G, boost, heading tape) and Quantum (state, spool, calibration,
  destination, progress bar, remaining distance, ETA, fuel, engage button), Cautions (ten
  annunciators), Pilot/Page/Controls/SEM (identity, location, contract, job page, gear, VTOL,
  lights, lamp, decouple, cruise, speed limiter, SEM LED mirror).
- Unknown shows "—", Unsupported shows a muted "n/a"; nothing invented.
- Shell: when the Xeneon Edge is detected (WP4), a second frameless pywebview window opens
  on `/cockpit` at its position and size. Auto-detection only: no flag, no manual display
  choice. Not detected: no cockpit window; the tray item "Open cockpit" appears only when a
  Xeneon is detected. Untestable here; say so.

## WP4 — Xeneon Edge detection

Detect the Corsair Xeneon Edge automatically and show it in the app's hardware panel next
to the VKB devices.

- Display: enumerate monitors off the event loop (Windows: `EnumDisplayMonitors` /
  `GetMonitorInfo` for geometry, `EnumDisplayDevices` for the monitor name; macOS, for
  development use: CoreGraphics `CGGetActiveDisplayList` / `CGDisplayBounds`, geometry match
  only; other OSes: none).
  Match by monitor name containing "XENEON EDGE", else by a 2560×720 (or 720×2560 rotated)
  32:9 display. Report name, resolution, position, primary flag, match reason.
- Touch: the panel is also a USB HID touch device; list Corsair (VID `0x1B1C`) HID entries
  whose product string contains "XENEON EDGE" through the existing HID enumeration, to show
  "touch: connected".
- Inventory published on the hub with the VKB devices; re-scanned with the existing device
  scan. The hardware panel shows a Xeneon card (display + touch state).
- The cockpit window opens automatically on the detected Xeneon; nothing opens otherwise.
- The enumeration functions are injected so tests use fakes; the ctypes calls are untested
  here.

## WP5 — on foot, mission and cargo state

The 5.0 telemetry identifies the ship (`VehicleState.name`, `class_name`, `manufacturer`,
`type`) but carries no cargo data: no hold capacity, no SCU aboard, no list of stops.
Contracts give a title, giver, deadline, the current objective as HUD text, and a
done/total count. So:

- **On foot / seated.** Read `ActorState.locomotion`, `crew_role`, `seat_name`,
  `uec_balance`, all of `ActorVitals` and `ActorEnvironment` (new requirement group
  `ACTOR`). `cockpit_status` adds `values.view`: `"ship"` when locomotion is SEATED,
  `"on_foot"` when ON_FOOT or EVA; when locomotion is unknown, `"ship"` if a vehicle name is
  known, else `"on_foot"`.
- **Mission.** Also read `ContractDetails.contract_id`, `giver_name`, `ends_at_unix_ms`.
  `StateStore` keeps the objectives seen for the tracked contract as **stops**: when the
  objective text changes, the previous one is marked done. Texts that differ only in their
  digits ("Deliver 2/5…" → "Deliver 3/5…") are the same stop, shown with the latest text.
  At most 20 stops; the list resets when another contract is tracked or tracking stops.
  This is a log of what the HUD showed, not the contract's real route.
- **Cargo.** Capacity comes from a bundled table `scfm/data/ships.json`
  (`class_name → SCU`), generated by `tools/build_ship_table.py` from
  api.star-citizen.wiki (credited in the README), and a per-ship user override. The SCU
  aboard is a manual log: the pilot taps load/unload on the touchscreen. Both are saved per
  class name in `<cache>/cargo.json` (read and written off the event loop). Hub key `cargo`:
  `{class_name, ship_name, capacity_scu, capacity_source: "override"|"table"|null,
  loaded_scu, over_capacity, log: [{at, delta, loaded_scu, where}] (last 10), hull}`; it follows
  the last ship the player was in (`hull`: see WP15). `POST /api/cargo` (same JSON/CSRF guard as the other
  POSTs) takes `{op: "load"|"unload"|"set_loaded"|"set_capacity"|"clear_capacity", scu}`;
  `scu` is finite, 0–100000; loaded never goes below 0; 409 when no ship is known yet.

*Superseded by WP14: the cockpit no longer logs load/unload. The capacity table and override
remain.*

## WP6 — V2 sci-fi cockpit screen

Port the V2 mockup (Claude Design board "V2 · Sci-fi cockpit") into
`scfm/ui/static/cockpit.html`: chamfered MFD panels with corner brackets, grid and scanline
overlay, radar shield ring, segmented gauges, quantum arc trajectory, backlit caution
tiles; reduced motion stops the animations. No external fonts or CDN: system font stacks.

- **Ship view** (seated): MFD-01 Ship, MFD-02 Power, MFD-03 Flight + Quantum, MFD-04
  Cautions + controls, MFD-05 Mission & Cargo (contract title, giver, deadline countdown,
  current objective, stops, done/total; hold bar loaded/capacity with load/unload buttons
  and capacity edit).
  *(Load/unload superseded by WP14.)*
- **On-foot view**: MFD-01 Vitals (health, oxygen, body temperature, heart rate, hunger,
  thirst, intoxication), MFD-02 Environment (outside temperature, radiation, breathable
  air, gravity, pressure), MFD-03 Identity & location (player, location, jurisdiction,
  armistice, CrimeStat, UEC), MFD-04 Mission, MFD-05 Cargo of the last ship.
- The view follows `values.view`. A SHIP / ON FOOT tab lets the pilot peek at the other
  view; it returns to the automatic view after 20 s or when `values.view` changes.

### WP5/WP6 addendum — mission type

The telemetry has no contract type. By the user's choice the type is **guessed from the
contract text**, with a manual override; this is a UI hint, not a telemetry field, so the
"degrade, don't remap" rule for schema fields is not involved.

- `scfm/mission.py`: `classify(title, objective) -> type | None`, case-insensitive keyword
  match on the title first, then the objective. Types and keywords (English titles only;
  other game languages fall to `None` → "other"):
  `bounty` (bounty, eliminate, kill, assassinat, neutraliz, wanted), `cargo` (haul, cargo,
  freight, transport, supply run), `delivery` (deliver, courier, package, parcel),
  `mining` (mining, mine, ore, extract), `salvage` (salvage, wreck, derelict, scrap),
  `rescue` (rescue, recover, retriev, search and), else `other`.
- Override per contract (key: `contract_id`, else the title) saved in
  `<cache>/missions.json`, off the event loop. `POST /api/mission`
  `{type: <one of the types> | null}` sets or clears the override for the tracked contract;
  409 when none is tracked.
- The contract value gains `type` and `type_source: "override" | "title" | "default"`.
- Screen: MFD-05 (ship) / MFD-04 (on foot) picks its layout from `type`:
  cargo → stops + hold bar + load/unload; delivery → stops list; bounty → target
  (objective), countdown, CrimeStat/armistice, hull and shields summary; mining / salvage →
  objective + hold bar; rescue / other → generic (objective, stops, countdown). A type chip
  in the panel header opens a picker (the six types + "Auto") to override.

### WP5/WP6 addendum — SCU from the objective text

Hauling objectives carry their SCU in the HUD text: "Deliver 0/46 SCU of <goods> to <place>"
and "Collect 12/46 SCU of <goods> from <place>" (format seen in CIG's telemetry viewer, which
also treats digits as "any number", and in community tools). `mission.scu_progress` reads
`{done, total, action, commodity, place}` from a stop's text (commas allowed, English only,
None otherwise). 4.x/5.0 contracts read differently, see WP13. Each stop with a count gains `scu`; the contract gains `scu: {deliver, collect}` summed
over its stops (each `{done, total}` or null), or null when no stop counts SCU. The screen
shows SCU delivered / total with a bar, SCU collected, and the SCU of each stop. The stop's words keep
their total only ("Deliver 146 SCU of Waste to Area18", user, 2026-12-30): what is done is at the end of the line.

Not used yet: `Game.log` holds the real mission type as a tag
(`Missions.MissionType.<Type>`, any game language) and every objective of a mission. A
reader for it would replace the title guess; it is a separate source from telemetry.

## WP7 — mission tracker from Game.log (all accepted contracts, real time)

Telemetry only carries the one tracked contract. The game also writes every accepted
contract to `<channel>/Game.log` (channel = `channel_root(exe)`, the folder above `Bin64`)
as it happens. Format facts below come from public MIT-licensed hauling trackers
(verdantnebula/sc-tracker, thilafa/BCA, T3SoD/NexusApp) and citizen-telemetry; our code
and test fixtures are our own. The log is not telemetry: no `requirements.py` entries; a
line that no longer matches is ignored, never guessed.

**Lines used** (one per line, `<ISO time> [Notice] <Tag> …`):

| Event | Tag / text | Fields |
|---|---|---|
| accepted | `<SHUDEvent_OnNotification> Added notification "Contract Accepted:  <title>: " … MissionId: [<id>]` | title, mission id, time |
| marker | `<CLocalMissionPhaseMarker::CreateMarker> … missionId [<id>], generator name [<gen>], contract [<contract>], contractDefinitionId[<def>], objectiveId [<obj>]` | giver from `<gen>` (`Covalex_Hauling` → "Covalex"), kind from `<contract>` (`HaulCargo_`/`*_Hauling` → cargo), objective ids (`pickup_<uuid>_<n>` / `dropoff_<uuid>_<n>`) |
| comms tags | `SendCommsNotification <tags> - … - Mission: [<id>]` | `Missions.MissionType.<Type>` when present; `Generic` says nothing, and real 5.0 Covalex hauls carry it: the generator tells |
| leg | `Added notification "New Objective: Deliver <done>/<total> SCU of <commodity> to <place>: " … MissionId: [<id>], ObjectiveId: [<obj>]` | delivery leg; a later notice with the same objective id updates `done` (partial delivery) |
| collect | `Added notification "New Objective: Collect <commodity> from <place>.: " …` | pickup leg with no count (4.x/5.0, see WP13) |
| leg text update | `<CMissionLogEntry::UpdateActiveObjective> … id=<obj>, … [Text=<text>]` | same parse when the text is a `Deliver …/… SCU` line |
| objective state | `<ObjectiveUpserted>` / `<ObjectiveComplete> … mission_id <id> - objective_id <obj> - state MISSION_OBJECTIVE_STATE_<STATE>` | COMPLETED marks the leg done (`done = total` for a dropoff) |
| end | `<EndMission> … MissionId[<id>] … CompletionType[<Complete/Abandon/Fail…>]` or `<MissionEnded> … mission_state MISSION_STATE_<STATE>` | status |
| reward | `Added notification "Awarded <n> aUEC: "` | attributed to the mission that ended last, within 5 s |

Pickups do not carry SCU in the log; a pickup leg is listed with its state only.
**Privacy:** the log holds the player's handle and ids (`Player[…] PlayerId[…]`); never
parse, store or publish them.

**Reading.** `scfm/gamelog/` — `parse_line(line) -> Event | None` (pure), `Tracker`
(pure, events → missions), `LogTail` (blocking file reads behind `asyncio.to_thread`).
On start (and when the exe/channel changes) read the current `Game.log` from the start to
rebuild this session, then poll every 1 s from the last offset; a smaller file means the
game restarted: reset the tracker and read from 0. Partial last line kept until complete.
Missing file → `status: "not_found"`. `logbackups/` is not read.

**Hub key `missions`:**
```
{ "status": "ok" | "not_found" | "unreadable" | "no_game",
  "active": [ { "id", "title", "giver", "kind", "contract", "accepted_at", "size", "rank",
                "legs": [ { "id", "action": "pickup"|"dropoff", "commodity", "place",
                            "scu_done", "scu_total", "done": bool,
                            "loads"?, "from_pickup"?, "commodity_inferred"? } ],   # see WP13
                "scu_total", "scu_done", "scu_remaining" } ],          # dropoff legs only
  "ended": [ { "id", "title", "giver", "status": "complete"|"abandoned"|"failed",
               "ended_at", "reward_auec" } ],                          # last 10, newest first
  "totals": { "contracts": n, "scu_total", "scu_done", "scu_remaining", "earned_auec" },
  "by_dropoff": [ { "place", "scu", "items": [ { "commodity", "scu", "missions": n } ] } ],
  "capacity": { "class_name", "ship_name", "capacity_scu", "free_scu", "over": bool } | null }
```
`by_dropoff` groups remaining SCU (undelivered dropoff legs) by place, largest first.
`capacity` uses the cargo book's current ship and capacity (WP5): `free_scu = capacity −
scu_remaining` of active contracts (what you still have to carry), `over` when negative;
null when no ship or no capacity is known. Recomputed when missions or the ship change.

**Screen.** A third tab **HAUL** next to SHIP / ON FOOT (manual, no auto switch):
MFD-01 capacity (big free SCU, contracted remaining vs capacity bar, over-capacity
warning, contracts count), MFD-02+03 active contracts (title, giver, legs with
commodity · place · done/total SCU, ✓ when done), MFD-04 by drop-off (place → commodity
SCU, "unload here"), MFD-05 session (ended contracts with status and reward, aUEC
earned). The ship view's cargo block adds one line: "Contracts: X SCU to deliver · Y free".
*(Superseded by WP14: that block and its line are gone.)*
Log status `not_found` shows "Game.log not found" on the HAUL view.

### WP7 addendum — stacked capacity bar, per-delivery view, quantum destination

- **Capacity bar.** The HAUL capacity panel shows the hold as one bar of `capacity_scu`,
  stacked with one segment per undelivered dropoff leg (width = remaining SCU), colored
  by contract (a fixed palette indexed by the contract's position in `active`), the rest
  empty; over capacity, the overflow is drawn past the end in red. Under the bar, a
  legend: one text line per segment `■ <destination> · <commodity> · <n> SCU`, grouped by
  contract color. Each leg in the payload carries `color` (palette index, same for every
  leg of a contract) so every view uses the same color for a contract.
- **Per delivery (multi-stop).** Each dropoff leg is shown as its own item with its own
  share of the hold (`share` = remaining SCU / capacity, null without capacity), so the
  pilot sees what each stop frees. Tapping a leg (in the bar legend, the contract list or
  the drop-off list) selects it: that leg is highlighted in every HAUL panel and the
  bar; tapping again clears. Selection is screen-only state.
- **Quantum destination.** While the quantum drive is ALIGNING or TRAVELING the telemetry
  gives the destination name. The backend adds `missions.destination`:
  `{ "name", "scu", "items": [ { "mission_id", "title", "color", "commodity", "scu" } ] }`
  for undelivered dropoff legs whose place matches the destination, or null. Matching is
  by name only (case and punctuation ignored, equal or one contains the other): the log
  gives no planet/moon for a place, so a destination that is a planet will not match the
  stations on it. The last destination is kept for 15 minutes after the drive leaves
  TRAVELING (arrival), or until another one is set. The screen shows it as a highlighted
  "DELIVER AT <name>" card at the top of the drop-off panel, and in the ship view's quantum
  block as one line ("Unload here: 54 SCU · 2 contracts").

### WP7 addendum — reset and re-track

- `POST /api/missions/reset` (same JSON/CSRF guard; body `{}`) clears the tracker: active
  and ended contracts, totals, destination, leg selection. Reading continues from the
  current end of `Game.log`; earlier lines are not replayed (also not after the next
  1 s poll). The HAUL view has a RESET button with a confirm step (tap, then CONFIRM
  within 5 s).
- Re-adding after a reset: tracking a contract in game brings it back. Two sources:
  any later log line carrying its mission id (marker, objective, state) recreates the
  contract, and the telemetry's tracked contract fills the gap — its `contract_id`
  is the log's `contractDefinitionId`, so a tracked contract with no matching mission
  is added as `{title, giver, source: "telemetry"}` with one dropoff leg parsed from its
  current objective (`scu_progress`). When the log later gives the same contract, the
  log data wins and the telemetry entry is merged into it (same definition id).
- Every active contract carries `source: "log" | "telemetry"`.

## WP8 — session recordings for replay

`--record PATH` / `--replay PATH` exist but recording is manual, writes on the event loop,
and replay needs `--exe` for the schema, so a recording cannot be replayed on a machine
without the game (the Mac used for design work). Game.log events are not recorded.

- **Always on.** While telemetry is live the app records to
  `<cache>/recordings/<UTC yyyymmdd-hhmmss>.jsonl.gz`, one file per live session. The
  last 10 files are kept; a file stops growing at 200 MB. `--no-record` turns it off;
  `--record PATH` still forces one path. Writes go through a queue to a writer thread;
  the event loop never touches the file.
- **Self-contained.** First line: `{"format": "scfm-recording", "version": 2,
  "started_at", "schema": <base64 FileDescriptorSet of the loaded pool>}`. Then
  `{"t", "frame"}` lines (by field name, as today) and `{"t", "gamelog": "<line>"}` lines
  for every Game.log line the tracker reads, with `Player[…]` and `PlayerId[…]` replaced
  by `Player[-]` / `PlayerId[-]`. The schema stays in the user's local file; recordings are
  never committed (`.gitignore`), per the no-game-data rule.
- **Replay anywhere.** `scfm --replay PATH` (plain or `.gz`) builds the pool from the
  header schema, so no `--exe` and no game are needed; version-1 files (no header) still
  need `--exe`. Frames feed the core as live frames; gamelog lines feed the mission
  tracker instead of tailing a file. `--replay-speed X` (default 1), looping as today; on
  each loop the tracker resets. The whole UI (status page, cockpit, HAUL) runs from
  the replay with today's code, so a new design sees new payloads from old sessions.
- Status page: a "Recording" row (file name, size, or "off").

## WP9 — HAUL tab redesign (readability)

Review of WP7 on screen: text of 12–13 px is too small for a 14.5" panel read in flight,
every value has the same weight, the contract columns are half empty while the capacity
panel overflows, BY DROP-OFF repeats the DESTINATIONS mode, and DESTINATIONS hides
destinations that would fit. New layout, three zones instead of five equal panels:

- **Type scale:** body ≥ 16 px, values ≥ 22 px, one hero figure per zone (56–72 px).
  Touch rows ≥ 56 px (legs, destination lines, materials). Contract color = 6 px edge +
  dot, never text color alone.
- **Zone A — HOLD (left, ~560 px).** Tabs on top. Hero: FREE SCU (red "OVER BY n" when
  over). One 56 px bar: capacity, stacked by contract color, overflow striped red past a
  capacity marker. Under it a single line `USED n · CAP m SCU · SHIP name`. Then a
  compact SESSION block: aUEC earned (22 px) and the last 3 ended contracts (one line
  each, status glyph + reward). RESET at the bottom with its confirm step.
- **Zone B — CONTRACTS (center, two columns, ~1300 px).** Cards: title 20 px, giver · kind
  16 px, "n SCU left" 22 px right-aligned; legs as 56 px rows `▸ material · place` with
  `done/total` and share. Cards flow top-to-bottom, left then right; "+N more" only when
  truly out of room. "via telemetry" tag kept.
- **Zone C — DESTINATIONS (right, ~620 px).** Replaces both the DESTINATIONS mode and BY
  DROP-OFF. Top: the DELIVER AT card when a quantum destination matches (green, place
  24 px, SCU hero). Then one section per destination, largest first: `place · n SCU ·
  x%` (20 px) with a thin share bar, and one 56 px line per material with its contract
  dots and ×N. "+N more destinations" computed from the space actually left.
- The CONTRACTS / DESTINATIONS toggle and its localStorage key go away.
- Selection works as before: tapping a leg, a material line or a bar segment highlights
  the same legs in every zone.

## WP10 — HAUL as one panel, station-centric

User review (2026-12-21): the full-screen HAUL tab takes too much space. HAUL is **one
section**: the 5th panel of the SHIP view (in place of MISSION & CARGO when at least one
cargo contract is active; otherwise the mission panel as today) and of the ON FOOT view (in
place of "Cargo · last ship"). The four flight panels stay unchanged. The HAUL tab goes
away; the WP9 three-zone page becomes a DETAILS overlay (contracts, session, RESET, manual
cargo log) opened from the panel, closed by a tap or after 30 s.

*(The manual cargo log in that overlay is superseded by WP14.)*

**What the pilot needs** (accept → load → fly → unload): free hold space; the station he is
going to and what he loads / unloads there; the other stations with their load / unload
totals. Everything else is behind DETAILS.

**Panel (≈600 px wide, 720 high):**
```
HAUL                                   3 contracts   [DETAILS]
FREE 26                      70 / 96   ← hold, no "SCU" anywhere
[■■■■■■■■■■■■■■■■■■■■■■░░░░░░░░]       ← stacked by contract color
┌ ⌖ Area18                 ⬆ 12  ⬇ 42 ┐ ← focused station (quantum target by default)
│ LOAD    ● Waste               12     │
│         ● Scrap                8     │
│ UNLOAD  ● Agricultural Supp.  34     │
│         ● Quantanium           8     │
└──────────────────────── [⌖ QT] ──────┘ ← back to the quantum target (shown when focus ≠ QT)
  Seraphim Station          ⬇ 12       ← other stations, tap = focus
  Port Tressler      ⬆ 46   ⬇ 10
```
- No unit text "SCU" at all; numbers only. Load and unload use icons (inline SVG: a crate
  with an arrow in = load, arrow out = unload; same icons in headers and lists), never "+"
  / "−".
- **Focus:** a matching live quantum destination takes priority. With no live quantum
  destination, a matching current station takes focus (`location_hierarchy`, label
  "HERE"). Otherwise keep the last automatic focus while it still has cargo work.
  When opening the panel without a previous focus, use the retained destination if
  it matches a stop, then the station with the most to move. Tapping
  another station focuses it (manual focus); a ⌖ QT button returns to automatic focus and
  is shown only while the focus is manual. A new quantum destination also returns to
  automatic focus.
- **Route:** the HAUL `ROUTE` button calculates the shortest ordered set of pending pickup
  and delivery visits using estimates from the current station. It groups eligible work at
  a station and keeps each known pickup ahead of its deliveries. The route can visit a
  station again when a delivery becomes eligible later. Counts are objectives. Cargo
  capacity and the size and placement of individual crates remain separate hold checks.
  The result is cleared when current location or pending objectives change.
- Only pressing the button loads the public UEX terminal catalog and estimates between
  terminal IDs. The server keeps successful responses for 12 hours in memory. Catalog
  matches use live commodity terminals and refuse ambiguous names. An unknown pickup,
  an unresolved station or a missing distance produces a message to the pilot. Planning
  covers up to eight cargo stations and 18 pending objectives per run. [UEX terminal
  distances](https://uexcorp.space/api/documentation/id/get_terminals_distances/)
- Station rows follow the visit order and show the inbound flight time (WP16). The first flight uses
  the in-game quantum ETA at calculation time when its destination matches. Other
  same-system flights show a reference cruise time at 0.2c, excluding spool-up,
  acceleration, deceleration and landing. A leg between systems has no reference ETA.
  [RSI quantum telemetry](https://developers.robertsspaceindustries.com/sc/sdk/5.0.0/api/sc-game-telemetry-v1/messages/vehiclequantumtravel/)
- Services are looked up by the exact location ID in the public UEX catalogs for stations,
  cities, outposts and points of interest. The catalog check found 59 live space stations
  (30 Stanton, 23 Pyro, 6 Nyx), 5 cities, 121 outposts and 232 points of interest.
  Flight means refuelling or repairs. A freight elevator at a city or space station
  indicates hangar cargo. External cargo denotes a cargo loading dock. Positive freight
  and loading-dock flags from a live commodity terminal at the same location fill gaps
  in the location catalog, such as the external cargo docks at Baijini Point and Nyx
  Gateway (Pyro). After matching the two catalogs, 48 space stations listed flight services,
  45 listed hangar cargo and 15 listed external cargo. Unknown includes a missing listing
  or an elevator at a ground site whose hangar placement is unspecified. The service lookup
  is optional so an unavailable catalog still leaves a usable route.
  [UEX space stations](https://uexcorp.space/api/documentation/id/get_space_stations/),
  [UEX terminals](https://uexcorp.space/api/documentation/id/get_terminals),
  [Star Docs hauling guide](https://docs.sc/topics/careers/missions/hauling/),
  [External freight elevators](https://www.outflierssc.com/cargo/external-freight-elevators),
  [SCANZ hauling guide](https://scanz.space/news/guides/scanz-red-wind-rep-rookie-master)
- Station rows 48 px (tappable, like the CONTRACTS rows); material lines in the focused card
  42 px (read-only); numbers ≥ 22 px; contract color dot on every material line. The focus
  card plus 3 other stations always fit; when space runs out, material lines are trimmed
  before stations.

**Data (backend, `missions.stations`):** one entry per station that has something left to
load or unload, sorted by total to move:
`{ "place", "load": n | null, "unload": n, "pickups": [ {mission_id, color, commodity, scu|null} ],
   "deliveries": [ {mission_id, color, commodity, scu} ] }`, plus
`missions.pickups_unplaced`: pickups whose station is not known.
- Unload = undelivered dropoff legs (remaining SCU), as today.
- **Pickups are only partly in the log:** a pickup leg has no SCU, commodity or station
  (verified against public trackers: only "Deliver …" lines carry tonnage). Fill what can
  be known, never guess:
  - SCU and commodity: for a contract with exactly one pickup leg not yet done, it loads
    everything its dropoffs still need → one pickup line per commodity with the remaining
    dropoff SCU. With several pickup legs the amount is unknown (`scu: null`), commodity
    too.
  - Station: from the tracked contract's objective text when it reads
    `Collect … from <place>` (`scu_progress`), or from the player's station
    (`location_hierarchy` innermost) at the moment the pickup leg goes COMPLETED (then the
    pickup is done anyway). Otherwise the pickup is listed under `pickups_unplaced`, shown
    in the panel as "LOAD · station not given by the game".
  - `load` is the sum of known pickup SCU at that station, null when only unknown amounts.

### WP10 addendum — CONTRACTS view fits the game's 10-contract cap

The game allows at most 10 active contracts, so the CONTRACTS view always shows all of them
without scrolling: one 48 px row per contract (color edge, title, left to unload, reward or
"— aUEC"), with a one-line hold summary on top in this mode. Tapping a row opens that
contract's legs in the panel ("◂ ALL CONTRACTS" to go back; back to the list after 30 s
without touch or when the contract ends). Contracts ended in the last 10 minutes use only
the space left under the list.

## WP11 — readability, ship view and on-foot view

Follows the design review of 2026-12-21 (HAUL was done first in WP9/WP10). HAUL stays as is.

**Type floor, everywhere on the cockpit page.** Running text ≥ 16 px, uppercase labels
≥ 14 px, values ≥ 22 px. Exceptions, kept small on purpose because the space is fixed: the
7 operator-mode buttons and the 8 SEM LED captions (≥ 13 px). No 10–12 px text remains.
Tappable controls keep ≥ 48 px. The "Read-only rows have no game action…" note in POWER
goes (its meaning moves to each read-only row's `title`/`aria-label`).

**Ship view.** Panels and widths unchanged; only type sizes change, except MFD-05:
- **MFD-05 without a cargo contract** becomes **MISSION**: the mission block by type,
  with larger text (title 22 px, objective 20 px, stops 17 px on 26 px lines, giver 16 px).
  The manual cargo log (±1/8/32, capacity edit, last 3 entries) leaves the main panel. A
  one-line **HOLD strip** stays at the bottom of the panel: icon, `loaded / capacity` (or
  "—"), ship name, and a 48 px **HOLD** button that opens the DETAILS overlay, which already
  holds the manual cargo log. DETAILS must therefore open without a cargo contract too
  (its contract zones then show their empty notes).
- With a cargo contract, MFD-05 is still the HAUL panel (WP10).

*(The `loaded / capacity` strip and the manual log are superseded by WP14.)*

**On-foot view.** Four panels instead of five; "Cargo · last ship" goes (the hold log is
in DETAILS, reachable from the ship view):
- **VITALS (520 px)** — an **alert banner** at the top when any vital is critical (red,
  blinking edge, reduced motion: steady) or low (amber): e.g. "OXYGEN 12%". Hero row:
  HEALTH and OXYGEN as 44 px numbers with their segment bars. Then body temperature and
  heart rate (22 px values), then hunger, thirst and intoxication on one compact row.
  Values are coloured by state (green ok / amber low / red critical).
- **ENVIRONMENT (400 px)** — five 56 px rows (AIR first, then outside temperature,
  radiation, gravity, pressure), value 26 px. AIR "NO AIR" is amber (information: the suit
  may cope); it turns the oxygen alert red sooner (see thresholds).
- **IDENTITY & LOCATION (520 px)** — location as the hero (innermost place 28 px, path
  under it 16 px), then ARMISTICE, JURISDICTION, CRIMESTAT, UEC as 22 px rows; pilot name,
  state and seat/role last.
- **MISSION (flex)** — same mission block as the ship view; with a cargo contract the HAUL
  panel (440 px) sits after it, as in WP10.

**Thresholds (UI choices, not game facts; revisit with a recording of a real session).**

| Value | Low (amber) | Critical (red) |
|---|---|---|
| Health | < 50 % | < 25 % |
| Oxygen | < 30 % (< 50 % with NO AIR) | < 15 % (< 25 % with NO AIR) |
| Body temperature | outside 35.0–38.5 °C | outside 33.0–40.0 °C |
| Intoxication | level 2 | level 3 (overdosed) |

Hunger, thirst, radiation, gravity and pressure get **no threshold**: whether a full
hunger/thirst gauge means fed or starving, and the unit and danger level of radiation, are
not established. They stay neutral until a recorded session shows how they move.

## WP12 — DETAILS readability

*The cargo log rules below are superseded by WP14.*

The DETAILS overlay was left out of the WP11 readability pass. All rules are scoped to
`#details`, so the HAUL panel (which shares classes) is unchanged.

- Body text ≥ 18 px (labels, meta, notes, tags, "+N more", leg rows, buttons). Panel
  headers stay 17 px, as everywhere in the app.
- Values ≥ 24 px; contract titles 22 px; leg share % 18 px.
- Left panel: USED / CAP line 20 px, SESSION · EARNED value 26 px, up to 5 ended
  contracts in 40 px rows (18 px text, 22 px value). RESET stays at the bottom.
- Cargo log: ship and source 18 px, readout 44 px, hold bar 28 px; load and unload steps
  on two rows of 72 px buttons with 22 px labels; SET / TABLE / EMPTY and input 56 px, 22 px.
- **No unit text in DETAILS** (no visible "SCU"; aria-labels keep it, they are spoken).

## WP13 — contract cards: pickup and delivery by station

A contract's legs are no longer listed flat. The DETAILS cards and the HAUL panel's contract
detail share one builder: a **PICKUP** section then a **DELIVER** section, legs grouped by
station (case, space and punctuation ignored; first spelling kept), a station row, then its
material lines. A contract can have several of each.

- Station row: load / unload icon and name ("Station not given yet" when unknown). A DELIVER
  station shows its remaining total on the right; a station with every leg done is dimmed
  with a green ✓.
- Pickup line: material ("Cargo" when unknown) and amount ("—" when unknown). With progress
  from the game (a "Collect n/m" objective) it shows done/total; done, the amount is dimmed
  with a ✓. An amount inferred from the drop-offs has no progress and shows alone.
- Drop-off line: material, done/total ("—" when unknown), the share of the hold in DETAILS
  when capacity is known, ✓ when done.
- DETAILS: a drop-off line selects its leg, a station row all the legs of that station. Cards
  that do not fit cut lines and add "+N more lines". HAUL panel: a station row opens that
  station in HAUL mode; lines are not tappable. Station rows 56 px (DETAILS) / 48 px (panel),
  lines 44 px / 42 px.

**Objective text (4.x/5.0).** Seen in a real contract's in-game objective list, nested:

```
Collect Quartz from MIC-L1 Shallow Frontier Station.
  Deliver 0/127 SCU to Everus Harbor.
  Deliver 0/162 SCU to Baijini Point.
Collect Corundum from MIC-L1 Shallow Frontier Station.
  Deliver 0/15 SCU to Port Tressler.
```

The collect line has no count and the delivery lines name no commodity. Both end with a
full stop, which is not part of the place. **Not verified:** that `Game.log` writes the same
text, and announces each collect before its deliveries. A recorded session must confirm it;
if the log announces all collects first, the deliveries would all go under the last one.
The older "Deliver n/m SCU of <goods> to <place>" and "Collect n/m SCU …" forms still parse.

**Attachment.** A drop-off takes the commodity of the nearest "Collect" announced before it
in the same contract (the same commodity, when it names one). Order of first announcement,
not of the markers. Its leg gets `from_pickup` (that pickup's id) and, when the commodity
came from there, `commodity_inferred: true`.

**Contract type.** `size` ("Small" | "Medium" | "Large" | "Extra Large" | null) is the
contract's type, read from the title before "Cargo"/"Haul"; `rank` is the word before
" Rank" (or null). English titles only, nothing is guessed. The size is a cyan tag on the
card title row, in the HAUL contract detail and in the CONTRACTS list rows (titles truncate
sooner there); the rank is on the giver line. No container size is derived from it.

**Payload.** Each pickup item in `missions.active[].legs` has
`"loads": [ { "commodity", "scu": number|null, "scu_total"?, "scu_done"? } ]`. With
drop-offs attached: `scu` is what they still need, `scu_total` their sum; done, both are
the sum. With its own "Collect n/m" count: its own numbers and `scu_done`. With neither:
inferred from the unattached drop-offs when it is the only such open pickup, else nulls;
done, `[]` or its own commodity. A pickup with no count is done only when the log completes
it. `stations[].pickups` use the same amounts.

## WP14 — manual cargo log removed

Contracts are tracked from `Game.log` and telemetry, so the pilot no longer counts cargo.

- **Removed from the cockpit:** the DETAILS panel "CARGO LOG · MANUAL" (load / unload steps,
  EMPTY, `loaded / capacity` readout and bar, last three entries) and, in the SHIP view
  mission block's labels, the unit text ("DELIVERED", "COLLECTED").
- **Capacity override** moved to the left DETAILS panel, under the hold bar: the
  ship name, the source ("TABLE", amber "CUSTOM" or "—"), an input (0–100000), ✓ (set) and ↺ (back to
  the table value, enabled only over a custom one). The row is disabled while no ship is known.
- **CONTRACTS** takes the freed width, in three columns instead of two.
- The session list still shows up to 5 ended contracts.
- **HOLD strip** (SHIP view, MISSION): capacity and ship name, no loaded amount; red when
  the mission data says the contracts exceed the hold.
- **Backend unchanged:** `CargoBook` and `POST /api/cargo` keep `load`, `unload` and
  `set_loaded`, which the cockpit no longer calls; it uses `set_capacity` and
  `clear_capacity`.

**Nothing twice, icons over words, one line.**

- **Hold hero** (DETAILS and HAUL panel), one line: the free amount, or when over a warning
  triangle and the excess in red; then a crate icon and `used / capacity`. DETAILS adds a
  small "over capacity" after the excess. The words FREE / OVER / OVER BY and the
  "USED · CAP · ship" line are gone; aria-labels say "Free 43" / "Over capacity by 316".
- **Titles** drop what the backend parsed into its own field: a leading "<Rank> Rank - " and
  the size word (the size tag and the rank on the giver line or list row stay). The full
  title is in the element's `title`. Supersedes WP13's "titles truncate sooner".
- **Contract cards** drop the contract-level done/total (the legs carry it), the remaining
  total when a card has a single drop-off, and a station total over a single open line. The
  PICKUP / DELIVER labels are gone: each station row has its load / unload icon.
- **HAUL focus card:** the load / unload icons alone head the two sides; a side's total shows
  only over two lines or more.
- CONTRACTS view: no "Hold size unknown" line, `used / —` says it.

## WP15 — ship silhouette by type

The centre of the SHIP view's shield display draws the current ship's type.

- **Types:** `fighter`, `heavy_fighter`, `hauler_small`, `hauler_medium`, `hauler_large`,
  `mining`, `salvage`, `explorer`, `capital`, `generic`.
- **Rules** (`scfm/hull.py`, published as `cargo.hull`): ship names in the class name, matched
  as whole `_`-separated tokens, case-insensitive, first match wins (mining, salvage, capital,
  explorer, heavy fighter, fighter, then Hull C as a large hauler). A ship no name matches is
  sized by its hold: 400 and up large hauler, 96 and up medium, 1 and up small. The capacity
  is the one in use, so a custom capacity can change the size.
- **Drawings** (`HULLS` in `cockpit.html`): original, hand-drawn generic top-down shapes. No
  game or marketing art is copied or traced.
- **Fallback:** no ship, an unknown ship with no hold, or an unknown type draws `generic`.
  The type is not written on screen; it is in the drawing's aria-label.

## WP16 — A2 hardware-panel redesign

Look: gunmetal bezel with screws, inset modules with hairline borders and chamfers (no cyan
corner brackets), navy gradient, SVG arc rings with fine ticks, thin-outline rounded buttons,
medium-weight type. Telemetry reads and actions are unchanged; only `cockpit.html` moved.
Where this section differs from WP2–WP15 on layout, this one applies.

**Top rail** (73 px, both views; user, 2026-12-30: on foot as high as in flight): ship view shows the vehicle name, the location breadcrumb,
jurisdiction, an ARMISTICE note and the link lamp; on foot it shows the locomotion pill, the
breadcrumb and the lamp.

**Ship view**, left to right:

| Module | Width | Content |
|---|---|---|
| SHIP STATUS | 500 | master mode; shield ring (arc length = face level, amber under 50%, WP15 silhouette) with FRONT/REAR/LEFT/RIGHT/TOTAL beside it; HULL, HYDROGEN, QUANTUM rings; operator mode buttons |
| POWER CORE / ROLE | 380 | boost ring and the 9 power rows / the 4 role buttons (was JOB PAGE) and SEM LEDs |
| FLIGHT DATA | 330 | speed, altitude, radar alt, vert speed, g-force tiles with client-side trend lines (last 48 samples, one per 0.5 s, not stored), heading tape. In quantum the game leaves `speed` at its value before the jump (all jumps recorded 2026-12-27 to 29): the tile shows the real speed, from the distance left over 2.5 s, in Mm/s, with a violet line; the lines start again going in and coming out (user, 2026-12-30) |
| QUANTUM DRIVE / CAUTION | 380 | destination, ETA/LEFT/DONE, SPOOL, CALIBRATION, ENGAGE QT / 10 lamps, 5×2 |
| MISSION or HAUL | rest | as before; HAUL is two columns (focus card and active contracts / other stations) |

**On foot:** VITALS (600; the alert names the vital, the number stays on its ring),
ENVIRONMENT (420), JURISDICTION (420: armistice, authority, CrimeStat, UEC, seat), then
MISSION, which HAUL now replaces (WP11 showed both).

**Removed:** the SHIP / ON FOOT tabs and the manual peek (the view follows telemetry only);
pilot name; CrimeStat on the ship view; the CONTROLS buttons (their actions stay allowlisted
in the backend); the quantum route arc and QT FUEL figure (fuel is the QUANTUM ring); ship
name in the HOLD strip; the bounty block's CrimeStat, armistice, hull and shield rows (all
shown elsewhere, and hull/shields were the player's own ship).

**CONTRACTS view:** the lower body no longer holds 10 rows in one column, so it goes to two
columns when needed and hides the empty "— aUEC" there. No scrolling up to the game's cap.

**Route QT fuel (`scfm/qt_fuel.py`).** The telemetry has no consumption figure, so it is
learned from the player's own jumps. At the first `TRAVELING` frame the meter records ship
class, `quantum_fuel` (already a 0–1 fraction) and `remaining_distance_m`; at the first frame
after `TRAVELING` it reads the fuel again. Rate = fuel used / Gm travelled. If the last
`remaining_distance_m` seen while traveling is over 5% of the start, only start − last is
counted (early exit). Dropped: distance under 0.5 Gm, fuel not lower, fuel rising mid-jump
(refuel), ship class changed or unreadable, no later distance reading, telemetry link lost,
state unreadable, or a rate outside 0.0001–0.2 per Gm. A destination change restarts the
measurement. Assumptions, not verified in game: fuel is not drawn before the first
`TRAVELING` frame, consumption is linear in distance, and the rate band. Each ship class
keeps an EWMA (α 0.3) and a sample count in `<cache>/qt_fuel.json` (class names only; replays
are not saved).

**Live estimate.** While traveling, once 0.5 Gm has been covered and fuel has dropped, the fuel
used so far / Gm covered so far is a provisional rate. With a stored rate it is blended in with
weight w = min(1, Gm covered / 20); without one it is used alone, so a ship's first jump already
gives a figure. It is not used on a frame with unreadable fuel or distance, a refuelled or
ship-changed jump, or outside the rate band. It is never saved: only arrival commits a sample,
and an aborted or interrupted jump falls back to the stored rate (an early exit that measures
cleanly still commits its travelled part, as above). This also assumes fuel drains during the
jump rather than all at once.

The hub's `quantum` value carries `fuel_per_gm` (fraction per Gm for the last ship class seen,
or null), `fuel_samples` (stored samples) and `fuel_rate_live` (true while provisional). With a route shown, the page computes route = `fuel_per_gm` ×
distance still to fly and left = current `quantum_fuel` − route: the QUANTUM ring hatches it and
reads "route X% · Y% left" (on foot: a bar in HAUL), amber under 10% left, red
"route X% · refuel" below zero. Without a sample the ring shows nothing and a dim line under the
HAUL header says "QT fuel: learning (needs a jump)" ("QT fuel: measuring…" while traveling).

Distance still to fly is the sum of `leg_distance_gm` over the route's stops whose station still
has pending work (is still listed). Which visit of a twice-visited station is done is unknown,
so every visit of a pending station counts. While `TRAVELING` to one of those stops, its first
counted leg is replaced by the live `remaining_distance_m`. A pending leg without a distance
shows nothing. The legs are those of the planned order, so flying stops out of order makes the
figure approximate until the route is recalculated.

**Services at the current location.** The top rail shows flight service / hangar cargo /
external cargo (the route rows' icons and states) after the breadcrumb, for the deepest place in
`location_hierarchy` that matches a UEX commodity terminal (the route origin's matching). The
server publishes `location_services: {place, flight, hangar_cargo, external_cargo}` or null when
the location changes; away from a known station, without live telemetry or when UEX cannot be
read it is null and nothing is shown (a failure is retried after a minute).

**Route (planner, see "Route" under WP13).** The HAUL header carries `ROUTE` (`CLOSE ROUTE`
while open), HAUL mode only, and once the plan is in, the total distance and flight time (`~` =
includes a reference estimate, `+?` = a leg has no time). "Calculating cargo route…", the
planner's error and the stale notice are one line above the stations. Stations are numbered in
visit order (a revisit is listed once, badge "1·3") with the flight time from the previous stop
("~" = reference estimate, "here") and flight service / hangar cargo / external cargo icons (dim
= no, "?" = unknown). While a route is shown the station column scrolls instead of dropping rows,
and with no quantum target or current station the focus is the first stop. `routeStops(result)`
is the only mapping from the planner's answer. The planner gives no QT fuel figure; see "Route QT fuel".
The route stays up while it is flown: location changes and completed legs keep it (finished
stations drop out of the list). It goes stale only when the cargo contracts or their legs change
(accepted, abandoned, re-planned); then `ROUTE` recalculates in one press.

## WP17 — HAUL shows destinations only

The HAUL panel lists one row per station (destination or pickup) with its load and unload totals,
in two columns, and nothing else: no material lines under the focused station and no contract list
(the CONTRACTS view and DETAILS keep those). The focused station (quantum target, else where you are,
else the first route stop) comes first and is outlined (violet for the QT target, green for HERE);
a tapped station can be focused with a way back (⌖ QT / ⌖ AUTO). With a route shown the rows keep the
visit order and carry the order badge, flight time and services. Rows are 64 px (84 px with a route),
names 22 px, totals 28 px. This supersedes the WP10/A2 focus card with LOAD/UNLOAD sub-columns.

## WP18 — the next stop shows its materials again

WP17 went too far: it also dropped what to load and unload at the next stop. The focused station
(quantum target, else where you are, else the first route stop, or the station tapped) is again a
card in the left column, with LOAD and UNLOAD sub-columns listing each commodity and its amount
(contract colour dot). The other destinations stay big rows in the right column, in visit order when
a route is shown. The contract list stays out of HAUL (CONTRACTS and DETAILS keep it). This replaces
the WP17 outlined focus row.

## WP19 — quantum travel bar, fixed caution lamps, SHIP STATUS

- QUANTUM DRIVE: the travel is one 16 px bar (fill = progress) under the ETA (38 px) and the distance
  left (24 px, right-aligned); the DONE % text is gone, the bar is the progress. QUANTUM takes the
  column height CAUTION leaves.
- CAUTION: lamps are a fixed 64 px tall in a 5 × 2 grid instead of stretching to the column height.
- Module 1 is titled SHIP STATUS (was SHIELDS · HULL · FUEL).

## WP20 — destination rows on one line, materials under them when they fit

Each other destination in HAUL is one line: order badge, name, flight time, services, load/unload
totals. When the column has room, each row also lists its materials (commodity and amount, load and
unload side by side), as many lines per side as fit; material lines are dropped before whole rows.
With a route the column still scrolls and is never cut.

## WP21 — HAUL in one column

The HAUL body is a single column: the next-stop card (LOAD and UNLOAD side by side, full width) on
top, the other destinations under it as one-line rows in two columns (visit order left to right, then down). Room goes first to the card's
material lines, then to the rows; a row's materials show only when they fit. The card gives up lines
only when no destination row would show under it. With a route shown (even when the focused station
is not a route stop) the rows scroll and are never cut.

The HERE and ⌖ QT text chips on stations are icons: a green map pin for the current location, the
violet quantum target for the quantum destination (labelled for screen readers).

## WP22 — the route fits the hold, calculates itself, and shows what is on board

Supersedes the HAUL `ROUTE` / `CLOSE ROUTE` button and the stale notice of WP13 and WP16.

**Planner** (`scfm/haul_route.py`). A delivery whose pickup is done (or that has none) is on board
at the start; a pickup loads what is left of its deliveries. At a stop the order is unload, then
load. Pickups are whole and only taken when they fit `capacity.capacity_scu`; one that does not fit
waits for a later visit (partial loading is a possible later option). This matters because of a game
bug: containers called up to the freight elevator cannot be sent back when the hold has no room, so
the route never asks for more than fits at that moment. Without a known hold size there is no limit.
When no order fits, the result is "over capacity" with the peak load of the best order computed
without the limit. Pickups are tried in contract order, so with a choice between two that do not fit
together the distance found is not always the shortest possible. An unknown amount counts as 0 and
marks the route approximate (`~`). Each stop carries `load_scu`, `free_before_load_scu` (room after
unloading, before loading), `load_after_scu` and `load_by_contract`; the route carries
`capacity_scu`, `start_load_scu`, `peak_scu` and `approx`.

**Automatic route** (`scfm/auto_route.py`). The running app recalculates when the cargo contracts
or their legs (amounts included), the hold size or the quantum destination change, one second after
the last change, one calculation at a time. Moving alone does not recalculate. It publishes
`haul_route`: `{status: none | calculating | ok | over_capacity | unavailable, route, message,
capacity_scu, needed_scu, key}`. "calculating" keeps the previous answer under it. "unavailable" is
retried after a minute, and as soon as the player reaches another place. Away from any station
(deep space, quantum travel) the route starts from the last station seen since the app started.
`POST /api/haul/route` still calculates on demand.

**Order.** With a route, the destination rows follow the stop order (left to right, then down),
never the amount to move; each row and the next-stop card carry their stop number, and stations
off the route come last without one. Bar segments are ordered by where they are unloaded, the
next to come off leftmost.

**Cockpit.** "Used" and "free" are what is on board now, no longer everything still to deliver.
The hold bar shows the cargo on board per contract, with a marker at the route's peak. Every
station on the route has its own bar for the cargo on board when leaving it (first visit), and the
next-stop card adds "on board / capacity". The card's LOAD side shows the room before loading (open
box icon); when what waits at that station exceeds the room the hold has now, whatever the route
plans, it is a red warning "Room n" instead. Over capacity is a red alarm "No route fits: needs n of
m" in both HAUL modes, with the excess striped red on the hold bar. DETAILS still lists everything
left to deliver, with a mark at the hold size when it is more.

## WP23 — one hold bar by destination and cargo, next-leg fuel on the QUANTUM ring

Supersedes the per-stop bars and the contract colouring of WP22 in HAUL mode.

**HAUL.** The per-stop "on board when leaving" bars and their "n / capacity" are gone; the room
before loading, the red "Room n" warning, stop numbers and order, and the over-capacity alarm stay.
The one hold bar above the stations shows what is on board now as a block per unload station, in
stop order (leftmost unloads first; stations off the route last; without a route, the station order
of the rows), separated by a gap. Inside a block there is one segment per commodity (contracts
added together), coloured by commodity: a hash of the normalised name into ten fixed colours, grey
when unknown. Two cargoes of the active contracts never get colours that look alike while the ten allow it: the later one
in name order moves to the next colour far enough, hue counting more than lightness (user, 2026-12-29: iron and construction materials, pink and magenta). The same colours are on the material dots of the card and rows. Each block at least
32 px wide has its stop number on it, as a small dark tab at the block's start (chamfered corner, light
digits; not the round list badge); the bar is 26 px tall in HAUL mode to hold it. CONTRACTS mode keeps contract colours and one run.

**Delivered stops** (user, 2026-12-29). A finished stop left the list and nothing said it was done. The stops delivered in the
active contracts stay on one line under those left: green tick, place, amount; more than three become a count and a total.

**QUANTUM ring.** The hatched slice is the next leg only, off the top of the current level: the
jump under way while aligning or travelling (`remaining_distance_m`), else the leg into the first
pending route stop that is not where the player is; times the learned `fuel_per_gm`. Violet stripes
at half opacity with a thin separator. More than the fuel aboard: the whole level is striped red
and the percentage is red; less than 10 % left after the leg: the arc and percentage are amber. The
percentage stays the current level. The line under the ring appears only when the fuel aboard does
not cover the next leg ("next leg n% · refuel", red); the whole route's need moves to the maintenance screen (roadmap). The on-foot
route fuel bar in HAUL stays a whole-route figure.

**Header.** The ship title is the ship's name only ("C2 HERCULES"), without the manufacturer; the
full name stays in the element's title and aria-label.

## WP24 — ship silhouettes per model

The centre of the SHIP view's shield display draws the current ship's model; WP15's hull type is
the fallback.

- **Drawings:** `scfm/ui/static/ships/<mfr>-<model>.svg` (223 files, PR 1): our own simplified top-view
  line drawings, nose up, viewBox `50 50 100 100`. Most name FleetYards as their visual reference in
  a comment. No game or marketing art is embedded.
- **Mapping** (`scfm/ship_art.py`, published as `cargo.art`): an explicit, hand-checked table of
  class name to file. A class not in it is tried again with its edition or livery suffixes stripped
  (`_Collector_*`, `_Exec_*`, `_FW_25`, `_TSG`, `_BIS295x`, `_Showdown`, `_Display`,
  `_CitizenCon2018`, `_Boarded_ShatteredBlade`, `_Pirate`, `_PU_AI_*`, `_Wikelo_*`); else `null`.
  The case of the name does not matter. Ships without a hold are in `NO_CARGO` (user, 2026-12-26), their class names
  checked against api.star-citizen.wiki and the file names of `StarCitizenWiki/scunpacked-data` (4.10.3-LIVE); not yet
  against a 5.0 session. 24 drawings have no known class name (concept ships mostly): listed in `tests/test_ship_art.py`.
  Without a drawing: ARGO CSV Cargo, Drake Mule, Greycat UTV, Tumbril Cyclone.
- **Serving:** `GET /static/ships/<slug>.svg`, only for slugs in the table, behind the Host check.
- **Cockpit:** fetched once per slug; only the paths' `d` data is inlined, filled like the generic
  hull, 1.6 px non-scaling stroke, centred and scaled to stay inside the inner shield ring. No art,
  or a fetch or parse error: the hull-type drawing. The aria-label is "Shields by face, <ship name>".

## WP25 — the quantum button follows the drive

ENGAGE QT is pressable only once aligned on a target with calibration complete (`ALIGNING`, 100 %),
and the game lists the action; it then has a brighter violet outline and glow. Before that it is
greyed and says NO TARGET (drive ready, no target) or CALIBRATING n%. Only once in quantum travel (`TRAVELING`) does the
same toggle read ABORT QT, in red. Drive off, cooling down, unknown state or action unavailable: greyed out, and the
aria-label says why.

## WP26 — keys that look pressable

Buttons are dark glass key caps lit from above (chosen against brushed metal, which clashed with the
cyan panels, and satin caps with an LED strip, whose "on" state was too small to read at arm's
length): a deep two-stop face, a gloss band under a bright top edge, a cyan rim, 5 px of key depth
and a cast shadow. Pressing sinks the key 4 px. A latched key stays sunk, lit cyan from inside with
a halo. An unavailable key is flat. Power keys keep the raised cap whether on or off (their lamp
gives the state).

The QT key is a guarded launch key: taller (66 px), in a striped guard frame. ENGAGE QT is violet
and glowing when the drive is ready; ABORT QT is red and pulses slowly (no pulse with reduced
motion); greyed, the key says why: DRIVE OFF, COOLDOWN, NO TARGET, CALIBRATING n%, NO QT DATA or QT UNAVAILABLE.

## WP27 — the HAUL bar shows the whole job

The one HAUL bar now shows every cargo still to deliver (not only what is on board), in blocks per
unload stop and segments per material as in WP23. The job can be bigger than the hold, because the
route unloads before it loads again: the part past the hold size (white marker) is hatched in its
material colour. Red stays for a job no route can fit. Cargo on board sits in the block of the stop
where it comes off; cargo not loaded yet sits in the block of the stop where it goes on, so a stop
that only loads (Port Tressler in the mock) has its block too and nothing counts twice. The stop tab
has a green edge where cargo comes off, orange where it goes on (the load/unload icon colours). The header figure "on board / capacity" is
unchanged. CONTRACTS mode keeps on board now, red beyond the hold.

## WP28 — same-orbit legs without a UEX distance

UEX has no distance between a station and the place under it in the same orbit (Lorville and
Everus Harbor, Area18 and Baijini Point), which made the whole route unavailable. When UEX gives
none and both terminals are in the same star system and orbit, the planner uses a small distance
(`SAME_ORBIT_GM`, 0.05 Gm) and a flight time with margin (`SAME_ORBIT_SECONDS`, 10 min), marked as an
estimate ("~" on the cockpit). Pairs in different orbits without a distance still have no route.
Both values are placeholders to tune with real flights.

## WP29 — FLIGHT DATA when landed

The panel title reads SESSION while landed (it shows no flight data then) and FLIGHT DATA in flight.

Speed and altitude mean nothing on a pad. While the live telemetry says `is_landed`, the FLIGHT DATA
module replaces its tiles and heading tape with the times of the game session, with "LANDED" in its
header. `is_landed` false or unknown, or no live link: the flight tiles. The trend lines keep sampling
underneath.

- **LANDED HERE:** time since the landing was seen (mm:ss under an hour, then h:mm). A ship already
  landed when the app first hears of it has no landing to time: "—".
- **FLIGHT TIME:** airborne time of the game session, counted between live frames with `is_landed`
  false (unknown does not count, nor a silence over 5 s). Reset when the game restarts: Game.log
  truncated, replaced or another one; in replay, at each loop. A link outage alone does not reset it,
  nor the mission reset button.
- **RUN:** time since the oldest active contract was accepted; "—" without one.
- **Summary:** delivered (unload icon) is what the active log contracts have delivered plus what the
  contracts that ended since the run started delivered (the telemetry-only tracked entry is left out:
  it can repeat a contract that just ended). Contracts finished (check) are those completed since the
  run started. Both show "—" without a run, so also after the last contract of a run is handed in.
  aUEC is every reward in Game.log this game session (`missions.totals.earned_auec`), not only the run's.

The core publishes this as the hub key `flight_log` (`scfm/flight_log.py`), durations in whole seconds.

**WP29 addendum — the last run stays.** Once the run's last contract is handed in, RUN (frozen at
the hand-in), delivered and contracts done stay shown until a new contract is accepted
(`flight_log.run_over`, `run_ended_at`). If the app read the log only after the hand-in, the run
starts when the most recently ended contract was accepted.

## WP30 — the HAUL header gives the route's peak

In HAUL mode with a route, the "n / capacity" figure next to the hold icon is the most on board at
once along the route (`peak_scu`), red when it exceeds the hold; when no route fits it is what the
best order would need (`needed_scu`). The free figure on the left stays the room now. Without a
route, and in CONTRACTS and DETAILS, it stays what is on board now.

## WP31 — maintenance screen when landed

While the live telemetry says `is_landed` (the WP29 test; unknown: normal view), the QUANTUM DRIVE
screen lists what the ship needs, under the header "MAINTENANCE"; the drive's figures return at
take-off. The screen stays lit while landed, whatever the drive, the master mode or the main power
(WP36 would turn it off in SCM). The QT key is hardware and stays below it, unlit.

One line per item: icon, name, status in words and colour. Lines sort NEEDED, RECOMMENDED, OK, then
those without a status. Levels are on the gauges and the station's services in the top bar, so neither
is repeated; a red struck-out wrench shows only when something is needed and `location_services` (for
the place the player is at) says there is no flight service. An unknown value is "—", an unsupported one
"n/a". Thresholds are placeholders to tune with real flights.

| Line | NEEDED | RECOMMENDED | Also shown |
|---|---|---|---|
| Hull (`health`) | below 60 % | below 95 % | |
| Quantum | does not cover the next leg, or the legs up to the refuel stop | below 30 % | "needs 62%" |
| Hydrogen | never | below 30 % | |
| Decoys, noise | 0, if some were seen | below the highest count seen | the count |

- **Refuel stop:** the first pending stop of the shown route whose `services.flight` is true; with
  none, the whole pending route. A leg without a distance ends the sum, which is then a lower bound:
  it can still say NEEDED. The line gives the figure only when it is more than the next leg, which the
  small display under the QUANTUM gauge already gives. Without a learned rate (`quantum.fuel_per_gm`)
  only the 30 % rule applies and the line says "learning".
- **Countermeasures:** the highest count is kept by the page, per ship name, and is lost on reload. UEX
  has no field for rearming, so no wrench.
- Ammunition and component health are not in the 5.0 telemetry and are not shown.
- The cockpit now publishes `decoys` and `noise` (already read for the SEM LEDs).

## Roadmap (agreed, not built)

- **Partial loading** of a pickup to fit the hold (WP22 keeps pickups whole).
- **Music playlist control** (Spotify, for example) from the cockpit.
- **Landing guide, next steps** (WP38 is the first): tune it on recorded descents; landing request.

To check in game (reported by another project, unverified): touching the Xeneon may take the keyboard focus from
the game; caution lights may read MAJOR for some seconds at start-up or after SCM/NAV; calibration may read 1 for
a moment after a jump, which would wrongly light ENGAGE; `v_toggle_qdrive_engagement` may not end a jump under way,
which DISENGAGE relies on.

### From the SC 5.0 data guides (added 2026-12-23, in this order)

Source: <https://github.com/Aurelius-Draco/sc-5-data-guides>, one player's findings on 5.0 LIVE
(5.0.205.33738). No licence: use the facts, copy no files. **Every log format below is unverified**
until checked against a real Game.log of ours.

1. **Reliable log reading.** Notifications that span several lines (`parse_line` takes one line at
   a time, so it would miss them). Contracts still active after a game restart: check whether
   `logbackups` can restore them.
2. **Why it failed.** Quantum: obstructed destination and failed preparation: done, WP48. Still to do:
   `QT Fuel Shortfall Ignored`, docking refused with its reason, and hangar time out, in FLIGHT DATA.
3. **HAUL.** A key for the loading area (`v_atc_loading_area_request`, only if the game lists it).
   Boxes really on board, by size, from `AddPlayerCommodityItem` (the commodity name is blank).
   Loads called at the freight elevator: done, WP47 (`FillUnstowRequest` has no usable count). Ship destroyed
   (`Vehicle Destroyed`): our ship told apart from others, WP48; cargo lost and route recalculated, not yet.
4. **Commodity purchases and sales:** done, see the commodity trading plan.
5. **Later.** Insurance claim progress and monitored space: published, WP48. Injuries and crime type on
   foot; refinery done; mining module and salvage head keys; ping and shard (server FPS: WP48); after a
   patch, report new actions, unknown telemetry fields and unknown log tags.

To test in game: the guide lists "Engage Quantum Drive (Hold)", while the cockpit sends one tap of
`v_toggle_qdrive_engagement`.

Not available from the game's data, so not planned: live power pips, missile count, position, cargo
manifest by commodity, mining and salvage readings. Power presets can be read but not applied.

## WP32 — Holo view of the ship (prototype)

Inside the shield ring of SHIP STATUS, same place and size as the outline (WP15): a wireframe of the ship, as a
small projector built into the panel would show it.

- **Models:** `scfm/ui/static/ships3d/<slug>.glb`, same slugs as `static/ships`. Original low-poly models, nothing
  from the game files. Nose +Z, up +Y, centred, longest side 1, at most 2,000 triangles and 100 kB, geometry only.
  `uv run python tools/check_ship_models.py` checks them, and so does the test suite.
- **Shapes** (`tools/build_ship_models.py`, user, 2026-12-27): most of the first models are a top outline cut out of a
  slab, some of them crooked because the outline came from a picture in perspective. They are to be replaced by ships built
  from a few simple volumes placed by hand, in metres. Lengths, widths and the general look are checked by eye against
  FleetYards' views; no picture or model is read by the tool or kept here. Done: every ship
  (2026-12-27). Variants that look alike share one shape; Hull A, B and C keep their two states, retracted and extended.
- **View:** from behind and above, nose up, swaying 20 degrees each way. It never turns round: the shield arcs show
  front, rear, left and right, so the ship must stay lined up with them. Still when the system asks for reduced motion.
- **Hits:** a face that loses 1 % or more flashes at each impact (user, 2026-12-23), red once it is empty, so
  the pilot sees where the fire comes from. At most three flashes a second per face; between them it keeps a glow. Generators off, NAV
  mode (it takes the shields down; user, 2026-12-23), another ship, or shield moved between faces is not a hit.
- **Hull hits:** hull damage has no direction, so the ship itself lights up orange, then fades in 0.9 s (user, 2026-12-23).
  Seen in NAV too; not while the ship's power is off, when the screen is dark.
- **Fallback:** no model, or an unreadable one: the outline, then the hull type, as before.
- **Cost:** drawn on a 2D canvas 12 times a second, not at all while hidden. No library.
- All 223 drawings have a model (user, 2026-12-26), from the branch `codex/c2-hercules-glb`. The app shows the 199
  that `scfm/ship_art.py` maps to a class name; the other 24 wait for their entry there, and the server does not serve them.
- **Hull A, B and C have two shapes** (user, 2026-12-23): one file with two scenes, `Retracted` (the default) and
  `Extended`, at the same scale, so the ship visibly grows. The view follows the telemetry field `transformation`:
  extended from DEPLOYED until RETRACTED. The Hull B does not report its arms: the field was absent in every frame of
  a real flight with them extended (2026-12-28). Where it is absent the view follows Game.log instead (2026-12-29):
  `<Ship Transform Request> Interaction [TransformDeploy]` or `[TransformRetract]`, the pilot's last request for that ship,
  read from the start of the log. It changes at the request, not at the end of the move. Unknown (a new run of the
  game, or the ship called to the hangar again): folded. Hull A and C: not verified in game.

## WP33 — keys as cockpit switches (prototype)

- **Panel switches** (`sw`) for everything that can be switched on: master mode, operator mode, role and the four
  power systems. A cap in a screwed plate with a strip of tape and a lamp bar, lit while active. The layout is
  unchanged. Other keys (tabs, DETAILS) are plain graphite caps.
- **Tape:** grey, except on the systems that can be cut (power plant, engines, weapons, shields), which have hazard tape.
  Cutting takes two touches: the first opens the guard (amber), the second, at least 0.3 s later, cuts. The guard
  closes after 3 s. Restoring takes one touch. If the state is unknown, two.
- **The name on a switch never changes; its lamp alone gives the state** (user, 2026-12-23): lit = on, dark = off,
  red = not available, amber = guard open.
- **Do not add keys for what the user's VKB already does** (user, 2026-12-23). The app does not know its bindings.
- **Read-only systems** (coolers, life support, gravity, sensors, shield emitters) use the same switch, with grey tape,
  so POWER CORE is a 3 x 3 block (user, 2026-12-23). They show their state but cannot be pressed: the known action list
  has no on/off command for them, only `v_cooler_throttle_up` / `_down`.
- **Quantum key** (user, 2026-12-24): a grey key like the others, in a plate with slanted slots cut around it. DISENGAGE is
  engraved on it for good. A light behind shows through the letters and the slots, and only the light changes: off when the
  key does nothing; green when ready to jump, with DIS left dark so that it reads ENGAGE; red, the whole word, in quantum.
  The pill and the bars say why it is off. The IDLE pill read NO TARGET until WP44.

## WP34 — shield as a holo bubble (prototype)

- The four thick arcs become a shell of hexagons around the ship, one quarter per face; a thin rim line keeps the exact
  level. The figures beside it are unchanged.
- A quarter's lit cells shrink toward its middle as the face drops, amber under 50 %. An empty face leaves a faint red
  shell; no data, a faint grey-blue one.
- A hit (same rule as WP32) runs through the face's cells in white from its middle to its edges, with a light on the glass.
- The shell does not turn, so front, rear, left and right stay in place while the ship sways inside. It is redrawn only
  when a level changes or a hit fades.

## WP35 — real gauges and real screens (prototype)

The page reads as hardware (user, 2026-12-23): what never moves is metal, what is drawn is a screen.

- **Gauges** (hull, hydrogen, quantum, boost; health, oxygen, hunger, thirst on foot): `gauge()` replaces the rings with
  the same inputs. A screwed flange, a 270 degree scale behind glass, a lit band that fills with the level and takes its
  colour, and the exact figure in the middle. No needle (user, 2026-12-23). No data: an empty band and "—" or "n/a".
- **Next quantum leg:** hatched at the end of the level, as on the rings before; all of it red when the leg needs more
  than what is aboard. The need then lights a small display set in the metal under the gauge (user, 2026-12-23), "NEXT LEG nn%
  · REFUEL" in red: dark glass at rest. A text too long for it waits on its start, then runs through.
- **No SHIP STATUS title** (user, 2026-12-23): the panel speaks for itself. OPERATOR MODE is back above its keys (user,
  2026-12-24), on one line with the small display under the quantum gauge and with the ROLE title.
- **Screens** (`screen`): FLIGHT DATA, QUANTUM TRAVEL, HAUL, MISSION, ENVIRONMENT, JURISDICTION, DETAILS, and the holo view with its
  shield figures. A thick screwed frame, the panel sunk behind glass with a reflection and fine scan lines.
- **Keys on a screen are flat light**, not metal. The quantum key is hardware, so it sits under its screen.
- Switches, gauges, caution lamps and SEM lamps are mounted on brushed metal plates.
- **Caution lamps** (user, 2026-12-23: they must look like lights coming on): smoked glass, black at rest, lit from behind,
  amber for minor and red for major: a deep tint in the glass and a bright legend. A fully lit lens was too bright (user). Flashing turns the
  bulb off and on. No CLEAR pill or count, and no MINOR / MAJOR / OFF word on a lamp; "n/a" and "—" stay.
- **Critical warnings are red** (user, 2026-12-23), whatever level the game gives: MISL always, because the telemetry has no
  missile distance; HIT when any shield face or the overall level is under 50%, or the generators are off. With no shield
  reading, HIT keeps the game's own level. Flashing stays the game's.
  Also (user, 2026-12-24): PROX at once above 50 m/s; PWR and THR in flight, and SHLD with the shields all empty outside NAV,
  once that has lasted 3 s. A lamp the game leaves dark or OFF stays dark. COOL, WPN, RADR and QDRV keep the game's level.
  50 m/s and 3 s are placeholders to tune in game.
- **Boost** (user, 2026-12-23: no live text on the metal): BOOST RESERVE is above its gauge like the other titles, and READY
  is an indicator built into the dial, in the gap at the bottom of the scale (user, 2026-12-24). Only its letters light, green,
  with no frame or background: lit while there is boost to use (reserve above 0 and not `critical`, power plant and engines
  not off), dark letters otherwise. `critical` is the game's own threshold: below it boost cannot start again until it has
  refilled (CIG's comment in the SDK; user, 2026-12-27: READY stayed lit below it; not yet seen in a recording). No ENGAGED: the arc shows it. The title sits on the POWER CORE line, so POWER and the
  gauge are high in the panel, each centred over two of the switches below.
- **DOORS lamp** (user, 2026-12-23), in the ALARMS header (the panel was called CAUTION until 2026-12-24): dark = closed, amber = open, red = open while not landed. The
  telemetry has one state for the whole ship; whether a ramp counts, or "open" means any door, is not verified in game.
- **Power** (user, 2026-12-23): the power plant switch, named POWER, stands beside the boost gauge as the main switch, with
  the same guard and lamp; the eight other systems are in a 4 x 2 grid. A gauge with the ship's maximum, the available and
  the used power is set aside: the telemetry only has on/off per group and the PWR annunciator, no power quantity.
- **SHIELDS lamp** (user, 2026-12-23), so that shields that are down say why: green = on, dark = switched off by the pilot,
  blue = switched on but held down by NAV, red = switched on but offline. Blue, not yellow: amber already means "guard open".
  The telemetry has no "destroyed" state: red is shield level 0 with SHLD at MAJOR, outside NAV. Not verified in game, where
  shields shot down to 0 may look the same as a destroyed generator. In NAV the holo view and its figures lose their amber
  and red too, and the shell goes out once empty, because nothing is wrong. Once every face and the total
  are at 0 % in NAV, the labels and figures fade to barely visible (user, 2026-12-23). Outside NAV a figure at 0 % is red.
  Shields switched off by the pilot read like NAV: no amber, no red, faded once empty.

## WP36 — screens that go dark with their system (prototype)

- Only two screens follow the ship's power (user, 2026-12-23): the holo view with the shield figures, and QUANTUM TRAVEL.
  All the others, the gauges and the lamps stay as they are.
- The holo view is dark only when the power plant is off (user, 2026-12-24); QUANTUM TRAVEL when the power plant is off or
  the drive reports OFF. The frame and the keys stay lit. Coming back, the screen flickers on in 0.7 s.
- QUANTUM TRAVEL is lit only in the QT operator mode (user, 2026-12-30, replaces "dark in SCM and lit in NAV" of 2026-12-23): dark in
  FLIGHT, SCAN, GUNS and the others, whatever the master mode. In QT a drive that reports OFF keeps it lit: OFF may only mean idle; only the
  power plant turns it off there. A drive that is ALIGNING or TRAVELING keeps it lit in any mode; a cooldown does not. Landed, it shows
  the maintenance list and stays lit. When the game gives no operator mode, NAV decides, as before. It switches off like an old tube, in 0.6 s: the picture
  falls into a bright line that shrinks to a dot. It comes back with the same flicker as the holo view,
  which switches off the same way (user, 2026-12-23).
- When the game goes, every lit screen switches off like that with its last picture, then shows the start-up text. When the middle
  screen changes page (FLIGHT DATA, DESCENT, LANDING, ...) it flickers for 0.3 s, never in front of PULL UP. None of this
  with reduced motion.
- The holo view stays lit in NAV (user, 2026-12-24, replaces "dark in NAV" of 2026-12-23): the shields drain to 0, the
  shell and the circle of the faces go out, the ship stays alone and the shield figures fade to barely visible. Back in SCM they light up and charge.
- Unknown, unsupported or disconnected is not off: the screen stays on.

## WP37 — power-on self-test (prototype)

- When the cockpit page opens (user, 2026-12-23: like a car's dashboard), every key, caution lamp and SEM lamp lights, and
  the gauges run to 100 %, back to 0, then settle on the real level. The lamps start dark, light for the second the gauges
  stand at 100 %, go out as these fall, then show the real state (user, 2026-12-24). About 3.8 s, once. The screens are dark meanwhile; after
  it they come on, run their start-up text for 4.4 s (a touch skips it), then flicker into their content (user, 2026-12-23).
- It also runs with no game connected. The keys send nothing meanwhile, because what they show is not their state; a touch
  ends the test. Skipped when the system asks for reduced motion.
- On the page only: the LEDs of the VKB devices do not take part.
- **Quantum pill** (user, 2026-12-24; the state behind it corrected in WP41): ALIGNING flashes amber; once calibrated (100 %) and until the jump it says LOCK,
  flashing green, while ENGAGE is available; TRAVELING is steady green. The travel bar is violet like the
  rest of the screen, and turns green just before arrival: the last 5 s, or the last 5 % without an ETA. The screen is
  titled QUANTUM TRAVEL (QUANTUM DRIVE before).
- **Full-height side panels** (user, 2026-12-24): in a ship the top bar covers only the three middle columns (power, flight,
  quantum); the holo panel and HAUL take the whole height. The seven operator mode keys use it: all the same size, four then
  three. In the shorter bar, the first places of the location are cut first, so ARMISTICE always shows. The bar is 73 px high, so that
  the tops of the holo, FLIGHT DATA, QUANTUM TRAVEL and HAUL screens are on one line. On foot: no change.
- **Start-up text** (user, 2026-12-23, "BOOTING UP" at first): while the app has no live telemetry, the screens show only their
  start-up text, the keys and gauges stay dimmed, and the link lamp says WAITING FOR GAME. This includes a game that quits.
  - It reads like a video terminal of the seventies (user, 2026-12-24: a VT100, the Nostromo's screens): 5 x 7 dot-matrix
    letters of our own, as small as the panel titles, typed line by line, then a blinking block cursor. One dim blue phosphor
    on every screen, QT included.
  - Every screen runs "SCFM ROM V5.0 / BOOT SEQUENCE OK", clears, then runs its own lines (`BOOT` in the page): the holo view
    the app's own checks, FLIGHT DATA a long, quick list of flight systems that fills it, QUANTUM TRAVEL its own two,
    HAUL and MISSION the ship's computer. The other screens on foot only wait for the link. A screen that will be dark (QT in SCM) starts up too.
  - On the holo view the states are real: telemetry schema, Game.log, VKB devices found, live link. The other OK are decor.
- **Shield faces** (user's L-21 Wolf, 2026-12-27): the game sends 1, 2 or 4. One = a single bubble: the whole shell and
  ring follow one level, one large figure SHIELD, a hit lights the whole shell. Two = front and rear halves. Four as before.
- **MISSILE** operator key (user, 2026-12-27): lit in missile mode; read only, like STEALTH, as the game (5.0.205) lists no
  action that sets it.
- **LIVE lamp** on its own metal plate at the right of the top screen, which is shorter for it and has the same screwed frame as the other screens (user, 2026-12-27; in the bar since 2026-12-24), lit like the alarm lamps, its name never changes: green = live; amber,
  flashing = waiting for the game or starting up; red = offline, the page lost the app. The panels then keep
  their last content, dimmed. "Passphrase required" keeps the banner in the middle, because it asks for an action.

## WP38 — landing guide and PULL UP (prototype)

Asked 2026-12-23. During an approach FLIGHT DATA becomes LANDING (ground) or STATION APPROACH: two cases,
never both (user, 2026-12-23: a station approach has no altitude). Advice only: nothing is pressed.
`scfm/landing.py`; hub key `landing` (null when there is no approach), `mode` is `ground` or `station`.
Ground means an altitude under 20 km; higher is space, whatever the radar altitude says. The game sends an altitude over
Nyx I but none over Hurston (2026-12-30), where a landing at Lorville was taken for a station. Without one, the air decides
(`scfm/air.py`): a planet's is denser than 0.05 kg/m3, a station has none outside, and every hangar reads 1.199991.

- **Height from the air** (Hurston): metres over Lorville's hangar floor from `atmospheric_density`, within 7 m up to 15 km on
  the one landing and one take-off recorded. It feeds the descent, and the final while the radar sees nothing (ABOVE PAD).
  Over Hurston the radar altitude reads 7.8e10 away from the ground: above 1,000 km it counts as no reading. Other
  planets without an altitude have the final only, from the radar, until their air is measured.

**Station**

- **Approach**: the armistice zone entered from outside (or after quantum travel), or the gear lowered in flight.
  Leaving a station is not one: a hangar lies outside the zone around it, so after a take-off the zone counts as entered
  from outside only once 3 km were flown. It ends at touchdown or out of the zone with the gear up.
- **Distance left**: the game's `remaining_distance_m` when it is given outside quantum travel for this very
  place (never, in every recording up to 2026-12-30: it stops with the jump). Else an estimate, shown with `~`: the way flown on earlier visits from the
  end of the quantum travel, or from the edge of the zone, to the pad, less what was flown since. Kept per
  station under `ways_m`. Its last 8 % is dropped: another pad or another side makes it worthless there.
  On a first visit 23 km from the end of the jump, the shortest of the usual ways (22.9 to 25.3 km in 9 of 12 recorded
  arrivals, 72 at most). Not after a jump given up (over 50 km left), nor to a planet, a moon or a gateway.
- **Screen**: with a distance, the same corridor as over the ground, speed against distance. Without one (first
  visit, last metres) speed and STOPS IN, the distance needed to stop, on a lane ahead. No PULL UP here.
  BRAKE also when PROX is lit and the stop is longer than 150 m.
- Braking is learned apart from the ground's (no gravity), under `stations` in the same file.
- Unverified in game: that a station gives no altitude, that `speed` is relative to it, when PROX lights,
  how far the armistice zone reaches.

**Ground, 1: the descent** (user, 2026-12-23: over a planet, altitude and speed must both be followed; chosen among
speed and altitude tapes, a side profile and an angle display)

- **Shown** from 40 km down to the final, title DESCENT, `phase` `descent`: total speed against altitude, in the same
  corridor, then the altitude and the GEAR lamp. No PULL UP: the terrain is unknown.
- **Descent rate** (user, 2026-12-23): on a small moving scale over the curve, faster is lower, green only where it is on the path, the number on a
  subtle tint of its state, a white mark
  at the rate to fly: the target speed on a way down at 45 degrees (placeholder). SPEED and SINK each have their own word:
  SLOW blue, ON PATH green, FAST orange, then red past what the ship can still stop from.
- **Starts** after 1 s sinking at 10 m/s or more, when that rate reaches the ground within 10 minutes. It ends after 20 s
  without sinking or 3 s of climbing, and under 1,000 m if the radar altitude never came.
- **Altitude** (ALTITUDE) is above sea level. Once the ship has landed at a place, in its armistice zone, the altitude of its
  pads is kept under `pads_m`, and the next descent counts from there (ABOVE PAD). The place is the last quantum
  destination or the current location. Elsewhere nothing is kept: the place may be the whole planet.
- **Limits**: no distance to the pad (the game gives none), so the target counts the height as the whole way to stop, which
  is careful on a shallow way down. Air drag is not counted. Unverified in game: where a quantum travel to a surface
  ends (about 30 km, says RSI support), and what the radar altitude reads high up.

**Ground, 2: the final** (`phase` `final`), title LANDING

- **Target descent rate**: the fastest from which the ship still stops above the ground, counting on 70 % of
  its braking and 2 s of reaction. **PULL UP**: faster than the full braking stops after 1 s, for 0.2 s; it then
  stays at least 1 s. Quiet when landed, below 6 m/s with the gear down, or already braking enough.
- **Approach**: below 2,000 m, descending faster than 3 m/s, with the gear down or the ground less than 30 s
  away, or straight from the descent. It ends at touchdown, above 2,200 m, in quantum travel, or after climbing for 3 s.
- **Braking** is the net deceleration along the descent, over 1 s, best of each descent. Learned per ship class,
  saved in `landing.json` (never from a replay). It starts at 6 m/s2; a better descent moves it halfway, a gentler
  one by a tenth. Cargo and gravity change it, and it is not corrected for them.
- **Radar altitude**: a jump or a gap counts only after 0.5 s; until then the height follows the vertical speed.
- **Screen** (user, 2026-12-23: the curve must say whether the ship is on the right path): speed and target, the
  curve with the ship's trail, then the distance left and the GEAR lamp, which, while the gear is
  up, pulses slowly in amber under 200 m above the ground, then fast in red just before touchdown (under 50 m, or
  6 s away). The corridor to fly in, bright green,
  is 60 to 100 % of the target speed. A band above the curve says ON PATH, SLOW, BRAKE, or PULL UP, which
  flashes and turns the screen's frame red.
- **Curve** (user, 2026-12-23; all three approaches): the way down runs left to right, fast and high on the left, the ground
  on the right. Bands along the corridor, dark beyond: blue too slow, green, orange too fast, red past the limit; pastel,
  except the band the ship is in, which is vivid. Two
  dotted lines meet at the ship (user, 2026-12-24): fine dots behind it, the way flown; white dashes before it (`ahead`), where it
  goes if nothing changes. The aim is to lay the dashes on the green line. They carry on the change of speed of the last 2 s, or of
  the last 0.6 s once the braking has clearly changed, at the present angle, to the ground or to a standstill. A braking is taken to
  ease off as the ship slows, as it does on the green line: a ship that flies the line sees the dashes lie on it down to the ground,
  the last metres at 2 m/s (user, 2026-12-24). A line that reaches the ground still moving says: brake more.
  The words (SLOW, ON PATH, FAST or BRAKE) judge that line, a quarter of the remaining way ahead (user, 2026-12-24): still too
  fast but braking well is ON PATH; at the right speed without braking is FAST. ON PATH is said only when that point is on the
  green line itself, within 5 % of the target speed; elsewhere in the corridor it is SLOW (user, 2026-12-24). In the last 10 m they judge the speed itself.
  The colours of the bands, of the ship's mark and of the numbers say where the ship is now. PULL UP does not depend on it.
- **Limits**: vertical only, no terrain ahead, no pad position. Every constant
  is a placeholder until tuned on dev-mode recordings of real descents.
- The mock flight comes down from 17 km, too fast then on the path, forgets to brake (PULL UP), then lands on target; `--mock trade` flies a
  station approach wherever the UEX place is a station.
  The simulated pilot flies on the green line, so in mock mode the guide keeps its default braking: it learns and loads none.

## WP39 — HAUL panel: keys on metal, screen under them (prototype)

- Like the first section (user, 2026-12-23): HAUL, CONTRACTS, TRADE and DETAILS are physical keys on the plate, with the
  same lamp rule (lit = shown, dark = off, red = not available). The screen takes the rest of the panel, down to the bottom.
- The active contracts and the route's distance and time (in TRADE: the lap's profit and time, or the ledger's profit
  and hold) are on a small display of their own beside the keys; dark glass when there is nothing to say.
- Same on foot.

## WP40 — time left to finish a delivery mission (prototype)

- The MISSION screen says DONE IN "≈ 7 min" for the tracked contract when all its objectives are pickups and drop-offs (user,
  2026-12-27: a courier mission). It is an estimate, in whole minutes, apart from the contract's own deadline.
- `scfm/mission_eta.py`, published as `mission_eta`. In a jump: the game's time for that jump, plus the usual time from its end
  to the hand-over. After it: that usual time, counting down. Otherwise: the usual time of one objective, less the time already
  spent. Each further objective adds one.
- The usual times are learned from the player's own deliveries and saved in `mission_eta.json`; an objective already begun when
  the app started, an abandoned contract or a pause of hours teaches nothing. Before any: 15 min per objective, 5 min after the jump. Both are guesses.
- A route of several jumps is not known: the game gives the current jump only, so the estimate is short until the last one.
- Checked by replaying a real courier flight up to its arrival; the hand-over itself has not been recorded yet.
- The HAUL panel, which replaces MISSION for cargo contracts, does not show it (HAUL is frozen until real data).
- After a reconnection the new log lists the contract with nothing done: the HUD's own count of objectives is used when it is higher.

## WP41 — LOCK, time of the jump, ATMO, change of authority (prototype)

- **LOCK corrected.** On a real jump the game said IDLE during the calibration and for the 19 s it was locked; ALIGNING, with the
  destination, came 0.1 s before the jump. The page waited for ALIGNING, so LOCK and ENGAGE never lit. `quantum.locked` now means
  calibrated (99.5 %) in IDLE or ALIGNING; the calibration left over just after a jump does not count. The mock does the same.
- **Time of the jump at LOCK** (user, 2026-12-27): "≈ 01:24" beside ETA, which does not count down; the live time takes over in the
  jump. The telemetry gives neither time nor distance before it. Game.log gives the route's fuel cost when a target is selected,
  proportional to the distance. `scfm/jump_eta.py` learns per ship class, at each jump: cost per Gm, cruise speed, time; saved in
  `jumps.json`. Nothing before a ship's first jump, for a route of several jumps, or for one too short to compare.
  Checked by replaying one real jump twice: 01:24 said, 01:24 given by the game. Other distances are not verified. A new
  quantum drive in the same ship makes it wrong until its next jump.
- **ATMO lamp** in the header of the flight screen, lit in the air of a planet: `atmospheric_density` over 0.01 kg/m3 (off under 0.005)
  and an altitude, which the game gives only near a planet: a hangar in space has air too. Measured: 0.00007 in space, 0.69 at 5 km,
  1.2 in a hangar. The limits are guesses until a whole entry is recorded. Hidden while landed.
- **Change of authority**: "ENTERING People's Alliance" for 8 s over the speed curve of FLIGHT DATA, never over a figure. The authority
  stays in the top bar, so it is not repeated all the time. Not shown on the landing screens.

## WP42 — What Game.log announces: ship delivery, restricted area, impound (prototype)

`scfm/gamelog/notices.py`, published as `notices`, from new lines only (never from the log's past). Telemetry gives none of it.

- **Ship delivery**, on foot, in the ENVIRONMENT screen: SHIP ARRIVING with six steps, then SHIP READY for 90 s. The elevator that
  starts down within 2 s of the request is ours; others are logged too, some under the same name, so "open" counts only after
  "raising". Replayed on the real log: 5 deliveries of 5, 53 to 58 s. In 2 other requests no elevator was logged: nothing is shown.
  Known for one small hangar only.
- **Restricted area**, in a ship: the IMPOUND lamp beside DOORS flashes red. Seen once, 30 s before the impound, so no countdown.
  It goes out on "Leaving Restricted Area", at the impound, or after 5 min; how it ends after a real exit is not known.
- **Impound**, on foot, in the same screen: SHIP IMPOUNDED with the reason, for 60 s. Seen once.

## WP43 — Earnings of the session by mission type (prototype; user, 2026-12-27)

On foot, an EARNINGS screen under JURISDICTION: the wallet (moved there), what the missions finished in this game session paid, then
one row per type: count and amount, best first (more than three types: the last ones are added up as MORE).

- **The game says the amount nowhere**: no "Awarded … aUEC" line in the real Game.log (WP7 relied on it, so every "earned" figure of
  the app stayed at 0), and no reward in the telemetry. `scfm/gamelog/payments.py` gives a finished mission the first rise of the
  wallet, from 5 s before its line is read to 30 s after. Those times are guesses: no payment was recorded yet. The
  earned figures of FLIGHT DATA and HAUL are corrected by the same source.
- **"≥" or "—"**: a mission that ended before the app started, or whose payment was not seen. Nothing is saved.
- **Limits**: a sale made in those seconds is taken for the payment; two missions paid in one movement: the second has no amount.
- **How they ended** (user: "a counter of missions completed, failed and abandoned"): three counts above the types, of the
  missions accepted in this game session. Only completed ones are in the real recordings: the words the game writes for a failed or
  an abandoned one ("Fail", "Abandon") are not confirmed; an ending in unknown words counts as failed.
- **Type**: the pilot's choice, else the title, else the contract's name, else OTHER. A new game launch starts from zero.

## WP44 — The quantum target before the jump (prototype; user, 2026-12-27)

"I have a target and the QT says no target", then "the target only shows when I jump". In the real recordings the game says IDLE with
a target chosen, names it 0.1 s before the jump, and calibrates only while the nose is on it.

- **Pill**: TARGET SET when a route was chosen in the map (Game.log), ALIGNING while it calibrates, LOCK as before. Otherwise IDLE,
  no longer NO TARGET: a target taken in the HUD and not yet faced is in neither source.
- **Name**: `scfm/jump_eta.py` learns it at the first jump, by ship class, with the start and the route's cost (89,285 and 89,283 for
  the same trip in two sessions), and by the point's number on one game server (below). Shown from the selection on. Two places at
  the same cost (0.01 %) from the same start: no name. First time to a place: no name before the jump, as before.
- **Base on the ground** ("QT to a ground base does not show the destination"): the telemetry names only the planet ("Nyx I" for a
  jump to Devera's Square). Game.log says "surface location" with the base's number, and names some forty bases with their numbers
  as the ship comes near the planet (`InitializeSlotMetadata_Success`, 9 s before the arrival). From then on the base's name
  replaces the planet's, also in the missions' destination. Until then: "Surface base", and "Nyx I · surface base" in the jump.
- **List of places per game server** (user, 2026-12-30: "the app creates its own referential, server - id - name, other info later,
  loaded on startup with a file per server"): `scfm/places.py`, `<cache>/places/<server>.json`. The numbers belong to the server
  (shard) named in Game.log's `Join PU` and `Update Shard Id` lines: two runs on one server, 37 min apart, had the same 115 numbers;
  five servers all had others. Learned from the bases listed near a planet, the planets as they load (`Planet '…' (entity …)`), and
  the telemetry's name at a jump. A base is then named from its selection on a server where it was seen before. Not known: whether
  the numbers last over days or a server's restart (a stale one would match nothing), and whether a planet is selected by the number
  it loads with. Each place is an object: later facts go beside its name.
- **Corrected with it**: a base was also named by its route's cost, but all the bases of a planet cost the same fuel from afar, so
  another base's name could show before the jump. Bases now go by number only, and routes saved before are not read.
- **Landed there** (user, 2026-12-29): on the ground the telemetry still names only the planet. `scfm/base_place.py` adds the base
  to the place on the top display (`base`) when the chosen jump was to a ground base, Game.log said the drive arrived, and the ship
  landed within 10 min. Another jump, another place in the telemetry, or more than 60 s in the air ends it. Seen on one trip only.
- **Target not chosen in the map** (user's trip, 2026-12-30): neither jump wrote "Player Selected Quantum Target", nor "Arrived". The
  second one had "Player Requested Fuel … to destination <number>" 12 s before. That line precedes every map selection too, with the
  same number, but also comes from only looking at targets: so it names the target once a jump starts within 60 s, unless a route was
  chosen or the telemetry names something else than a planet. Seen for one jump.
- **Arrived without the log's line**: the jump ended with less than 10 km, or 1 %, to go. The 11 completed jumps recorded ended at
  2 km or less, or with the distance gone. A jump that follows within 2 min keeps the base as its target: the trip of 2026-12-29
  was one route in two jumps, 33 s apart.
- **Short hops** (user, 2026-12-30: the target's name went away as the jump started): around one planet the fuel no longer follows the
  distance. Two recorded hops went .37 and .47 of the distance their fuel stands for, so they looked like another target. Under
  0.01 Gm a quarter of it is enough, and a hop no longer changes the rate a long jump taught (`far` in `jumps.json`).
- **Hubs in parts**: the mission said Covalex Main Site Q3MF14, the jump went to J6IT41. The log types them `…_hub_002_sublocation_002_storage`
  and `…_hub_002_core`; the mission's marker is 958 m from the core, and the box was delivered there. `PlaceBook.hubs()` gives each
  part its core (same kind of hub, numbers within 500), published as `hubs`: one stop for the shared missions, their order and "here".
  The names shown stay the game's. Known only once the parts are listed, near the planet or on a server seen before.
- **The game's own place numbers** ("Update Inventory Location"): Levski is 3723364946 on five servers. Those written while the ship
  stands at a base are kept as `locations` in its server's file, to see whether a base has the same on another server. Not used yet.
- **Limits**: a target taken in the HUD after a route was chosen in the map may show the route's name. A target chosen before the
  app started is not known until it calibrates.

## WP45 — Every mission seen, until it ends (prototype; user, 2026-12-27)

- `scfm/mission_book.py` keeps each mission seen in Game.log or tracked in the telemetry until the log
  writes its end (completed, failed, abandoned) or the pilot clears it. Published as `open_missions`, saved
  in `<cache>/open_missions.json` (titles, places and mission ids only; never from a replay).
- Why: the log starts again with each game launch, and the telemetry gives the tracked contract only.
- **Back in the universe** (user, 2026-12-30: "missions should clear, like in game"): the game writes "Contract Accepted" again,
  with the same mission id, for each mission it still has (recordings: after a crash, 2026-12-28 17:42, and a reload, 2026-12-27
  14:35). Otherwise it lists nothing and those ids never come back (2026-12-27 09:44 and 11:31, 2026-12-30). The server seems to
  decide, not the time away: kept on the same shard after the crash, gone after 17 minutes on another one (2026-12-27). So,
  60 s after the universe is loaded, a mission not listed since `Join PU` is taken off, here and in HAUL, and counts neither
  as failed nor as abandoned. The tracked one stays. Both recordings had one mission open: with several, one that the game
  would not list comes back with its next log line.
- MISSION panel: the others under the tracked one, with what comes next and the pickups and drop-offs done.
  One thin line each, with six green progress squares (the count is beside them). Dim title: not seen yet in this game session.
  CLEAR brings, for 8 s, touch-size ✕ keys (one mission) and CLEAR ALL (all but the tracked one).
  A cleared mission comes back if the game tracks it. While HAUL replaces MISSION, the list is not shown.
- "New Objective" texts that are not hauling legs are read for this list only. The log ends hidden phases,
  not these objectives, so they have no count and the last one announced is shown.
- Items: `<SMarkerHandler_Hauling::OnItemRegistered>` names each thing to carry with its pickup and drop-off
  objective. For the tracked mission they replace STOPS: name, ↑ pickup, ↓ drop-off, ticked when done. The
  places and the good names come from the "New Objective" texts, which the game does not always write; else
  the item's class name is tidied up. Entity ids are neither published nor saved. Between missions with the
  same title, the count of objectives then the words decide; if two still fit, no item is shown.
- The tracked mission takes two lines (title, deadline, DONE IN; giver, progress), then one line per item. The
  objective is written only when no item says it already. The hold is in the header.
- Same places (`shared`, what `mission_route` links): another mission still has something to pick up, or to drop off,
  where the tracked mission still has a step to do: a place goes once that step is done (user, 2026-12-30; before, a pickup
  counted until its drop-off). On the item, +n counts them. A
  place the game did not write flags nothing.
- **Order (WP46, `scfm/mission_route.py`, `mission_route`):** the tracked mission and those flagged get one
  order of stops: the shortest way through every pickup and drop-off left, each pickup before its drop-off,
  from the station the player is at or was last at. A round number on each stop left of the tracked mission's
  items, and on each mission for its next stop (number 1 filled, see Common places). The tracked mission may not be number 1:
  another pickup can come before its drop-off. The others are listed in that order, then those not on the way.
- Distances come from UEX. Off, down, or a place it does not know: the order with the fewest stops, in dashed
  circles. Pickups and drop-offs without a known place have no number. At most 8 places and 16 steps. The hold
  is not taken into account. HAUL and its route are unchanged. Not tried in the game.
- Limits: a mission that ended while SCFM was closed, in a log since replaced, stays until cleared. A
  contract accepted again under another id with the same title and stops takes the old one's place. Whether
  an id survives a relaunch, and the words of a failed or abandoned mission, are not verified.

### Common places (user, 2026-12-30)

- **Shown:** every place left to go to that two open missions share, tracked or not, a pickup of one and a drop-off of
  the other included; on the tracked mission's items, `+n`.
- **One signal for where to go: the stop's number** (user, 2026-12-30; it was a number, amber and cyan at once). Number 1, filled in
  cyan, is the next stop: where the player is if something can be done there, else where they are flying to in quantum, else the
  first of `mission_route`. The stops after it are 2, 3… in grey, under a line. The same number is the same place. Green is only
  for what is done, amber for warnings. A drop-off whose goods are not picked up yet does not make a stop.
- In the list, one line a mission, at its next stop: ↑ / ↓ for what to do there, the number, the place (the order of the tracked mission's items), and at number 1 only the goods left to move
  there, in short ("Food Supplies" is "Food"), as many as fit and `+n` for the rest. Without an order, no number, last in the list.
- **The place of a stop** (`Tracker._where`), in this order: the words of its objective when announced; its words when
  finished ("Objective Complete: Collect … From …", written over two lines); the telemetry's objective for the tracked
  mission ("Deliver … To …"), when one stop only can be meant; the name of another stop at the same spot, even of a finished mission;
  last, where the player was at the pickup, which on the ground is only the planet.
- **Same spot:** the objective's marker gives a position in a zone. Two within 500 m in the same zone are one place. Measured on
  three couriers: 100 m at most inside Covalex Main Site Z4FV27, 2.3 km to the next. A stop marked in two zones links them.
  A spot where two missions meet and that nothing names is "Unnamed place n".
- "Campsite" is the name of many places: numbered, and compared by position only.
- Replayed on the user's log of that day; not tried in the game. Positions are kept in memory only: after the game restarts it writes the
  markers again. HAUL does not use these places.

## WP47 — Loading and unloading with the freight elevator, in HAUL (prototype; user, 2026-12-28)

One line, on the row of the hold figure just before it (user, 2026-12-30; it was under the hold bar), from `Game.log` (`scfm/gamelog/cargo_lift.py`, published as `cargo_lift`). Measured on
two real Covalex hauls from Levski (6 and 400 SCU); other stations may name things differently.

- **Elevator:** going down, below, coming up, open. Many are logged, other players' too, some under the same name.
  Ours is the one that starts within 6 s of the kiosk being used (measured: 1 to 4.3 s), and only the next step of its
  own move counts. Two players using kiosks of same-size hangars at the same time can still be confused. It is dropped
  after 20 min, or once the ship has been in the air for 2 min (a hop inside the hangar took 64 s).
- **At the pickup:** `FillUnstowRequest`, then within 1 s the pickup objective: INPROGRESS = more to call, COMPLETED =
  all called. The line shows the number of loads called and which of the two;
  "all called" goes once the ship has left. The game gives neither the SCU of a load
  nor what is put in the ship: **all called is not all on board**. The hold figure, as before, counts the cargo
  as loaded once all of it is called. A kiosk used for
  something else moves no pickup objective and is not a load.
- **At the drop-off:** delivered / total with a bar, for the cargo partly delivered. The number is the tracked
  contract's objective text, which the game updates within 5 s of the elevator reaching the bottom.
- **After a crash** the loads called are kept in `<cache>/loads.json` (mission ids and times), until the mission ends.
- The log announces a drop-off once, at 0, and never counts again in 5.0. The tracker now keeps the telemetry's count
  for a contract it knows from the log too, unless two drop-offs fit it (two contracts alike). Before, HAUL stayed at 0.
- Real hauls did not open HAUL: their `Generic` tag hid that they are cargo. Fixed in the tracker (WP7).
- CONTRACTS has no spare line and does not show it.

## WP48 — More from Game.log and the telemetry (prototype; user, 2026-12-29)

Published for the cockpit. Measured on the recordings of 2026-12-27 and 28; nothing here is saved.

| Key | Value | From |
|---|---|---|
| `quantum.blocked` | null, `obstructed`, `failed` | the "destination is obstructed" notification; `QT Abort Reason Prep Failed` (`scfm/qt_blocked.py`) |
| `quantum.detour` | bool | `Found Obstruction while Routing - Routing Around`, between a target and its cost |
| `quantum.fuel_need` | null, share of a full tank | the route's fuel cost / the units per Gm of this ship (WP41) × its fuel per Gm |
| `notices.queue` | null, `{place, wait_s}` | "Joined hangar queue." and the line after it |
| `notices.monitored` | bool | "Entered / Exited Monitored Space" |
| `notices.destroyed` | null, reason | `Vehicle Destroyed`, our ship only |
| `notices.claim` | null, `sent`, `accepted` | `Claim request sent`, `RmTokenResponseClaim` |
| `session` | `{deaths, blueprints, spent_auec}` | `scfm/session.py` |
| `server_health` | null, `ok`, `slow`, `bad` | the server's frame rate (`scfm/server_health.py`) |

- **Refused jump:** 60 s after the last such line, or at once when the drive aligns or travels, a new target is taken,
  or on reset. A failed preparation under an obstructed destination renews that one.
- **Fuel need:** only for the selected route while the target is set or locked, and after this ship's first jump. Two
  real jumps of near the same cost: 89138 units burnt 9.1 % of the tank; 89283 units read 9.9 % (from a full tank).
  The meter (`scfm/qt_fuel.py`) now keeps a jump whose distance goes missing in the last frames of the arrival.
- **Queue:** ends with "Hangar Request Completed", on landing, or 30 s after the announced wait (120 s without one).
- **Monitored:** the exit is often missing, so it also ends when a jump starts, when the telemetry's jurisdiction
  changes (not within 2 s of the entry, which is told along with a new jurisdiction) and on reset. False means "not
  known to be monitored".
- **Destroyed:** other players' ships are logged too. Ours are those whose controls we released, or that we piloted in
  a fatal collision; in the one real crash the three lines shared a second, so a destruction not matched yet is held
  2 s. Shown 60 s. Ids in memory only.
- **Claim:** sent for 30 s at most, accepted for 60 s. The log does not say when the ship will be ready.
- **Deaths:** `GAME_EVENT_TYPE_ACTOR_DEAD` events, read on every frame (requirement group `EVENTS`; without it they
  are not counted). **Blueprints:** also from lines written before SCFM started, oldest first. **Spent:** every fall of
  the wallet between two known balances: purchases, fees, claims, cargo. What moves while the balance is unknown is
  missed. All three restart with the earnings' session.
- **Server health:** slow under 6 fps, bad under 3, once that lasted 15 s; ok again after 15 s at 6 or more (on 4.4 h of
  recordings: 6 changes, against 56 with 5 s). Null without a reading for 5 s (the game's debug display is off) or without a live link. Works with dev mode off.
- **On the QUANTUM gauge** (user, 2026-12-29): the selected jump's need takes the place of the next leg (WP23) in the
  hatched slice, which blinks until the jump starts, then stays steady and shrinks. Not enough fuel: no blink, the
  whole level is striped red and the display under it reads "THIS JUMP n% · REFUEL"; the figure on the QUANTUM TRAVEL
  screen then goes, as the display gives it.
- **On the cockpit:** the refusal takes over the QUANTUM TRAVEL pill, never during a jump; the fuel need and DETOUR
  share the destination line. SERVER is a lamp beside LIVE, VTOL one beside ATMO. The queue is laid over the speed curve,
  the landing path or the totals once landed, never over PULL UP. MONITORED follows the jurisdiction in the top bar,
  which keeps only the current place when it is short of room. On foot: SHIP DESTROYED, the claim, MONITORED, and SPENT,
  DEATHS, BLUEPRINTS under EARNINGS.
- **Same height for every alarm** (user, 2026-12-29): G-SAFE, IMPOUND and DOORS are as tall as the ten lamps under them. The room
  comes from the quantum key: 50 px instead of 66.
- **G-SAFE, in ALARMS** (user, 2026-12-29): amber when G-Safe is off in flight, not while landed, boosting or in
  quantum, when the game turns it off itself. Red with a fast blink when it is off and the load stays at 6 g or more
  for 0.5 s, boosting included; out under 5 g. The game sends neither the pilot's G resistance nor a blackout: 6 g is a
  choice (4 times, 5 s in all, on the recordings), not the pilot's limit.
- **MISL** (user, 2026-12-29): amber blink for a minor warning, red for a major one, fast red when the game says major
  and flashing. The game gives no distance. No missile was ever recorded: how the levels follow its approach is unknown.
- A failure in any of these is logged and costs neither the LEDs nor the rest. Mock mode shows each state.

**Unverified in the live game:** all of it has only been replayed. The hangar queue was only ever seen at place 1;
one real death, one destroyed ship of our own, accepted claims only (no refused one); the obstructed and failed
lines on one client; the jurisdiction rule against a real monitored zone.

Not built: the Hull's arms from the log (only the retract command was ever seen); the time until a claimed ship is
ready (not in the log); mission boxes (WP45).

## WP49 — The bases' layouts from the player's own game files (first part; user, 2026-12-30)

Goal: the base selected as the target, drawn in 3D on the QT screen (a test view of Shubin Hub MGB-229 was shown and
liked; the choice "from my game files" is the user's). This part only reads the data; the drawing is the second part, below.

- `scfm/gamedata/archive.py` finds one entry in `Data.p4k` by searching the directory as bytes, 4 MB at a time, in both
  known layouts (ZIP64 "v1", and "v2"). Layouts from StarBreaker and unp4k (MIT), own code. **An encrypted entry is
  refused; SCFM holds no key.** Whether `nyx1.socpak` is encrypted is not known yet.
- `cryxml.py` reads the game's binary XML; `bases.py` walks sectors > clusters > bases > tiles (tree found by
  starorg-lab) and keeps the named bases with a landing pad: position, largest pad, and per block its kind, nominal
  size, metres east and north, and angle. The files give no outline or height.
- Read once per patch, in a thread, when the game is found; kept in `<cache>/game_bases.json`, never shipped or
  committed; it leaves the PC only when the player's own computer asks for it in dev mode (`scfm.dev bases`, `files`,
  `file`; user, 2026-12-30). The app log says `game files: N bases read in S s`, or why there are none. Not in the demo or a replay.
- Made-up archive of 1.3 million entries on the Mac: 0.15 s (v1), 1.0 s (v2). Not measured on the gaming PC.

### Second part: the target base in 3D on the QT screen (user, 2026-12-30)

- `scfm/gamedata/terrain.py` reads the planet's height picture (`nyx1_elev.dds`, not encrypted, one point per 1.5 km) with the
  layouts and keeps 41 x 41 heights around each base (30 km each way). The picture has no scale: it is fitted on the
  bases' own altitudes, and left out when they do not agree with it. Same cache, same rules: never shipped.
- Drawn **on approach only** (user, 2026-12-30): from the arrival at a base to the landing. While a target is chosen, aligned on
  or travelled to, the screen is as before. `quantum.approach` is the name of the base, `quantum.base` the one to draw: a part of a hub
  is drawn as its hub. The page asks `/api/base?name=` once per base. No layout: no view.
- The view lies behind the text, without the drive's rows; only the way out (EXIT, below) shows, in a climb. Blocks have their nominal size, guessed heights; the ground is drawn three times as high.
- **Pads** (user, 2026-12-30): green when the ship's longest side is no longer than the pad's nominal size, red with a cross when it is,
  plain when the ship's size is not known. Sizes: `longest_side_m` in `scfm/data/ships.json`, from api.star-citizen.wiki
  (`tools/build_ship_table.py`); 290 of the 298 ships compared agree with the game's own file, the other 8 are longer in the table. An edition
  has its base ship's size. Green says that the ship fits, not that the pad is free: the telemetry does not tell. The usable part of a
  pad is not verified by a landing.
- **Zoom** (user, 2026-12-30): from the base in its hills in to its pads, 4 s there, out again, 2 s, and so on. 6 s each way: compared at 4, 6, 8 and 12 s;
  at 4 s the picture grows by up to 122 % a second (70 % at 6 s), at 8 and 12 s the pads are too small to read for 10 and 14 s of a cycle (8 at 6 s).
  With reduced motion it stays at the pads.
- **Ahead is up**: the view turns with the ship's heading, and its far end comes closer as the ship descends. The recordings show the
  heading live only near a planet (where the game gives an altitude); far away it stays at its last value, so the view keeps north up or its last
  direction there. The telemetry gives no ship position, so the ship is not drawn on it.
- Drawn again only when the heading or the distance changed: 20 times a second while it zooms, 5 while it stays; 1 to 4 ms each on the Mac. Not measured on the gaming PC.
- From the arrival at a base to the landing the screen is called **APPROACH TARGET** (user, 2026-12-30), without the drive's
  IDLE; a new target, a jump or the landing ends it.
- Dark in SCM and replaced by MAINTENANCE when landed, as before.
- **EXIT ATMOSPHERE** takes over the pill, like OBSTRUCTED, when a target is set and the ship is too low to calibrate (user,
  2026-12-30). The game says it in its HUD only. In two descents over Nyx I the calibration stopped for good at 9,006 and
  9,029 m: the limit is 9,000 m there, and nothing is said over a planet whose limit is not known. "Too close" is not
  detected: no recording holds a case.
- **EXIT** takes the ETA row under that limit, with a target or in a climb of 10 m/s or more (user, 2026-12-30): the time
  left, the height left, and the bar filling up to the limit. From the climb of the moment, averaged over about
  1 s (the total speed would count level flight), and its change, taken to fade over 3 s. On the one recorded climb: 2.5 s
  off on average, 6.4 s without the change. The G meter gives the same gain but no direction, so braking would read as
  speeding up. The air density follows the altitude exactly on Nyx I (0.435 at 9,000 m): it adds nothing there.
- **Hurston** (user, 2026-12-30: no time in a climb from Lorville): the game sends no altitude there, only the density of the air.
  One over the density follows the height in a straight line, 3.4e-5 a metre over 13 km. The drive stopped calibrating at 1.18 kg/m3 in
  the one descent recorded, about 10 km over Lorville, and a jump from 1.00 worked: 1.18 is the limit used, to be confirmed by a second flight.
  Nyx I's is 0.435, so each planet needs its own. Not known: ArcCorp, Crusader, microTech and Pyro's planets.

### Time to lock, heading in space, reputation (user, 2026-12-30)

- **JUMP IN** (user, 2026-12-31; it was LOCK IN, the calibration alone) takes the ETA row from the first of spool, calibration or
  cooldown until ENGAGE lights (`scfm/lock_countdown.py`): the longest of the three, which run together. None of 17 recorded jumps
  began before all were over. The spool is steady: 7.2 s in the Hull B, 5.8 s in the Intrepid. The cooldown gives no progress: 9.5 s
  from its start in 7 of 10, 11.3 and 11.9 s twice, 6.1 s once; past 9.5 s it stays at 1. Shown with a target only.
- **The calibration** counts in whole seconds, never going up within one, and waits while the ship is off target. The bar fills at 20 % a second: every uninterrupted calibration
  recorded (Intrepid, Hull B) took 5.0 s. Against 33 recorded ones: 0.5 s too long at the median, at most 1 s in 95 % of the readings.
- **No heading in space**: the game leaves it at its last value there, so the tape is hidden when it gives no altitude.
  The place stays empty: nothing moves.
- **Reputation**: neither the telemetry nor Game.log says anything of it. The log gives the id of a contract, and `Data\Game2.dcb`
  (not encrypted) what that contract is meant to give when completed. `scfm/gamedata/datacore.py` reads the file (version 8,
  another one is refused), `reputation.py` keeps `{contract: [[name, amount, kind]]}` in `<cache>/game_reputation.json`, once per
  patch, after the bases. The file (357 MB) is read as it is unpacked, without a copy on the disk (user, 2026-12-30): its tables (65 MB) are
  in memory for that moment, and 1 MB of the rest. 2,536 contracts. On the Mac, from an archive rebuilt with the real
  file: 0.3 s, 160 MB of memory at the most, for that moment. Not measured on the gaming PC. Same rules as the bases: never shipped or committed.
- Shown on each open mission (the company's amount; on the tracked one and the contract cards the guild's too), and by company and
  guild for the completed missions of the session, on a small on-foot screen under ENVIRONMENT. It is there only with something to show, and gives
  its place to the impound and ship notices.
- These are the listed amounts, not what the game really gave: not compared with the mobiGlas; a shared contract may give less.
  Left out: contracts whose amount the servers work out, and what a failed or abandoned mission costs. The current standing is not in any
  source found.
- **Minutes on each mission** (user, 2026-12-30): a clock and the whole minutes since it was accepted, on the tracked mission, the other open
  ones and the contract cards. From the time Game.log gives the acceptance, so it is right when the app starts later; time out of the
  game counts too. Nothing when the acceptance was not seen.

### The stations of a contract between two systems (user, 2026-12-30)

- Such a contract ("Direct Bulk Shipment", `HaulCargo_AToB_Interstellar_…`) has no text for its pickup, and "Stanton System" for each
  delivery: HAUL had no pickup, a card for a whole star system and no route. Game.log gives each marker's zone (the planet's
  number, named by `scfm/places.py`) and its position in metres from the planet's centre.
- `scfm/gamedata/stops.py` reads the stations in low orbit and the cities of Hurston, Crusader, ArcCorp, microTech, Bloom and Terminus
  from the planets' files, once per patch, into `<cache>/game_stops.json` (same rules as the bases). A marker within 5 km of a station,
  or 12 km of a city's origin, has its name. Checked on two contracts: from afar Ruin Station is at the same position; once the player is close the
  marker is at a dock, 1.9 to 2.8 km away (Baijini Point, Ruin Station); Lorville is 9.1 km away (the port).
- Used only where the game gives no place, or only a system; a place it names is kept. Not covered: stations at the
  Lagrange points and the gateways. There the game's words stay.
- From afar a marker can be in the station's own zone, a number without a name (Baijini Point, until the player was there). The number is learned
  when the same marker is also given from the planet (`scfm/places.py`, kind "station"), so the next contract on that server has the name at once.
  At the first visit "Stanton System" stays until then.
- In an `AToB` contract all pickups are one station and all deliveries another: any marker names them. With one pickup known, every delivery comes
  from it; once the game lists several, `pickup_<id>_3` loads what `dropoff_<id>_3` delivers. Seen on a contract with four of five loaded: the
  fifth stays to load, and the route goes back for it.
- **Part deliveries** (user, 2026-12-30): the log announces a delivery once, at 0, and then only its completion. The count in between ("8/168") is
  only in the telemetry's current objective: one line, of the tracked contract. Near the station it says "Baijini Point" or "Teasa Spaceport"
  where the log said "Stanton System": the goods and the total then tell the delivery, and the place names those without a station yet.
- The route starts from a gateway too: UEX adds the system to its name, "Pyro Gateway (Nyx)". No flight time between two systems.
- **Jump gates** (user, 2026-12-30): a stop in another star system has a violet line above its name: the gate to fly to, a tunnel, the
  gate it comes out of ("Stanton GW", "Pyro GW"). The gates are UEX's gateway stations with a counterpart on the other side, the way with
  the fewest jumps (`_jumps` in `scfm/haul_route.py`). A jump already made goes away with the star system the player is in.
- **Free space in the bar** (user, 2026-12-30): in HAUL the free space is written in the empty end of the hold bar. Where that end is under
  52 px, or with more to carry than the hold, it stays at the left of the row above.
- **No repeated capacity** (user, 2026-12-30): with an empty hold the free space at the top left and the room before loading in the next stop's
  card are not shown: both are the capacity, already in "66 / 512". They come back once there is cargo aboard; a load that does not fit always shows.
- **In the jump tunnel** (one failed and one completed passage, Nyx to Pyro): the telemetry has no field for it, and nothing says that the
  jump point opens. Quantum stays IDLE and the place stays the gateway. Both passages began with a jump of the G reading to 203.94, 31 s before
  the ship was thrown out, a minute before the way out of the other. The failed one read about 1,250 m/s and 20 g, and ended 25 Gm away with the system alone as the place. The way out shows
  at once: the first place becomes "Pyro System", then "Nyx Gateway". Nothing is shown for the tunnel itself.

### Fuel levels the game stops sending (user, 2026-12-30)

- In two of the three jumps of that session the game cut the engines 6 to 7 s after the start and stopped sending both fuel levels;
  they came back 18 s after the arrival. None of the 8 jumps of the earlier recordings did it. Same thing just before the failed passage.
- HYDROGEN and QUANTUM then keep the last level in grey, for the same ship only. The next level sent brings the colour back.
