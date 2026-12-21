# Phase A — telemetry → LEDs: implementation plan

Design: [2026-11-28-sc-flight-manager-design.md](2026-11-28-sc-flight-manager-design.md)
(§4 architecture, §5 state model, §6 LED policy). Rules for contributors: [AGENTS.md](../../AGENTS.md).
This plan **supersedes the §6.4 table** of the design doc where they differ; §6.4 now points here.

**5.0 update (2026-12-21):** the [compatibility review](2026-12-21-5.0-pu-review.md)
and updated main design supersede this plan's original transport/fuel assumptions.
The LED policy below remains the current policy; the quantum UI is an additional reader.

Data flow, one direction, no render loop:

```
gRPC frame ──► telemetry/ ──msg──► state/translate ──ShipState──► state/StateStore (latches)
                                                                      │ snapshot(now)
                         status page ◄── hub ◄── policy.evaluate(state, page) ──► LedSet
                                                                      │ to_configs
                                                                 vkb LedWriter (diffs)
```

The protobuf message never leaves `telemetry/` + `state/translate.py`.

## Work packages

| WP | Owner | Files (exclusive) | Depends on |
|---|---|---|---|
| 1 Telemetry client + recorder | agent | `scfm/telemetry/**`, `tests/test_telemetry_*.py`, `pyproject.toml`, `uv.lock` | — |
| 2 State model + LED policy | agent | `scfm/state/**`, `scfm/policy/**`, `scfm/schema/requirements.py`, `scfm/schema/verify.py`, `tests/phase_a_schema.py`, `tests/test_state_*.py`, `tests/test_policy_*.py`, `tests/test_schema_verify.py` | — |
| 3 Wiring | agent, after review of 1+2 | `scfm/app.py`, `scfm/supervisor.py`, `scfm/core.py`, `scfm/ui/**`, `tests/test_core.py`, `tests/test_ui_*.py`, `tests/test_supervisor.py` | 1, 2 |

## WP1 — `scfm/telemetry/`

- `client.py`: `TelemetryClient(pool, on_frame, on_link, target="127.0.0.1:2942", *, sleep=asyncio.sleep, clock=time.monotonic)`.
  - Message classes from `scfm.schema.pool.message_class`. No codegen: call
    `channel.unary_stream("/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream",
    request_serializer=Req.SerializeToString, response_deserializer=Resp.FromString)` on a
    `grpc.aio.insecure_channel`. Send a default request with Bearer passphrase metadata;
    use the installed descriptor for the request shape.
  - `async run()` loops forever: connect, stream, call `on_frame(msg)` per frame.
  - Link state, reported through `on_link(state)` on change only: `"down"` (no connection /
    stream failed), `"waiting"` (no fresh frame for `stale_after=1.5 s`), `"live"` (fresh frame),
    or `"auth_required"` (wait for new credentials). 5.0 sends header/game frames in menus.
    Staleness uses a timer and, where verified, increasing header sequences.
  - Reconnect with exponential backoff 0.5 s → 10 s cap, reset after the first frame.
  - `stop()` cancels cleanly. Never raises out of `run()` except `CancelledError`.
- `recording.py`: `Recorder(path)` writes JSONL, one line per frame:
  `{"t": <seconds since start>, "frame": json_format.MessageToDict(msg, preserving_proto_field_name=True)}`.
  `replay(path, pool) -> iterator[(t, msg)]` parses back with `json_format.ParseDict`.
  Field *names* only, so recordings survive renumbering.
- Dependency: `uv add grpcio` (runtime). Nothing else.
- Tests: a real in-process `grpc.aio` server on `127.0.0.1:0` built with
  `grpc.method_handlers_generic_handler` + `unary_stream_rpc_method_handler`, using the pool
  from `tests/schema_fixtures.make_files()` (it has the service and response). Cover: frames
  delivered; link `down → waiting → live → waiting` (stale) and back; reconnect after the
  server stops and restarts; backoff growth and reset with an injected `sleep`; recorder
  round-trip. Keep each test under ~2 s.

## WP2 — `scfm/state/` and `scfm/policy/`

### Tri-state (`state/tri.py`)

`Known(value)` (frozen dataclass), and singletons `UNKNOWN`, `UNSUPPORTED`. Helpers
`is_known(x)`, `value_or(x, default)`. Nothing ever collapses `UNSUPPORTED` into a value.

### `ShipState` (`state/model.py`), frozen dataclass, every field tri-state

