# SC Flight Manager — Design

**Date:** 2026-11-28
**Target build:** Star Citizen **4.10.3 LIVE** (`StarCitizen.exe` file version `4.10.201.48085`)
**Hardware:** 2 × VKB Gunfighter EVO + GNX SEM side extension module
**Host:** Windows (the game and the VKB HID stack are both Windows-only)

---

## 1. Purpose

Bridge Star Citizen's local telemetry feed to the SEM's LEDs so each lit button reports the
real in-game state of the system it controls, and give the mode knob four job-specific
button layers with telemetry-gated sequences where the game's state is actually observable.

**Division of labour** (unchanged from the original strategy):

- **VKB EVO sticks** — everything needing immediate reaction: 6-axis flight, boost,
  spacebrake, coupled/decoupled, VTOL, speed limiter, master modes, targeting,
  countermeasures. Stays under the fingers, never routed through this app.
- **SEM module** — systems management, stealth posture, approach/landing/takeoff
  sequences, and job-specific macros. This is what the app owns.

---

## 2. Verified constraints

Everything in this section was confirmed against the recovered schema and the reference
implementations, not assumed. Sources in §14.

### 2.1 Transport

| | |
|---|---|
| Endpoint | `127.0.0.1:2942`, plaintext gRPC over HTTP/2, no auth |
| Service | `sc.game.telemetry.v1.GameTelemetryService` |
| RPC (4.10.3) | `TelemetryStream(TelemetryStreamRequest) returns (stream TelemetryStreamResponse)` |
| RPC (5.0 only) | `TriggerGameAction`, `ListTriggerableActions` — **absent on 4.10.3** |
| Reflection | Not served. Schema must be dumped from the executable. |
| Observed rate | ~14 frames/s on 4.10.3 (configurable, `server.game.telemetry.stream.interval.ms`, default 50) |
| Frames begin | Only after the player has spawned. Menus and loading screens produce nothing — this is normal, not an error. |

**Enabling on 4.10.x:** set the Windows user environment variable
`GRPC_CLIENT_SERVER_ENABLED=true` (`setx GRPC_CLIENT_SERVER_ENABLED true`), then quit the
RSI Launcher **completely, including the tray icon**, and restart it. The in-game console
command does nothing on 4.10.

Confirm in `Game.log`:

- `Service 'sc.game.telemetry.v1.GameTelemetryService' registered`
- `Local services server is running on 127.0.0.1:2942`
- `Client connected`

### 2.2 Frame structure

`TelemetryStreamResponse`: `vehicle=3`, `weapons=4`, `events=5`, `actor=6`,
`force_feedback=7`, `turret=8`. Fields 1 and 2 reserved.

### 2.3 Fields available on 4.10.3

```
VehicleFlightState
  bool is_landed                                   = 1   (NOT optional)
  optional VehicleComponentDeploymentState gear     = 2
  optional VehicleComponentDeploymentState vtol     = 3
  optional VehicleComponentDeploymentState transformation = 4

VehicleComponentDeploymentState
  UNSPECIFIED=0  RETRACTED=1  DEPLOYING=2  DEPLOYED=3  RETRACTING=4

VehicleFlightInstruments
  float speed=1  hydrogen_fuel=2  quantum_fuel=3
  optional Gauge g_meter=4
  VehicleThrusterBoost boost=5   { engaged, output, reserves, critical }
  float altitude=6  radar_altitude=7  vertical_speed_indicator=8
  float atmospheric_density=9  heading=10

VehiclePowerState  (all bool)
  powerplants=1 engines=2 weapons=3 coolers=4 life_support=5
  gravity_generators=6 sensors=7 shield_generators=8 shield_emitters=9

VehicleAnnunciator  (each AnnunciatorState)
  pwr=1 wpn=2 thr=3 shld=4 cool=5 qdrv=6 radr=7 prox=8 hit=9 misl=10

AnnunciatorState
  UNSPECIFIED=0 NOMINAL=1 OFF=2 MINOR_FLASHING=3 MINOR_ON=4 MAJOR_FLASHING=5 MAJOR_ON=6

VehicleDoorState   { open_state: OPENED|CLOSED, lock_state: UNLOCKED|LOCKED }
WeaponState        { name, is_powered, ready_to_fire, contained_in_preset }
Countermeasures    { type: DECOY|NOISE, amount }
WeaponsSettings    { ..., gimbals_locked }

ActorFrame
  vitals      { health, oxygen, hunger, thirst, body_temperature (Gauge each),
                heart_rate, gravity, pressure, intoxication_level }
  state       { locomotion: ON_FOOT|EVA|SEATED, crew_role: PILOT|GUNNER|CREW,
                seat_name, uec_balance }
  environment { external_temperature, ambient_radiation_rate, breathable_atmosphere }

ForceFeedbackFrame { angular, linear, gunfire, stick_shaker }
```

### 2.4 NOT available on 4.10.3 (5.0 only)

- `VehicleState.shields` (10) — `VehicleShields { level, faces[] }`
- `VehicleState.health` (11)
- `VehicleState.master_mode` (12) — `VehicleMasterModeState { mode, spooled }`,
  `VehicleMasterMode { NAVIGATION=1, SCM=2, STEALTH=3 }`
- `TriggerGameAction`, `ListTriggerableActions`

**Consequences.** Shield *charge level* is unreadable — A1 falls back to
`power.shield_emitters` plus `annunciators.shld` severity. **Master mode is unreadable and
not inferable**, so the grip-LED master-mode indication from the original strategy is
deferred to 5.0 rather than faked. There is no write path at all; see §7.

### 2.5 No cargo, mining or salvage state exists

