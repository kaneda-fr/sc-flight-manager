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
