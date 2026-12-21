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
| Instruments | `speed`, `altitude` (optional), `vertical_speed_indicator`, `heading`, `g_meter`, `boost` (engaged, reserves) |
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
  `GetMonitorInfo` for geometry, `EnumDisplayDevices` for the monitor name; other OSes: none).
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
  loaded_scu, over_capacity, log: [{at, delta, loaded_scu, where}] (last 10)}`; it follows
  the last ship the player was in. `POST /api/cargo` (same JSON/CSRF guard as the other
  POSTs) takes `{op: "load"|"unload"|"set_loaded"|"set_capacity"|"clear_capacity", scu}`;
  `scu` is finite, 0–100000; loaded never goes below 0; 409 when no ship is known yet.

## WP6 — V2 sci-fi cockpit screen

Port the V2 mockup (Claude Design board "V2 · Sci-fi cockpit") into
`scfm/ui/static/cockpit.html`: chamfered MFD panels with corner brackets, grid and scanline
overlay, radar shield ring, segmented gauges, quantum arc trajectory, backlit caution
tiles; reduced motion stops the animations. No external fonts or CDN: system font stacks.

- **Ship view** (seated): MFD-01 Ship, MFD-02 Power, MFD-03 Flight + Quantum, MFD-04
  Cautions + controls, MFD-05 Mission & Cargo (contract title, giver, deadline countdown,
  current objective, stops, done/total; hold bar loaded/capacity with load/unload buttons
  and capacity edit).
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
None otherwise). Each stop gains `scu`; the contract gains `scu: {deliver, collect}` summed
over its stops (each `{done, total}` or null), or null when no stop counts SCU. The screen
shows SCU delivered / left with a bar, SCU collected, and the SCU of each stop.

Not used yet: `Game.log` holds the real mission type as a tag
(`Missions.MissionType.<Type>`, any game language) and every objective of a mission. A
reader for it would replace the title guess; it is a separate source from telemetry.