A string search of the entire schema for `cargo`, `spindle`, `hull`, `grid`, `tractor`,
`dock`, `ramp` returns **nothing**. There is no mining laser charge window, rock
resistance or instability, module status, fracture state, RMC/CM level, tractor beam
state, hull-scrape progress or cargo grid.

The telemetry is flight- and combat-shaped. This is the single biggest constraint on the
job-page design (§6.3).

### 2.6 Known data hazards

| Field | Hazard |
|---|---|
| `radar_altitude` | `float`, **not** `optional`. Proto3 omits it at `0.0`, so absent parses as `0.0` — indistinguishable from ground contact. Also `3.4028235e38` (FLT_MAX) means *no reading*. A naive `< 50` test fires constantly in space. |
| `quantum_fuel`, `hydrogen_fuel` | Same: non-optional floats, absent reads as `0.0`, which looks like empty tanks. |
| `external_temperature` | `-273.15` means vacuum, not a reading. |
| All non-optional bools | Proto3 omits `false`, so absent is indistinguishable from `false`. |
| `gear`, `vtol`, `transformation` | `optional`, so absence *is* distinguishable — use it (§5). |

### 2.7 SEM LED hardware and protocol

Two independent implementations exist. **MobiFlight is the authority** and `pyvkb` is the
weaker source; where they disagree, MobiFlight wins, because it ships in a widely used
product against real VKB hardware.

- MobiFlight `VKBLedContainer.cs`, `VKBLed.cs`, `VKBDevice.cs`
- MobiFlight's shipped `*.joystick.json` definitions — these contain the **LED id tables**
- `pyvkb` (Gladiator K only), as corroboration on bit packing

HID **feature** report (`HidSharp` `Stream.SetFeature`), 129 bytes:

```
byte  0      59          report ID
byte  1      A5          header preamble
byte  2      0A          opcode
byte  3..6   00 00 00 00 reserved — MobiFlight sends ZEROS and it works
byte  7      n_configs   up to 30 (report is 129 bytes; writer breaks at offset > 126)
byte  8..    4 bytes per LED config, zero-padded to 129
```

⚠ **`pyvkb` claims bytes 3..4 are a CRC-16** (reflected, poly `0xA001`, init `0xFFFF`) and
bytes 5..6 two random bytes. MobiFlight writes zeros across all four and comments that they
are *"listed as reserved, but have no details. They are basically ignored."* **Build it
without the CRC.** If a write is ever rejected, the CRC is the first thing to add back — but
do not pay for it up front on one unconfirmed source.

Per-LED config (4 bytes), little-endian 3-bit fields:

```
byte 0       LED id (a plain byte — not an index, not a bitmask)
byte 1       r1 | g1<<3 | (b1 & 0x03)<<6
byte 2       b1>>2 | r2<<1 | g2<<4 | (b2 & 0x01)<<7
byte 3       b2>>1 | pattern<<2 | colmode<<5
```

i.e. as one 24-bit LSB-first word: `r1 g1 b1 r2 g2 b2 pattern colmode`, 3 bits each.
Both implementations agree on this exactly.

- `pattern`: `OFF=0 CONSTANT=1 SLOW=2 FAST=3 ULTRA=4` — **blink is firmware-driven.**
- `colmode`: `COLOR1=0 COLOR2=1 COLOR1_d_2=2 COLOR2_d_1=3 COLOR1_p_2=4`.
  MobiFlight: *"1/2 and 2/1 are used with hardware flash patterns"* — so modes 2 and 3
  **alternate colour 1 and colour 2 across the flash phases.** Red↔green alternation on a
  single LED is available, from firmware, for free.
- Brightness is 3 bits per channel, 0–7.

⚠ **Turning an LED off is not `pattern = OFF`.** On green/red bicolour LEDs, `OFF` leaves
the LED glowing dim green (the hardware idle state, changeable only by a jumper). To go
dark, send `CONSTANT` + `COLOR1` + brightness `0`.

**Perceptual calibration** (MobiFlight's empirically tuned values — green overpowers red):

| Intent | colmode | green | red |
|---|---|---|---|
| off | COLOR1 | 0 | 0 |
| green | COLOR1 | 3 | 0 |
| red | COLOR2 | 0 | 5 |
| amber | COLOR1_p_2 | 2 | 7 |

#### LED inventory — from MobiFlight's shipped definitions

**SEM — 8 LEDs, every one bicolour green/red. There is no blue and no RGB.**

| Position | LED id | channel 0 | channel 1 |
|---|---|---|---|
| A1 | 10 | green | red |
| A2 | 11 | green | red |
| B1 | 12 | green | red |
| B2 | 13 | green | red |
| B3 | 14 | green | red |
| Gear Left | 15 | green | red |
| Gear Center | 16 | green | red |
| Gear Right | 17 | green | red |

Plus base LED id `0` ("Sys", blue/red bicolour). **C1 and START have no LED.**

⚠ **Unverified, one observation:** on a user's EVO + SEM the id this table gives Gear Left
(15) lit the SEM's **B2** button, so SEM ids on an EVO base appear shifted (probably +2,
since the grip LEDs take 10 and 11). The app assumes +2 for any PID that is not a known NXT
one (`scfm/vkb/ledmap.py`) and lets the user correct every id in the status page (click an
LED to blink it, retype, Save). Each EVO is also reported to have a second base LED whose id
is unknown (`BASE_2`, unassigned by default). Nothing beyond that single observation is confirmed.

**EVO stick — 3 LEDs each, and one of them is true RGB:**

| Position | LED id | channels |
|---|---|---|
| Sys (base) | 0 | blue, red |
| SCG Oval | 10 | red, green, blue — **full RGB** |
| SCG Round | 11 | mono |

#### Control inventory — SEM, 24 buttons