| Field | Source (all under `sc.game.telemetry.v1.`) | Normalisation |
|---|---|---|
| `is_landed` | `VehicleFlightState.is_landed` | bool |
| `gear`, `transformation` | `VehicleFlightState.gear` / `.transformation` (optional) | `HasField` false → `UNKNOWN`; enum → short name `"RETRACTED"`…; `UNSPECIFIED` → `UNKNOWN` |
| `radar_altitude` | `VehicleFlightInstruments.radar_altitude` | `0.0` or `≥ 1e38` → `UNKNOWN` (§2.6) |
| `hydrogen_fuel` | `VehicleFlightInstruments.hydrogen_fuel` | Implicit presence: `0.0` → `UNKNOWN` |
| `quantum_fuel` | Optional `VehicleFlightInstruments.quantum_fuel` (5.0) | Absent → `UNKNOWN`; finite 0–1 including zero → `Known`; incompatible schema → `UNSUPPORTED` |
| `engines`, `shield_emitters`, `weapons_powered` | `VehiclePowerState.engines` / `.shield_emitters` / `.weapons` | bool |
| `shld wpn qdrv prox misl hit` | `VehicleAnnunciator.*` | short name `"NOMINAL"`, `"MINOR_FLASHING"`…; `UNSPECIFIED` → `UNKNOWN` |
| `door_open`, `door_locked` | `VehicleDoorState.open_state` / `.lock_state` | `"OPENED"/"CLOSED"` → bool; `"LOCKED"/"UNLOCKED"` → bool; `UNSPECIFIED` → `UNKNOWN` |
| `weapons_ready` | `WeaponsFrame.weapons[*].ready_to_fire` (repeated) | empty list → `UNKNOWN`, else `any()` |
| `decoys`, `noise` | `WeaponsFrame.countermeasures[*]` (`type`, `amount`) | sum of `amount` per type; no entry of that type → `UNKNOWN` |

Parent-message rule: an absent optional parent (`TelemetryStreamResponse.vehicle`,
`VehicleFrame.state`, `VehicleState.flight/power/annunciators/doors`,
`VehicleFlight.state/instruments`, `TelemetryStreamResponse.weapons`) makes all its fields
`UNKNOWN` — e.g. on foot there is no vehicle. With the parent present, a non-optional scalar
is read as `Known(value)` (proto3 cannot tell us more).

`translate(msg, unsupported: set[tuple[str, str]]) -> ShipState`. `unsupported` is
`verify.unsupported(checks)`. Each `ShipState` field declares the `(message, field)` pairs it
reads, **including its parents**; if any is in `unsupported`, the field is `UNSUPPORTED`
regardless of the frame. Read fields by name only; enum names via the field's
`enum_type.values_by_number`, never hard-coded numbers.

`requirements.py`: add `power.weapons`, `VehicleDoorState.lock_state` (values `LOCKED`,
`UNLOCKED`), `TelemetryStreamResponse.weapons → WeaponsFrame`, `WeaponsFrame.weapons`
(repeated message), `WeaponState.ready_to_fire`, `WeaponsFrame.countermeasures` (repeated),
`Countermeasures.type` (values `DECOY`, `NOISE`, nested enum `Countermeasures.CountermeasureType`,
prefix `COUNTERMEASURE_TYPE_`), `Countermeasures.amount` (`uint32`). Add a
`repeated: bool = False` flag to `FieldReq` and check it in `verify.py` (a field that changes
between singular and repeated fails). A test asserts every `(message, field)` any
`ShipState` field reads appears in `PHASE_A`.

### Latches (`state/store.py`)

`StateStore(hold=0.8)`: `update(state, now)`, `snapshot(now) -> ShipState | None` (None
before the first frame or after `clear()`, which the link-loss path calls).
Latched fields: `hit`, `misl`. When a frame shows them at `MINOR_*`/`MAJOR_*`, the store
remembers the worst value seen and its time; `snapshot(now)` reports the worse of the live
value and any latched value younger than `hold`. Latches live here, not in the page (§5).
Severity order: `OFF < NOMINAL < MINOR_ON < MINOR_FLASHING < MAJOR_ON < MAJOR_FLASHING`.

### Policy (`policy/`)

`Led(color, pattern, reason)` frozen: `color ∈ {"off","green","red","amber","alt"}`
(`alt` = firmware green↔red), `pattern ∈ {"solid","slow","fast","ultra"}`, `reason` a short
human string naming the rule and the values read (shown when an LED is clicked, §11.3).
`off` always has pattern `solid`; `alt` never has `solid`.

Positions: `A1 A2 B1 B2 B3 G1 G2 G3`. `G1/G2/G3` map to `GEAR_L/GEAR_C/GEAR_R` through
`POSITIONS = {"A1": "A1", …, "G1": "GEAR_L", "G2": "GEAR_C", "G3": "GEAR_R"}` — one table,
so moving G1 to the centre LED later is one line.