| Control | Button ids |
|---|---|
| A1, A2, B1, B2, B3 | 1, 2, 3, 4, 5 |
| **SW1** | Up 6, **Center 7**, Down 8 |
| **SW2** | Up 9, **Center 10**, Down 11 |
| START | 12 |
| **Mode knob** | Mode1 13, Mode2 14, Mode3 15, Mode4 16 |
| C1 | 17 |
| **Flaps lever** | Flaps3 18, Flaps2 19, Flaps1 20, Flaps0 21 |
| **Gear lever** | Down 22, **Neutral 23**, Up 24 |

EVO R/L report 42 inputs each.

#### Product IDs

VID `0x231D` throughout. **The PID changes with the module combination** — MobiFlight
matches on device path, not PID, *"because multiple devices may have the same PID under
certain circumstances, e.g. identical module combos."*

| Device | PID |
|---|---|
| Gladiator EVO R | `0x0200` |
| Gladiator EVO L | `0x0201` |
| Gladiator EVO R + THQ | `0x0210` |
| Gladiator EVO R + SEM | `0x0204` |
| Gladiator EVO L + SEM | `0x0205` |
| NXT + SEM | `0x2204` |
| NXT + SEM + THQ | `0x2214` |

**EVO + SEM is now defined by MobiFlight** (`vkbsim_gladiator_evo_{r,l}_sem`): PIDs above, SEM LEDs at **12–19** (A1…Gear R), because the EVO grip's own LEDs take 10 and 11. The user's EVO + SEM agrees (id 15 lit B2).

**Base LEDs:** "Sys" (id 0) is one LED id with two channels that are two physical LEDs: channel 1 blue (right), channel 2 red (left) — MobiFlight `Sys.Blue` bit 0 / `Sys.Red` bit 1; VKB documents red left, blue right. Identify must pick the channel.

Firmware **2.08.5 or newer** is required for LED support, and on that firmware **no
VKBDevCfg preparation is needed.**

⚠ **Still unverified (Milestone 0, hardware only):**

1. The EVO + SEM composite PID, and whether the SEM's LED ids stay at 10–17 when the module
   sits on an EVO base rather than an NXT. **Likely not:** a bare EVO's own grip LEDs are
   ids 10 and 11, the same ids the SEM uses on an NXT. MobiFlight's NXT definitions list no
   grip LEDs, so on an EVO the SEM may start at 12. `discover_vkb.py leds` walks 0–31
   rather than assuming.
2. Whether the mode knob is **absolute** (a position button held continuously, readable at
   boot) or momentary. The four separate ids make absolute very likely, but a held button
   versus an edge is a one-minute check and the answer changes restart behaviour.

Everything else in this section is read from source and needs no hardware to trust.

### 2.8 Consequences — what this changes in the design

1. **The SEM is not RGB.** The original strategy's "8 RGB LEDs" is wrong. The real palette
   per LED is `{off, green, red, amber}` × `{constant, slow, fast, ultra}`, plus firmware
   **green↔red alternation** for "in transition". That is still a rich vocabulary — and
   alternation is a *better* transition signal than the amber-fast blink previously planned.
   Blue is gone; any rule that leaned on it must be recoloured (§6).
2. **SW1 and SW2 are 3-position switches with a reported centre**, not toggles. Each job
   therefore has up to **six** macro slots, not two, and centre is a real, readable resting
   state — so a preset can be *released* rather than only replaced (§8).
3. **The mode knob has exactly 4 positions** — a precise fit for the four jobs, with no
   paging gymnastics and nothing left over.
4. **The Flaps lever has 4 positions, not 2.** The sequence can be staged across detents
   rather than fired as one all-or-nothing macro, and §9's "reverse the lever to abort"
   becomes "step back one detent", which is finer-grained (§9).
5. **The gear lever has a centre detent** (Down / Neutral / Up), so commanded gear state is
   genuinely tri-state and can be compared against telemetry's `gear` enum directly.
6. **The EVO sticks carry 6 unused LEDs, one true RGB per stick.** Full colour is available
   on the sticks even though the SEM is bicolour. Worth keeping for a page-invariant global
   signal (link-lost, master caution) where colour matters most — see §6.6.

---

## 3. Phasing

| Phase | Scope | Risk |
|---|---|---|
| **0** | Hardware discovery — now small. The LED id map, colour capability, button ids and base PIDs are read from MobiFlight (§2.7); what is left is confirming the EVO+SEM composite PID, that SEM LED ids hold at 10–17 on an EVO base, and whether the mode knob is absolute. No game needed. | None |
| **A** | Telemetry → LEDs. Buttons stay natively bound in-game; the app writes **nothing** to the game. | None — no injection, no driver |
| **B** | Add SEM input reading, job layers, SW1/SW2 macros and the telemetry-gated Flaps sequence, output via vJoy. | Needs vJoy driver |
| **C** | On 5.0: swap the vJoy adapter for `TriggerGameAction`; light up shields, health and master mode. | Deferred |

Phase A is independently useful and is the foundation for everything after it.

### Deferred pending telemetry scope

The **Mining** LED page is deferred. It is blocked by the schema, not by effort: no mining
state exists at all (§2.5), so building it now means inventing indicators that show
nothing. It is revisited when telemetry scope grows — either 5.0+ adding fields, or the
`WeaponState.name` guess (§13) paying off. Mining still gets its **macro layer** in phase
B, since macros are pure output and need no telemetry.

**Salvage / EVA is *not* deferred.** It looks like the other weak page but it is not
blocked by anything: the entire `ActorFrame` is present on 4.10.3 and unused. It needs no
new telemetry, only the decision to read what is already there.

---

## 4. Architecture

**One hard rule: the protobuf message never escapes the transport layer.**

```
BUILT (phase 0 scaffold)
tools/dump_schema.py    probe an exe: version, fingerprint, field listing, checks, save .pb, --diff
tools/discover_vkb.py   Milestone 0: list | leds | colors | buttons  -> discovery.json

scfm/schema/probe.py    exe scan, fingerprint, PE version label
scfm/schema/pool.py     DescriptorPool in dependency order; dynamic message classes
scfm/schema/verify.py   FieldReq / RpcReq checks -> Unsupported fields
scfm/schema/diff.py     schema diff + human listing
scfm/schema/locate.py   running StarCitizen.exe; channel
scfm/schema/requirements.py   phase-A fields (until policy rules declare their own)
scfm/preflight.py       launch check: stat cache -> probe -> verify; persisted diff
scfm/supervisor.py      core loop (5 s): re-resolve exe, re-check on change, rescan devices
scfm/vkb/protocol.py    LED encoder, 0x59 report, bicolour palette
scfm/vkb/inventory.py   LED / button ids, PIDs (from MobiFlight)
scfm/vkb/device.py      enumeration, LED-interface detection, diffing writer
scfm/ui/                status server (JSON + SSE), status page, tray + window shell
scfm/app.py             entry point: scfm [--headless | --minimized] [--exe PATH]
                        [--record PATH | --replay PATH] [--sem-pid 0x....]

BUILT (phase A — see 2026-11-29-phase-a-plan.md)
scfm/telemetry/         gRPC client: link state, reconnect, backoff; JSONL record/replay
scfm/state/             ShipState — tri-state, translate (the one reader), latches
scfm/policy/            (ShipState, page) -> 8 described LEDs  [pure]; -> LED configs
scfm/core.py            frames -> state -> policy -> status hub + coalesced HID writes;
                        SEM device selection

TO COME
scfm/output/            adapter ABC; NullOutput (A), VJoyOutput (B), GrpcAction (C)
scfm/sequences/         Flaps FSM, telemetry-gated, abortable                   (B)
scfm/config/            palette, page tables, macro definitions (TOML)          (B)
```

The LED interface is found, not guessed: each VKB HID interface's report descriptor is
read, and the one declaring **feature report `0x59`** carries the LEDs.

There is **no code generation and no `_generated/` directory** (§10.2): the descriptor
bytes extracted from the exe are loaded directly at runtime. Nothing can go stale against
the game, because the game's own bytes are the schema.