`evaluate(state: ShipState | None, page: str) -> dict[str, Led]` — pure, all 8 positions
always present. Pages: `"combat"`, `"hauling"`, `"salvage"`, `"mining"`. Salvage and mining
are not built in phase A: G1 gear only, every other LED off with reason "page not built".
`state is None` → **no-link signature**: all 8 `amber slow` (§6.6).

`to_configs(leds, led_ids=SEM_LEDS) -> list[LedConfig]` through `vkb.protocol.bicolor` /
`alternating` (pattern map: solid→CONSTANT, slow→SLOW, fast→FAST, ultra→ULTRA).

Shared helpers:

- **status severity** (`nominal=green`): `NOMINAL` green solid · `OFF` off ·
  `MINOR_ON` amber solid · `MINOR_FLASHING` amber slow · `MAJOR_ON` red solid ·
  `MAJOR_FLASHING` red fast · unknown/unsupported off.
- **alarm severity**: same but `NOMINAL` → off (dark cockpit).
- **deployable**: `DEPLOYED` green solid · `DEPLOYING`/`RETRACTING` alt fast ·
  `RETRACTED` off · unknown/unsupported off.
- **fuel** (⚠ assumes a 0–1 fraction; unverified until Milestone 1): `> 0.25` green solid ·
  `0.10–0.25` amber slow · `< 0.10` red fast · `> 1.0` off, reason "unexpected scale" ·
  unknown off.
- **stock** (countermeasures): `0` red slow · `1–2` amber solid · `≥ 3` green solid · unknown off.

| Pos | Combat | Hauling |
|---|---|---|
| **G1** | **gear**, every page: deployable, plus `RETRACTED` ∧ (`prox` ≥ `MINOR_ON` ∨ `radar_altitude` known ∈ (0, 50)) → **red ultra** | same |
| G2 | `shield_emitters`: true green solid · false off | `transformation` (spindle): deployable |
| G3 | weapons: ¬`weapons_powered` off · powered ∧ `weapons_ready` red solid · powered ∧ not ready / unknown amber slow | `quantum_fuel`: fuel |
| A1 | `shld`: status severity; `shield_emitters` false → off (stealth) | `hydrogen_fuel`: fuel |
| A2 | `wpn`: status severity | `qdrv`: status severity |
| B1 | `decoys`: stock | `engines`: true green solid · false ∧ `is_landed` amber solid · false ∧ ¬landed **red ultra** |
| B2 | `noise`: stock | doors: closed ∧ locked green solid · closed ∧ unlocked green slow · open ∧ landed amber fast · open ∧ ¬landed **red ultra** · unknown off |
| B3 | worse of `misl`, `hit` (latched): alarm severity | `prox`: alarm severity |

Where a rule needs `is_landed` and it is not known, treat it as airborne (the alarm side):
a false alarm on the ground is better than a silent one in the air.

Tests: a full phase-A-shaped schema built in code in `tests/phase_a_schema.py` (same layout
as the real one: nested enums with long prefixes, proto3 optional parents, repeated weapons
and countermeasures; **do not copy any third-party .proto**), with a helper to build frames
from a dict. Table-driven tests for every row above, the no-link signature, every
unsupported/unknown path, sentinels, latch hold and expiry with a fake clock, latch surviving
a page change, `to_configs` output, and the requirements-coverage test.

## WP3 — wiring (after 1 + 2 are reviewed)

- `scfm/core.py`: `Core(hub, writer_factory, clock)` owns `StateStore`, current page
  (default `"combat"`), the active `LedWriter`. `on_report(report)` (re)starts the
  `TelemetryClient` when the fingerprint changes and `report.telemetry_ok`; `on_frame` →
  translate → store → evaluate → publish + write; `on_link("down")` → `store.clear()`; a
  0.2 s tick re-evaluates so latches expire and the no-link signature shows. Publishes
  `leds` (keyed by LED id, `{color, pattern, reason}`), `page`, `link`.
- Supervisor reports each new preflight report to the core (callback), and the device scan
  gives the core the SEM's LED interface (open it, `LedWriter(dev)`, reset on reopen; on
  write failure drop the writer and retry on the next scan).
- UI: page buttons on the status page → `POST /api/page {"page": …}`; reject requests with a
  non-loopback `Origin` and non-JSON bodies (CSRF). Link state shown; LED click shows
  `reason`. `--record PATH` and `--replay PATH` (replay drives the core instead of gRPC, for
  development without the game).

## Not in phase A

Knob/button input (phase B — the page comes from the UI until then), TOML config, Mining and
Salvage pages, EVO grip LEDs.