Locating the exe is Windows-only (`ctypes` process enumeration, to find the *running*
`StarCitizen.exe`'s path). Probing is not: it reads the exe **file** via `mmap`, never
process memory. Both live behind `scfm/schema/locate.py`, so everything else stays
importable on macOS for testing.

`output/` exists in phase A with only a `NullOutput`. It costs a few lines and means
phase B adds a file rather than rewiring call sites — and it is the seam where 5.0's
`TriggerGameAction` drops in with no change to `sequences/`.

### Task layout

- **Task 1** — telemetry reader → updates the state store
- **Task 2** — on state change: evaluate policy → diff → write HID
- **Task 3** (B) — HID input reader → job layer / sequence FSM → output adapter

**There is no render loop.** Blink lives in the SEM firmware, so the app has nothing to
animate. The writer compares the desired LED set against the last set actually sent and
emits a feature report only on difference. In steady flight that is a handful of HID
writes per minute, with no flicker and no risk of fighting the firmware's blink phase.

---

## 5. State model

`ShipState` is **not** the protobuf message. Four reasons:

1. Proto3 omits default values, so an absent bool is indistinguishable from `false`.
2. Sentinels need normalizing (§2.6).
3. **Every field is tri-state: `Known(v)` / `Unknown` / `Unsupported`.** Collapse
   `Unsupported` into `false` and A1 confidently reports "shield emitters off" on a build
   that merely cannot tell us. Tri-state makes the lying-LED failure structurally
   impossible rather than something to remember.
4. It confines per-patch field renumbering to exactly one translation function.

Because `gear`, `vtol` and `transformation` are `optional`, absence is genuinely
distinguishable: on a ship with no transformable part, G2 reports `Unsupported` and goes
dark instead of claiming "spindle retracted" on a Gladius. This is also how Milestone 1
confirms the spindle test — if G2 lights at all, the game is tracking a transformable
component.

### Latches

`annunciators.hit` appears for a single frame. At 14 Hz that is ~71 ms, below reliable
perception, so transient alerts latch with a **minimum hold of ~800 ms**.

Latches live in the **state store, not the page**. If `hit` fires on the Hauling page and
the knob turns to Combat 200 ms later, the latch is still running. Otherwise alerts
silently vanish when the knob turns — the worst possible failure for an alarm panel.

Policy therefore takes the clock explicitly: `(ShipState, page, now) -> LEDSet`. Still
pure, still testable with a fake clock.

---

## 6. LED policy

Logic in Python predicates; **palette and page tables in TOML**. A full rule DSL is
over-engineering for a single user, but the colour and mode constants must be data,
because until Milestone 0 runs we do not know what the SEM can render (§2.7).

The page selects *which rule set* to evaluate. Pages must not appear inside predicates.

### 6.1 Page-invariant rule

**G1 is always landing gear, on every page.** Anything that is safety-of-flight must be
page-invariant so you never change pages to find out whether the wheels are down. The
same applies on the output side (§7.3).

### 6.2 Gear rule (G1, all pages)

| Condition | Output |
|---|---|
| `gear == DEPLOYED` | green solid |
| `gear ∈ {DEPLOYING, RETRACTING}` | green↔red alternation, fast (§2.8; amber fast if Milestone 0 shows alternation does not work) |
| `gear == RETRACTED` ∧ (`prox` ≥ MINOR ∨ `radar_altitude` ∈ (0,50) known) | **red ultra** |
| `gear == RETRACTED` | off |
| `Unknown` / `Unsupported` | off |

The alarm is driven **primarily off `annunciators.prox`** — the game's own proximity
warning — with radar altitude only as confirmation in the open interval `(0, 50)`. Both
`0.0` and `FLT_MAX` are treated as `Unknown` (§2.6).

### 6.3 Job pages

The mode knob is a **job selector**: Combat / Hauling / Mining / Salvage-EVA. A physical
rotary is self-indicating — you can see and feel the detent — so mode confusion, the
standard failure of software-modal panels, mostly disappears and no LED need be spent on
a page indicator.

| | Combat | Hauling | Mining | Salvage / EVA |
|---|---|---|---|---|
| G1 | gear | gear | gear | gear |
| G2 | shield emitters | `transformation` (spindle) | laser powered | oxygen |
| G3 | weapons ready | quantum fuel | laser ready | breathable atm |
| A1 | `shld` severity | H₂ fuel | `cool` severity | radiation rate |
| A2 | `wpn` severity | `qdrv` severity | coolers | external temp |
| B1 | decoy stock | engines | fuel | health |
| B2 | noise stock | doors | engines | locomotion |
| B3 | `misl` / `hit` | `prox` | doors | doors |

**Honest assessment per page:**

- **Combat** — fully backed by real fields.
- **Hauling** — fully backed. The spindle rides on `transformation`, which costs zero new
  logic (same enum as gear) but is ⚠ unverified for Hull-series ships (§13).
- **Mining** — **the weak page.** No mining state exists (§2.5). It leans on a ⚠ guess
  that `WeaponState.name` reports the mining head (e.g. "Arbor MH1") with `is_powered`
  and `ready_to_fire` alongside, plus `power.coolers` / `annunciators.cool`, overheat
  being what actually kills mining runs. Primarily a macro layer until 5.0 or until that
  guess is confirmed.
- **Salvage / EVA** — reframed deliberately. There is no salvage state either, but salvage
  work means being *outside* the ship, and the `ActorFrame` is fully present on 4.10.3 and
  completely untapped. So this is a survival page: oxygen, breathable atmosphere,
  radiation, temperature, health, locomotion. Well-supported and genuinely useful.

**Committed set for phase A: Combat + Hauling.** Two well-packed pages beat four sparse
ones, and it is easier to add a page later than to unlearn muscle memory for where things
live. Salvage / EVA follows whenever wanted — it is already fully backed. Mining waits on
telemetry scope (§3).

### 6.4 Other rules (phase A)

> **Superseded.** The rules below were drafted before the §6.3 table and disagree with it
> on B1–B3. The resolved phase-A rule set is in
> [2026-11-29-phase-a-plan.md](2026-11-29-phase-a-plan.md#policy-policy); kept here for history.

| LED | Condition | Output |
|---|---|---|
| A1 Combat | `shield_emitters` ∧ `shld == NOMINAL` | green solid |
| | `shield_emitters` ∧ `shld` MINOR / MAJOR | amber slow / red fast |
| | ¬`shield_emitters` | off — *stealth; dark is correct* |
| A2 Combat | `power.weapons` ∧ any `ready_to_fire` | red solid |
| | `power.weapons` ∧ none ready | amber slow |
| | ¬`power.weapons` | off |
| B1 | `powerplants`, overridden by `annunciators.pwr` | green / amber / red |
| B2 | `engines` | green solid |
| | ¬`engines` ∧ `is_landed` | amber solid |
| | ¬`engines` ∧ ¬`is_landed` | **red ultra** — engines off while airborne |
| B3 | `CLOSED` ∧ `LOCKED` | green solid |
| | `CLOSED` ∧ `UNLOCKED` | green slow |
| | `OPENED` ∧ `is_landed` | amber fast |
| | `OPENED` ∧ ¬`is_landed` | **red ultra** — doors open while airborne |

The two red-ultra alarms were not in the original strategy and are worth keeping.

### 6.5 Cut from the original strategy

- **Gunfire muzzle flash** (`force_feedback.gunfire`). At 14 Hz a frame is 71 ms; syncing
  to individual shots is impossible and the result reads as random flicker on an LED whose
  job is "weapons ready". If a firing indication is wanted, latch "gunfire seen in the
  last ~500 ms" instead of attempting per-shot sync.
- **Cyan and white** throughout. Not reachable if the SEM is bicolour (§2.7). The colour
  language is red / green / amber × {solid, slow, fast, ultra}. Blink rate reads faster in
  peripheral vision than hue does, so this is a smaller loss than it appears.
- **Master mode on the grip LEDs.** Unreadable on 4.10.3 and not inferable; shadowing
  keypresses desynchronizes on death or alt-tab. Deferred to 5.0.

### 6.6 No-link signature

The original strategy never defined what the panel does when the game is shut.

**All 8 LEDs amber-slow in unison.** No real flight state produces that, so: dark = app
not running, amber pulse = app running but no game link, colour = live.

---

## 7. Output path (phase B)

### 7.1 Why vJoy

4.10.3 has no `TriggerGameAction`. Every **single-button** mapping works for free by
leaving the SEM button natively bound in-game — A1 toggles shield emitters because the
game thinks you pressed the shield key, and the app merely lights the LED from telemetry.
This is also what Comms Array does, and it sidesteps the untested write path entirely.

Only **multi-step** actions need an output path: the Flaps sequence and the SW1/SW2
macros. vJoy is preferred over raw `SendInput` so the game sees a legitimate HID device —
the established Joystick Gremlin route.

**The knob cannot change what buttons do in phase A.** Natively-bound buttons produce one
fixed press regardless of knob position. Modal *LEDs* work in phase A (entirely our side);
modal *buttons* require interception and re-emission, which is phase B.

### 7.2 Closed-loop vs open-loop

**Closed-loop only where telemetry sees the state.**

- **Closed-loop:** the landing sequence. `is_landed`, `gear`, `doors`, `power.*` are all
  observable, so each step verifies before proceeding — real interlocks.
- **Open-loop:** everything mining, salvage, and all power-distribution macros. The app
  fires and cannot confirm.

These must feel different and be labelled differently in config. An open-loop macro that
silently half-executed is worse than no macro.

### 7.3 Page-invariant outputs

The same physical button doing four different things depending on a knob is the classic
modal failure, and it is far more dangerous for outputs than for LEDs: a mis-paged LED
*tells* you something wrong, a mis-paged button *does* something wrong.

**Gear toggle, spacebrake and sequence abort behave identically in all four jobs.** Paging
is only for job-specific actions that are harmless in the wrong context.

The Flaps lever is **global** — a landing sequence is a landing sequence in every job.

---

## 8. SW1 / SW2 — job-specific power presets

### 8.1 The reset-then-saturate pattern

SC's power bindings are **relative** ("increase power to shields"), not absolute. And
`VehiclePowerState` is nine **booleans** — on/off only. **The power distribution itself is
invisible to telemetry.**

So pressing "increase shields ×5" from an unknown starting point drifts. Every preset
must therefore be:

```
reset distribution  ->  increase <system> × N  (to a known saturation)
```

Deterministic regardless of starting state. Without the leading reset these macros are
unreliable by construction. All of them are **open-loop** (§7.2) — the app can verify a
system is *on*, never how much power it holds.

### 8.2 Definitions

| Job | SW1 | SW2 |
|---|---|---|
| **Combat** | **FIGHT** — reset; weapons + shields saturated, engines minimum; power on weapons and shield emitters if off; gimbals per preference | **RUN** — reset; shields + engines saturated, weapons minimum; decoys ready; boost available |
| **Hauling** | **CRUISE** — reset; engines saturated, weapons off (saves power and heat), shields nominal; quantum-ready | **ESCAPE** — reset; shields + engines saturated; weapons off; spool quantum |
| **Mining** | **MINE** — reset; power to the laser mount, coolers prioritized, engines minimum | **STOW** — laser off; reset; engines saturated, shields up |
| **Salvage / EVA** | **WORK** — reset; heads powered, engines minimum, `lights_enabled` on | **RECALL** — doors unlock + open, lights on, engines idle — get back aboard |

`SW2` is the user's "shields 100% / thrust 100% to escape" in each job's idiom.

On the Salvage/EVA page both switches are necessarily pressed *before* going outside, or
by a crewmate — you are not at the stick while EVA.

### 8.3 Macro execution requirements

- **Inter-key delay** tunable (start ~30–50 ms); the game drops presses that arrive too fast.
- **Debounce** so a switch bounce cannot fire a macro twice.
- **Engineering bindings**, if this build exposes them, slot in the same way — but their
  exact action names must come from the keybind file, not from guesswork (§13).

---

## 9. Flaps sequence (phase B)

Single lever throw drives the full chain:

- **Takeoff** — doors closed → engines on
- **Touchdown** — engines off → doors closed
- **Disembark** — doors open → *then* main power off

### Interlocks

- Verify real state before each action, so the FSM can never desynchronize from the game.
- **Refuse to cut power while `is_landed == false`.**
- **Confirm doors report `OPENED` before killing powerplants** — sequencing, not a timer.
- **Reversing the lever aborts**, halting the FSM mid-step. The control that started the
  sequence stops it, so no button is spent on abort.

This is the one genuinely closed-loop sequence, and it works fully on 4.10.3.

---

## 10. Launch sequence and patch resilience

### 10.1 Key on the schema, not the version

The version string does not decide whether the app is safe — the schema does. A patch
usually changes the exe **without** touching telemetry, and a version check would force a
pointless re-verify. Worse, a version label says nothing about what a patch actually moved.

So identity is a **schema fingerprint**: SHA-256 over the extracted `FileDescriptorProto`
blobs, sorted by file name. The version is a **label** for logs and the UI — read from the
exe's PE file-version resource, which is exactly what `sc_make_proto` uses
(*"Compatible with: StarCitizen.exe file version …"*). No launcher manifest file is
assumed; none could be confirmed.

### 10.2 No codegen — load the game's schema at runtime

The extracted bytes go straight into a `DescriptorPool`, and message classes are built from
it. **Verified** against protobuf 7.36.2:

```python
pool = descriptor_pool.DescriptorPool()
pool.AddSerializedFile(blob)                    # bytes as extracted from the exe
Flight = message_factory.GetMessageClass(pool.FindMessageTypeByName("…Flight"))
```

| Probe | Result |
|---|---|
| `optional gear` set to `0`, round-tripped | `HasField` → **True** |
| `optional gear` absent | `HasField` → **False** |
| `HasField` on non-optional `is_landed` | raises **`ValueError`** |
| descriptor introspection | field number, `has_presence`, enum value numbers all readable |

Three consequences, all good:

1. **`optional` presence survives**, so §5's `Known` / `Unknown` split is real at the wire.
2. **A presence check on a field that has none fails loudly** instead of returning a
   misleading `False`. The proto3 hazard in §2.6 becomes a crash in development, not a
   wrong LED in flight.
3. **Field and enum *renumbering* becomes harmless.** The game encodes with its numbers and
   we decode with its own descriptors, binding by **name**. The hazard the previous version
   of this section was built around — *"field numbers can move between builds"* — is gone.

The gRPC call uses `channel.unary_stream(path, request_serializer, response_deserializer)`
with the dynamic classes. `protoc` and `grpcio-tools` leave the runtime entirely.

Only `scfm/telemetry/` touches dynamic messages; `ShipState` is the typed boundary, so the
loss of static types on raw messages costs nothing outside one module.

### 10.3 The sequence

```
1. locate    running StarCitizen.exe → its path wins; else configured channel paths
2. stat      (path, size, mtime) unchanged vs cache?          → yes: skip to 5
3. probe     mmap exe, scan for `sc/game/telemetry/`, extract, fingerprint
4. verify    static checks (§10.4) — every launch: milliseconds, never stale
5. devices   enumerate VID 0x231D; match EVO L, EVO R, SEM by device path
6. connect   127.0.0.1:2942; retry with backoff until the first frame arrives
7. observe   advisory runtime checks over the first frames
8. run
```

The cache saves the **scan**, which is the only expensive step: an unchanged exe is never
read, and its stored descriptors are loaded instead. **Verification runs on every launch**,
because it takes milliseconds — and a cached verdict could go stale against requirements
that changed with the code. Steps 1–5 need no game, so the app can start first and be ready.

**The running process wins.** With LIVE and PTU both installed, only the running exe says
which one is serving port 2942. Pre-probing a configured path and then connecting to a
different channel would verify the wrong schema. So at connect, the running exe's path is
re-resolved and stat-checked against what was loaded.

**Patched while running.** The supervisor re-stats the running exe every 5 s, and every
reconnect (stream drop, game restart) re-does step 2 as well. A
changed stat triggers a full re-probe before the stream is trusted again. The launcher
patching the game underneath an open app is the normal case, not an edge case.

### 10.4 The checks

**Built from the code, not maintained by hand.** Every policy rule and every sequence
interlock declares the fields it reads; preflight collects those declarations. The manifest
cannot drift from what the code actually depends on.

**Static** — against the descriptor pool, no game needed:

| Check | On failure |
|---|---|
| field exists at the expected path, by name | `Unsupported` |
| field type unchanged (including enum/message type name) | `Unsupported` |
| **presence unchanged** (`has_presence`) | `Unsupported` — §5 depends on it |
| every enum value **name** a rule branches on exists | `Unsupported` |
| stream RPC exists with the expected request/response types | refuse telemetry |
| field number or enum value number changed | **info only** — harmless (§10.2) |

**Runtime** — needs the game, and **advisory only**, except one:

- No frame within the timeout → no-link (§6.6). The one fatal runtime check.
- A submessage never seen is **not** evidence of anything: proto3 omits empty submessages,
  and `vehicle` is legitimately absent on foot. Logged, never acted on.

**Hardware:** each expected device found by path; a probe LED write accepted. A missing SEM
leaves the app running with LEDs disabled — the UI still works.

**On any fingerprint change, a schema diff** against the last verified one is stored and
shown (§11): fields added, removed, retyped, renumbered. Renumbering is harmless, but a
human should still see what CIG changed.

### 10.5 Failure degrades a field, never the whole app

This replaces the earlier "refuse to run against a schema it was not built for", which
would black out every LED over one renamed field.

| Result | Action |
|---|---|
| fingerprint verified before | run — no checks |
| changed, all checks pass | run; record the fingerprint as verified |
| a field fails a static check | that field is **`Unsupported`**; its LEDs show "no data"; the rest runs |
| stream RPC missing or retyped | no telemetry; no-link signature (§6.6) |
| **any field a gated sequence reads is `Unsupported`** | **that sequence refuses to arm.** Hard rule. |

There is no second failure path: **a failed check *is* `Unsupported`**, which the state
model (§5) and LED policy (§6) already handle. Preflight only decides which fields get it.

**No automatic remapping.** If `gear` vanished and `landing_gear` appeared, the app does not
guess they are the same field. A human confirms.

**What no check can catch:** a field that keeps its name and type but changes meaning. The
Milestone 1 observation logger is the only defence, and the schema diff is the prompt to
run it.

---

## 11. UI

### 11.1 The SEM is the UI

Normal operation needs **no window**. The app runs headless and the LEDs are the interface;
a second screen competing with them would be a design failure. A screen exists only for the
three moments the LEDs are not enough: *is it alive*, *first-time setup*, and *why is this
LED wrong*.

### 11.2 A native Windows app: tray icon + WebView2 window

A real Windows app — its own window, taskbar entry, icon and installer — with the UI drawn
in HTML inside it. **`pywebview`** hosts the page in **WebView2** (Edge Chromium), the same
control Microsoft's own apps use; it can even host it in a **WinUI 3** window
(`gui="winui3"`). No browser is involved and none needs to be open.

- **Tray icon** (`pystray`). Colour = overall state: green running, amber degraded (some
  field `Unsupported`), red no link or no SEM. Menu: open window, reprobe, quit.
- **Main window** opens at launch (you just started the app) or from the tray —
  `--minimized` starts it in the tray only. **It never raises itself** — no focus grabs on
  events, ever — the hard requirement against a fullscreen game.
- **Closing the window hides it**; the app keeps running in the tray. (`webview.start()`
  returns when the last window is *destroyed*, so close is intercepted and turned into hide.)

Why WebView2 inside a native window rather than native widgets:

- The same page works in the window **and** on a tablet on the rig (opt-in, below).
- Drawing 8 two-colour LEDs with real firmware blink is trivial in CSS.
- Everything stays in Python, in one process. No Qt in the dependency tree.
- WebView2 ships with Windows 11, so the packaged `.exe` (PyInstaller) has no runtime to
  install there.

**Threading** (verified in `pywebview`'s docs): `webview.start()` must own the **main
thread** and blocks. The app's `asyncio` loop — telemetry, HID, policy, the page's SSE feed —
runs on a background thread, passed in via `event_loop=`. UI calls from the loop are
marshalled to the GUI thread; the loop never touches native UI directly. `pystray`'s
coexistence with this layout (`run_detached`) is confirmed at scaffold time.

**Not chosen:** a full C# / WinUI 3 app. It means two languages or a full rewrite, and it
would cost the runtime schema loading of §10.2, which is proven in Python's `protobuf` and
not checked for C#. A Textual TUI is the cheap fallback.

**Security.** The page is served on `127.0.0.1` only, and requests whose `Host` header is
not a loopback name get 403 — so a web page cannot reach the app by DNS rebinding. LAN access (for the tablet) is an
explicit opt-in and **requires a token once phase B exists** — phase B adds endpoints that
inject game input, and those must never be reachable unauthenticated from the network.
Phase A is read-only, which is what makes it safe to build first.

### 11.3 Pages

**Phase A — read-only:**

1. **Status.** Every preflight check, green / amber / red with its reason. Channel, version
   label, fingerprint, the schema diff (§10.4), telemetry link, devices found.
2. **Virtual SEM.** The 8 LEDs exactly as commanded, with real blink, on the page selected by
   the knob. **Click an LED** → the rule that drove it, the fields it read with their
   tri-state values, and the bytes sent. *"Why is B2 dark?"* becomes one click.
3. **Raw telemetry.** Live field table.

The virtual SEM also runs **with no hardware attached**, and against a recorded session
replayed from disk — so the whole policy layer can be developed and tested without a VKB
plugged in (§12).

**Phase B adds:** sequence state (current stage, which interlock is holding it), a macro
log, and a stop button.

**Not built:** a config editor. TOML stays hand-edited; a form editor for job pages is a lot
of UI for something edited a handful of times. No setup wizard either — `discover_vkb.py`
plus the Status page cover it.

---

## 12. Testing

Nothing in the core requires a game or hardware. **In place now (83 tests, `uv run pytest`):**

- **Encoder vs two oracles.** `hypothesis` checks every input against MobiFlight's packing
  *and* pyvkb's, transcribed independently, plus a golden vector worked by hand. A
  deliberate byte-order mutation is caught. pyvkb's own doctest vector is stale and unused.
- **Schema probe on a fake exe**: noise, a version resource, a decoy name-only string,
  files stored in reverse dependency order. Separately, the full reference schema
  (sc-telemetry-api, compiled outside the repo; it has no licence, so it is not vendored)
  was embedded in 2 MB of random bytes: extracted byte-identical, all 24 phase-A
  requirements pass.
- **Preflight cache**: a stat hit is proven not to read the exe (bytes swapped under an
  unchanged mtime); touch-only reprobes; patched schemas are diffed and the diff persists.
- **Diffing writer** against a fake HID sink: only changed LEDs sent, large updates split,
  failed sends retried, reset resends all.
- **Status server**: JSON, SSE stream, Host-header refusal. The whole app was run headless
  end to end against the fake exe.
- **Not covered**: `ui/shell.py` (pywebview + pystray) — Windows-only glue, written to their
  docs, unrun. Everything touching real HID — Milestone 0.

**Next:**
- **Recorded telemetry fixtures** — capture a real session to JSONL, replay through the
  policy, assert LED outputs. A regression suite needing neither game nor sticks, and the
  means of developing on macOS.
- **Fake clock** to test latches and the minimum-hold behaviour.

---

## 13. Open questions

**Resolved by Milestone 0 (hardware, no game):** the two remaining items in §2.7.
The other five original unknowns — product IDs, the SEM LED id map, colour capability,
the alternate colour modes and the VKBDevCfg question — were closed by reading
MobiFlight's source and shipped definitions instead.

**Resolved by Milestone 1 (game running, logging):**

1. ⚠ **Does the Hull C spindle report through `transformation`?** The only candidate route;
   no cargo field exists. Test: run the logger, extend the spindle, watch field 4. If it
   does not track, the options are to shadow the commanded state (honest but desynchronizes)
   or to drop the indicator. There is no third route in this schema.
2. ⚠ **Does `WeaponState.name` report the mining head?** Determines whether the Mining page
   has any real content.
3. ⚠ **Are `vtol` and `transformation` genuinely populated on 4.10.3?** The schema header
   says everything unmarked is identical on 4.10.3, but the author's observations for those
   two fields come from the 5.0-era section.

**Needs a file from the user:**

4. **Exact SC action names.** 4.10.3 has no `ListTriggerableActions`, so the authoritative
   source is the exported keybind XML (`USER/Client/0/Controls/Mappings/`). Needed before
   any macro or sequence can be written — action names must not be guessed.

---

## 14. Sources

All unofficial. No CIG documentation exists for any of this.

- `sc-telemetry-api` — reverse-engineered field reference, checked-in `.proto`:
  <https://github.com/SpartanWolf723/sc-telemetry-api>
- `sc_make_proto` — dumps the schema from `StarCitizen.exe`:
  <https://github.com/Purzifal/sc_make_proto>
- **MobiFlight Connector — the authoritative VKB LED implementation.** `VKBLed.cs`,
  `VKBLedContainer.cs`, `VKBDevice.cs`, and the shipped LED id tables in
  `src/MobiFlightConnector/Joysticks/vkbsim/*.joystick.json`:
  <https://github.com/MobiFlight/MobiFlight-Connector>
- MobiFlight VKB docs — firmware requirement, LED id lookup, bicolour mixing:
  <https://docs.mobiflight.com/game-controllers/vkb/led-support/>
- `pyvkb` — secondary protocol reference (Gladiator K only); corroborates the bit packing,
  contradicted on the CRC:
  <https://github.com/ventorvar/pyvkb>
- VKB forum, SEM/FSM-GA LED colour restrictions:
  <http://forum.vkb-sim.pro/viewtopic.php?t=6302>
- Comms Array (keybind-press approach rather than remote commands):
  <https://commsarray.com/>
- RSI Spectrum, "Official API is here - sort of":
  <https://robertsspaceindustries.com/spectrum/community/SC/forum/50172/thread/official-api-is-here-sort-of>
