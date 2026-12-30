# SC Flight Manager — Design

**Created:** 2026-11-28 · **Reviewed:** 2026-12-21
**Target contract:** Star Citizen **5.0.0 PU**, official CIG SDK; actual installed schema is checked at runtime.
**Hardware:** 2 × VKB Gladiator NXT EVO + GNX SEM side extension module
**Host:** Windows (the game and the VKB HID stack are both Windows-only)

---

## 1. Purpose

Bridge Star Citizen's telemetry to VKB SEM LEDs and show useful travel information in the
optional window. Buttons remain bound directly in-game. The app currently sends no game
actions; it reads telemetry and writes hardware LED reports.

- **EVO sticks:** immediate flight controls stay directly bound in Star Citizen.
- **SEM:** Combat/Hauling LED pages reflect observed systems; native button bindings stay
  unchanged when the app page changes. Mining/Salvage pages remain placeholders.
- **Quantum travel (cockpit only):** destination, distance and time remaining,
  spool/calibration progress and fuel. This is the current quantum leg, not an itinerary.

The [5.0 review](2026-12-21-5.0-pu-review.md) records the changes and remaining live checks.
Hardware observations below retain their original provenance; this review did not run on
Windows or connect to a real ship or VKB device.

---

## 2. Verified constraints

The telemetry contract below was checked against CIG's official 5.0.0 SDK and guide.
Schema availability is not proof that every vehicle populates every field. The extracted
schema from the running executable remains the decoding authority (§10).

### 2.1 Transport

| Item | 5.0 contract / app behavior |
|---|---|
| Endpoint | Plaintext gRPC at `127.0.0.1:2942` |
| Service | `sc.game.telemetry.v1.GameTelemetryService` |
| Read RPC | `TelemetryStream(TelemetryStreamRequest)` → stream of `TelemetryStreamResponse` |
| Authentication | `authorization: Bearer <passphrase>` metadata on each RPC |
| Enablement | Options → Comms, FOIP & Head Tracking → Game Telemetry; copy its passphrase into the app |
| Rate | Guide default: 50 ms (20 Hz). Process actual frames; do not assume a fixed rate. |
| Actions | Separately enabled; `ListTriggerableActions` / `TriggerGameAction` exist, but this app does not call them |

The passphrase is held in memory. Sources, in precedence order: entry in the local window
(`manual`), `SCFM_TELEMETRY_PASSPHRASE` (`env`), and the game profile (`profile: <channel>`,
`scfm/telemetry/profile.py`): `<channel root>/USER/Client/<any>/Profiles/default/attributes.xml`,
attribute `GameTelemetryPassphrase`, the same file CIG's StarDeck plugin reads (channel root =
folder holding `Bin64`; path segments matched case-insensitively; newest file first; values
outside 1–128 printable ASCII are skipped). Only the source is put in status JSON, never the
value; nothing goes in recordings, app config or logs.
`UNAUTHENTICATED` stops automatic retries; while waiting, the app re-reads the profile when
its mtime changes (at most every 5 s) and applies a different passphrase on its own, unless
one was typed in the window this session. A user update reconnects the stream. Other disconnects retain bounded retry/backoff.

The old 4.10 `GRPC_CLIENT_SERVER_ENABLED` instructions are no longer the setup path for
5.0. There is no need to enable Game Telemetry Actions for LEDs or the travel card.

### 2.2 Frame structure and freshness

Frames include `header` and `game` even in menus. `actor`, `vehicle`, `weapons`, `events`,
`force_feedback`, `turret` and other context-dependent data may be absent. An absent actor
or vehicle is not a disconnected stream. A complete new snapshot replaces the previous
ship state; do not carry a previous ship's travel values across seat exit or a new spawn.

`FrameHeader.sequence` increases for newly built frames. The client ignores repeated or
older sequence values; after 1.5 s without a new one, it reports `waiting`. The same timer
handles silence. Sequence tracking resets per connection. If its schema is incompatible,
preflight reports it unsupported and freshness falls back to frame arrival time.

### 2.3 Fields read by this app

The manifest in `scfm/schema/requirements.py` verifies field names, exact types,
cardinality, optional presence and enum names. `scfm/state/translate.py` declares the
fields each typed state value reads. Tests check manifest coverage.

Existing LED rules use gear, landed state, transformation, radar altitude, fuel, selected
power booleans and annunciators, doors, weapon readiness and countermeasure counts.

The travel card adds:

| Path under `vehicle.state` | Contract | Presentation |
|---|---|---|
| `quantum_travel.state` | `QuantumTravelState` enum | OFF / IDLE / ALIGNING / TRAVELING / COOLDOWN. IDLE lasts through calibration and lock; ALIGNING only the last 0.1 s (one real jump, 2026-12-27) |
| `quantum_travel.destination` | Optional `LocationName` | Localized `display_name`, stable `id` fallback |
| `quantum_travel.eta_seconds` | Optional float | Time remaining; only displayed while traveling |
| `quantum_travel.remaining_distance_m` | Optional double | Remaining path distance; only displayed while traveling |
| `quantum_travel.spool_ratio` | Float 0–1 | Spool percentage |
| `quantum_travel.calibration_ratio` | Float 0–1 | Calibration percentage |
| `flight.instruments.quantum_fuel` | Optional float 0–1 | Quantum fuel percentage; present zero means empty |

Destination can be absent, including travel without a visible named destination. ETA and
distance may disappear before arrival when interrupted. Do not infer completion from an
absent value or a transition to COOLDOWN. Progress percentages describe the drive, not
percentage of route completed. No route duration, speed estimate or total itinerary is
fabricated from these values.

### 2.4 Available in 5.0, not yet integrated

`VehicleState.shields`, `health` and `master_mode` are now published in the official
schema. The previous “unreadable until 5.0” blocker is resolved at the contract level.
They still need typed-state integration, LED policy choices and representative live data.
A1 continues to use the existing shield annunciator/power rules; grip LEDs do not yet
show master mode. Actor vitals are also not integrated into a Salvage/EVA page.

CIG says `force_feedback` is not currently filled. It is not a usable feedback source
for this release; the EVO hardware also has no force-feedback motor.

### 2.5 Mining, salvage and cargo

This change adds no mining/salvage process or cargo-layout telemetry. Do not infer these
states from a button press, weapon name or the presence of a broader SDK message.
The Mining and Salvage UI selections remain explicitly marked “not built”.

### 2.6 Known data hazards

| Field | Handling |
|---|---|
| `radar_altitude` | Existing non-optional zero/FLT_MAX ambiguity remains; no false near-ground warning. |
| `hydrogen_fuel` | Non-optional float; existing zero-as-unknown handling remains. |
| `quantum_fuel` | Now optional: missing → Unknown; present zero → Known(0). Old scalar schema → Unsupported. |
| Optional ETA/distance | Missing → Unknown, never zero; negative or non-finite → Unknown. |
| Spool/calibration/fuel ratios | Accept finite 0–1 only. A present message's non-optional ratio defaults to zero. |
| Non-optional booleans | Proto3 omission and false cannot be distinguished. |
| Unknown enum / incompatible schema | Unknown / Unsupported respectively; never guess a remapping. |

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
2. **SW1 and SW2 are 3-position switches with a reported centre**, not toggles.
   Keep those positions available for native bindings; no preset macro is implemented.
3. **The mode knob has exactly 4 positions** — a precise fit for the four jobs, with no
   paging gymnastics and nothing left over.
4. **The Flaps lever has 4 positions, not 2.** Preserve this hardware fact when
   designing native bindings. The earlier automatic sequence proposal is withdrawn (§9).
5. **The gear lever has a centre detent** (Down / Neutral / Up), so commanded gear state is
   genuinely tri-state and can be compared against telemetry's `gear` enum directly.
6. **The EVO sticks carry 6 unused LEDs, one true RGB per stick.** Full colour is available
   on the sticks even though the SEM is bicolour. Worth keeping for a page-invariant global
   signal (link-lost, master caution) where colour matters most — see §6.6.

---

## 3. Phasing

| Phase | Scope | Status |
|---|---|---|
| **0** | Discover and validate actual EVO/SEM LED interfaces and IDs | Hardware validation still required |
| **A** | Telemetry → Combat/Hauling LEDs, device identification and editable LED map | Implemented; live validation required |
| **A / 5.0** | Passphrase authentication, optional quantum fuel, sequence freshness, quantum travel card | Implemented; live validation required |
| **B** | Player-requested single game actions / input layers | Future design; no action calls implemented |
| **C** | Shield charge, hull health, master-mode LEDs and actor-vitals page | Schema available; policy and implementation pending |

The original vJoy/multi-step macro plans are superseded by §7–9. Mining and Salvage remain
unimplemented; do not present a page selector as evidence that those pages work.

---

## 4. Architecture

**One hard rule: the protobuf message never escapes the transport layer.**

```
BUILT (schema, hardware and app foundation)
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
                        [--record-limit-gb N] [--dev [--dev-port N]]
scfm/dev/               dev mode (§11.4): read-only debug port and its client

BUILT (phase A — see 2026-11-29-phase-a-plan.md)
scfm/telemetry/         gRPC client: link state, reconnect, backoff; JSONL record/replay
scfm/state/             ShipState — tri-state, translate (the one reader), latches
scfm/policy/            (ShipState, page) -> 8 described LEDs  [pure]; -> LED configs
scfm/core.py            frames -> state -> policy -> status hub + coalesced HID writes;
                        SEM device selection
scfm/ui/quantum.py      current-leg presentation; unavailable/stale values cleared
scfm/ui/static/        hardware status, quantum card, session passphrase input

FUTURE DESIGN
scfm/output/            supported single-action adapter; not implemented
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

A future player-requested action feature should use a separate adapter after its
semantics have been reviewed. No game-output adapter or sequence runner is implemented.

### Task layout

- **Task 1** — telemetry reader → updates the state store
- **Task 2** — on state change: evaluate policy → diff → write HID
- **Task 3** (future) — deliberately requested input → supported single-action adapter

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

`annunciators.hit` can appear for a single frame. At 20 Hz that is ~50 ms, below reliable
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
  being what actually kills mining runs. Deferred until a validated state source or
  guess is confirmed.
- **Salvage / EVA** — reframed deliberately. There is no salvage state either, but salvage
  work can involve leaving the ship. Actor vitals could support oxygen, breathable
  atmosphere, radiation, temperature, health and locomotion indicators. This is a future
  survival page, not an implemented salvage-process monitor.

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

- **Gunfire muzzle flash** (`force_feedback.gunfire`). CIG says the force-feedback
  frame is not currently populated. No gunfire-driven LED behavior is implemented.
- **Cyan and white** throughout. Not reachable if the SEM is bicolour (§2.7). The colour
  language is red / green / amber × {solid, slow, fast, ultra}. Blink rate reads faster in
  peripheral vision than hue does, so this is a smaller loss than it appears.
- **Master mode on the grip LEDs.** The 5.0 schema exposes it; policy and live
  validation are still pending. Never shadow keypresses as a substitute for telemetry.

### 6.6 No-link signature

The original strategy never defined what the panel does when the game is shut.

**All 8 LEDs amber-slow in unison.** No real flight state produces that, so: dark = app
not running, amber pulse = app running but no game link, colour = live.

---

## 7. Output path — future work

Native game bindings remain the current output path for the user's buttons and levers.
Changing an LED page changes indicators only. No `TriggerGameAction` call is implemented.

The official 5.0 API requires a separate Game Telemetry Actions opt-in and explicit player
interaction. A future adapter should discover allowed actions, honor returned errors and
rate limits, and send a single requested action. It must not turn telemetry observations
into an automatic control loop. vJoy is no longer a prerequisite imposed by missing RPCs.

## 8. SW1 / SW2 — proposal withdrawn pending redesign

The previous reset-and-repeat power macros were an unimplemented 4.10 proposal. They are
not the current 5.0 plan: boolean power telemetry does not establish a precise allocation,
and a relative sequence cannot promise a confirmed percentage. Keep native bindings until
specific supported single actions and their semantics have been validated.

## 9. Flaps lever — proposal withdrawn pending redesign

The earlier multi-step takeoff/landing/disembark controller was never implemented or
validated on a live ship. It should not be described as working. Keep the lever natively
bound; telemetry can indicate observed state without automatically operating doors,
engines or main power. Any future assisted workflow needs a separate design review and
explicit player action at each stage.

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
6. connect   127.0.0.1:2942 with Bearer passphrase; retry transport errors, pause on auth errors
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

**Explicit manifest with coverage checks.** `requirements.py` declares the verified
fields. Translation specs declare their reads, and tests assert those reads are covered.
The telemetry client separately verifies the sequence header before reading it. Per-rule
automatic collection is a future refactor, not the current implementation.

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
| fingerprint seen before | reuse descriptors; rerun current requirements |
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

### 11.1 LEDs plus an optional travel display

The SEM supplies immediate state feedback without a window. The optional window also
provides useful in-flight information: destination, quantum distance/time and arrival,
plus setup, connection status and schema diagnostics. It never steals focus from the game.

### 11.2 A native Windows app: tray icon + WebView2 window

A real Windows app — its own window, taskbar entry, icon and installer — with the UI drawn
in HTML inside it. **`pywebview`** hosts the page in **WebView2** (Edge Chromium), the same
control Microsoft's own apps use; it can even host it in a **WinUI 3** window
(`gui="winui3"`). No browser is involved and none needs to be open.

- **Tray icon** (`pystray`): a gauge around a ship (`scfm/ui/icon.py`, user, 2026-12-27), also the program's and the
  installer's icon. Its arc's colour and length = overall state: green running, amber degraded (some
  field `Unsupported`), red no link or no SEM. Menu: open window, reprobe, quit.
- **Main window** opens at launch (you just started the app) or from the tray —
  `--minimized` starts it in the tray only. **It never raises itself** — no focus grabs on
  events, ever — the hard requirement against a fullscreen game.
- **Closing the window hides it**; the app keeps running in the tray. (`webview.start()`
  returns when the last window is *destroyed*, so close is intercepted and turned into hide.)

**macOS (development only).** The shell runs without a tray icon (`pystray`'s detached mode
clashes with `pywebview` owning the main thread), so closing the main window quits the app
and `--minimized` is ignored. The cockpit opens in native fullscreen on the Xeneon's own
screen, because macOS keeps a normal window below that screen's menu bar.

**Windows: covering the Xeneon.** pywebview sizes a window with its border and then removes the
border, which leaves it about 16 × 39 pixels too small (seen on the user's Xeneon, 2026-12-27). Once
shown, the cockpit window is placed over the display's exact bounds, without taking the focus
(`scfm/ui/fill_screen.py`). A test opens a real window on the Windows CI machine.
The display is recognised by the monitor's own name, "XENEON EDGE", read with `QueryDisplayConfig`;
`EnumDisplayDevicesW` only said "Generic PnP Monitor" (user's PC, 2026-12-27). Its size, 2560 × 720, stays the fallback.

**Xeneon backlight and iCUE** (`scfm/display/control.py`, `/api/xeneon`, choice in `<cache>/xeneon.json`). The
backlight is DDC/CI VCP 0x10 through dxva2; iCUE's separate "Brightness" is on an undocumented USB channel and left
alone (source: aabdelghani/corsair-xeneon-edge-linux, issue 15; facts only). iCUE has no command to leave its widgets,
only the toggling "Switch Display Mode" key (Corsair's guide), so SCFM looks at whose window covers the screen
(`WindowFromPoint`) and presses the key once, only if it is iCUE's when the cockpit opens; closing the cockpit brings
the widgets back only if SCFM left them. Off until the player turns it on. The key is Ctrl+Shift+D, typed into iCUE
by the player and never sent while the game is in front. On the user's PC (2026-12-27) the backlight works and iCUE
obeys that key from SCFM; it did not see F13 or F14, so those are no longer offered. **Not verified:** iCUE's program
name (expected to start with "iCUE"), which the automatic switch relies on.

**Taskbar on the Xeneon.** Windows can only remove the taskbar from all other screens at once, so while the cockpit is
open SCFM hides the `Shell_SecondaryTrayWnd` window of that screen, again every 5 s in case Explorer brings it back, and
shows it when the cockpit closes or SCFM quits. After a crash it stays hidden until the next cockpit closes or Explorer
restarts. The main taskbar is never touched, so it stays if the Xeneon is the main display. **Not verified** on the real screen.

**Mock mode.** The game never runs on a Mac, so on macOS the app starts in mock mode unless
`--replay`, `--exe` or `--no-mock` is given (`--mock` forces it on any OS). Each launch
`scfm/mock/scenario.py` writes a synthetic version 2 recording to
`<cache>/mock/mock-session.jsonl` (a 225 s hauling run: takeoff, quantum travel, landing,
three contracts) and the app replays it as `--replay` would. The schema is the hand-built one
in `scfm/mock/schema.py`, so mock mode proves nothing about the game's real schema. The status
page says MOCK, game actions are accepted and dropped without contacting the game, and
saved state goes under `<cache>/mock/`. No game data or player handle is involved.

Why WebView2 inside a native window rather than native widgets:

- The same page works in the native window and a local browser. LAN/tablet serving is
  a future opt-in feature, not currently enabled.
- Drawing 8 two-colour LEDs with real firmware blink is trivial in CSS.
- Everything stays in Python, in one process. No Qt in the dependency tree.
- WebView2 ships with Windows 11, so the packaged `.exe` (PyInstaller) has no runtime to
  install there.

**Packaging** (user, 2026-12-26). `.github/workflows/windows.yml` runs the tests on Windows, then builds:

- `packaging/scfm.spec`, PyInstaller, one folder rather than one file (which unpacks at every start and draws more
  antivirus false positives). `scfm.exe` has no console; `scfm-console.exe` shares its files and prints.
- `packaging/scfm.iss`, Inno Setup, one-file per-user installer. Program in `%LOCALAPPDATA%\Programs\SC Flight Manager`,
  user data in `%LOCALAPPDATA%\scfm`. "Start with Windows" is off by default. It downloads Microsoft's WebView2
  installer only when the runtime is missing.
- The installer is dark, with our own cockpit picture on its first and last pages (`packaging/setup-panel.svg`) and the
  icon on the others (user, 2026-12-27). The build keeps a picture of its first page (`setup-page`) to look at.
- The app holds the mutex `SCFlightManager`, so the installer asks the user to quit it: killing it would leave LEDs lit.
- `tools/smoke_package.py` tries both in mock mode, then installs, updates and uninstalls. Not covered: the game, VKB
  devices, the Xeneon. Not signed: SmartScreen warns and Smart App Control blocks.

**Threading** (verified in `pywebview`'s docs): `webview.start()` must own the **main
thread** and blocks. The app's `asyncio` loop — telemetry, HID, policy, the page's SSE feed —
runs on a background thread, passed in via `event_loop=`. UI calls from the loop are
marshalled to the GUI thread; the loop never touches native UI directly. `pystray`'s
coexistence with this layout (`run_detached`) is confirmed at scaffold time.

**Not chosen:** a full C# / WinUI 3 app. It means two languages or a full rewrite, and it
would cost the runtime schema loading of §10.2, which is proven in Python's `protobuf` and
not checked for C#. A Textual TUI is the cheap fallback.

**Security.** (The status page and cockpit; the dev port of §11.4 is separate.) The page is served on `127.0.0.1` only, and requests whose `Host` header is
not a loopback name get 403 — so a web page cannot reach the app by DNS rebinding. LAN access (for the tablet) is an
explicit opt-in and **requires a token once phase B exists** — phase B adds endpoints that
inject game input, and those must never be reachable unauthenticated from the network.
Phase A sends no game actions; its local write endpoints configure LEDs and credentials.
The only outbound calls go to GitHub, for the version check below, and to the public UEX API (`api.uexcorp.uk`), for station and terminal data: the cargo
route planner (run by the app when the cargo contracts, hold size or quantum destination change, cockpit plan WP22;
also distances, by terminal id) and the services of
the current location, which the running app looks up on its own when the location changes (terminal and location
catalogs, cached 12 h; no press needed). Neither sends the player handle, ids, passphrase or location names: the
catalogs are fetched whole and matched locally.
The player can turn UEX off (*Online data* on the status page, `POST /api/uex`, `scfm/uex_setting.py`). The gate is in
the one client (`UexDistances.enabled`): off, every lookup is refused, cached or not, so no request leaves. The choice is
published as `uex.enabled`; each service watches it and stops, or starts again, at once: `trade`, `trade_loops` and
`haul_route` become `unavailable` with the reason, `location_services` is None, a pinned loop keeps its last numbers. On
by default; kept in `<cache>/uex.json`, shared with mock mode. A file that cannot be read means off.
**Version check** (`scfm/update_check.py`, published as `update`, `POST /api/update` with `check`, `open`, `install` or `auto`): the
list of releases at `api.github.com` is read at launch (again after 1 and 10 minutes if it fails) and when the player
presses *Check for updates* (*Updates* on the status page). It is the only check button (user, 2026-12-30: *Refresh* removed;
the game, devices and telemetry are checked again every 5 s). The highest `vX.Y.Z` wins, pre-releases included
(all of them up to 0.1.10), which GitHub's "latest release" leaves out. The request carries no player data and no version. Nothing is
downloaded or installed by itself: the player opens the release page in their browser, at an address built from the
version number, never taken from the reply, or presses *Install*. The check at launch is on by default; kept in `<cache>/updates.json`, a file that cannot be
read means off, and the button works either way. Not shown on the cockpit. The installed version is on the window's top row, before the last check. One button at a time (user, 2026-12-29):
*Check for updates*, or once a version is found *Install x.y.z* in its place, with *Updates* moved to the top of the page
and the window scrolled to it, once, when the version is found (user, 2026-12-30);
*Open the download page* only for a copy that cannot install, or beside *Install* after a failure.
**Install** (`scfm/update_install.py`), offered only on Windows, in a copy the installer put there (`unins000.exe` beside
the program), and when GitHub lists a size and SHA-256 for `SCFM-Setup.exe`. The file is downloaded over HTTPS to
`<cache>/update/`, from an address built here, and refused and deleted unless size and SHA-256 match. This catches a damaged
or swapped file, not a release made by someone who took over the GitHub account: the files are not signed yet. Then SCFM
trades its mutex `SCFlightManager` (`AppMutex`: a hand-started installer asks the player to quit) for
`SCFlightManagerClosing`, starts the installer with `/SILENT /relaunch=1` and quits the normal way, LEDs off. The installer
shows its progress, waits up to 30 s for that second mutex to go, replaces the files, keeps the *Start with Windows* choice
and starts SCFM. If it cannot start, SCFM takes its mutex back and stays open. `tools/smoke_package.py --setup` plays the
handover on the Windows build machine.
The route's quantum fuel is local only: fuel per Gm is learned from the player's own jumps (`scfm/qt_fuel.py`,
`<cache>/qt_fuel.json`) and published as `quantum.fuel_per_gm` / `fuel_samples` / `fuel_rate_live` (a provisional rate during a jump); method and limits in the
cockpit plan, "Route QT fuel".

### 11.3 Pages

**Phase A — read-only:**

1. **Status.** Every preflight check, green / amber / red with its reason. Channel, version
   label, fingerprint, the schema diff (§10.4), telemetry link, devices found.
2. **Virtual SEM.** The 8 LEDs exactly as commanded, with real blink, on the page selected by
   the knob. **Click an LED** → the rule that drove it, the fields it read with their
   tri-state values, and the bytes sent. *"Why is B2 dark?"* becomes one click.
3. **Quantum travel.** On the cockpit only since 2026-12-27: the user had it removed from the
   status page, which repeated it. State badge, destination, remaining path distance, remaining time,
   drive spool/calibration and quantum
   fuel.
   Distance uses m/km/Gm; duration uses mm:ss or h:mm:ss. Zero is a valid reading.
   Missing values show “—”; incompatible fields show “Unsupported”. Estimates clear on
   interruption, missing vehicle, stale stream or app connection loss. There is no
   independently ticking countdown once telemetry stops. A two-second browser freshness
   guard also clears readings when the SSE transport stays open but stops delivering data.
4. **Connection** (its own section of the status page). In-memory passphrase input, explicit authentication error and reconnect.
   The secret is never returned in status, stored in the browser or written to app config.

The raw live-field table remains a future diagnostic view, not a shipped feature.

The virtual SEM also runs **with no hardware attached**, and against a recorded session
replayed from disk — so the whole policy layer can be developed and tested without a VKB
plugged in (§12).

**Future controls:** require a fresh single-action design (§7); no sequence or macro UI is shipped.

**Not built:** a config editor. TOML stays hand-edited; a form editor for job pages is a lot
of UI for something edited a handful of times. No setup wizard either — `discover_vkb.py`
plus the Status page cover it.

---

### 11.4 Dev mode and session recordings

Spec: [2026-12-23-dev-mode.md](2026-12-23-dev-mode.md).

**Recordings** (always on while the link is live): every frame and every Game.log line, in
`<cache>/recordings/`. A file is closed at 100 MB (compressed) and the next opens; each has the
schema, the matched-line backlog and the last tracked contract details, so it replays alone. All
together stay under `--record-limit-gb` (default 5), the oldest deleted first; `--record PATH` is
one file with the same limit and prunes nothing.

**Redaction** (`scfm/telemetry/redact.py`), before anything is stored or served:
`ActorState.player_name` becomes "-"; handles, ids and IP addresses are cut from the known Game.log
forms. Handles and ids are remembered, in memory only, and cut wherever they appear again as a whole
word. Windows user names in paths and the names in quantum-travel and landing-area texts are cut in
place but not remembered: they may be another player's or an ordinary word. So are the names of other
players in the line forms that hold one (lifts and instances, `User:`, `killer`, hosted children,
collisions), found in real logs of 2026-12-27: recordings made before this still hold them.
**Limits:** a value is only removed after a line or frame has revealed it, and names of other players
can still appear in free text (chat, notifications) and in line forms not met yet.

**Dev port** (dev mode; `--dev-port`, default 9242): a second aiohttp app and listener on the home
network, for reading the app from another machine. GET only, and it is given no action, passphrase
or settings callback. Every request needs `Authorization: Bearer <token>` (`<cache>/dev-token`,
owner-only where the OS supports it; deleting it revokes it, a restart makes a new one), a private
or loopback peer, and no `Origin` header. At most 4 streams; a slow one loses items. Plain HTTP,
not encrypted, as Node's inspector is. Both pages show DEV while it is open (`dev` in the hub
snapshot). Routes: `/dev/info`, `snapshot`, `schema`, `actions`, `recent`, `stream`, `perf`,
`recordings[/{name}]`. A recording made before redaction existed (no `"redacted": true` in its
header) is listed but not served. Client: `python -m scfm.dev`.

**Turning it on** (`scfm/dev/mode.py`): the *Dev mode* switch of the status page (`POST /api/dev
{"enabled": true|false}`), or `--dev` at start. It works while the app runs: off, nothing listens,
streams end and the rings are dropped. The choice is never saved, so a network port cannot come back
on its own. *Show token* (`POST /api/dev/connection`) gives this computer's private addresses
(likeliest first, point-to-point VPN links left out), the port and the
token, only on request: the token is never in the hub snapshot or the log, nor on screen by default
(*Copy token* puts it on the clipboard without showing it). Both routes have the status server's loopback, Host and Origin checks.

**Performance** (`scfm/dev/perf.py`, `perf` in the hub snapshot, `/dev/perf?limit=`): only while dev mode
is on, one sample every 2 s, the last hour kept in memory. The game's figures are its own
(`GameFrame.debug`, requirement group `PERF`); its process is never read. One of them, the server's frame rate,
is also read with dev mode off, for `server_health` (cockpit plan, WP48). `front` says whether the game is
the window in front (Windows; null when unknown): on 2026-12-27 the game fell from 40-60 to 6-8 fps twice, with
the time on its main thread, and a game left in the background is the likely, unproven, cause. SCFM's cost counts its web
views (child processes) and is a share of the whole computer; "delay" is how late the event loop ran,
"work per telemetry frame" the time `Core.on_frame` took. When one part takes 80 % or more of a frame the
page names it. Limit: a main thread that waits (a frame-rate cap, a game in the background) may count as busy.
The graphics card's use by the game, by SCFM and in all comes from Windows' "GPU Engine" counters (PDH), as in
the Task Manager; SCFM's processor use is split between telemetry and LEDs, pages (renderer processes) and
drawing (the web view's GPU process). Each sample says whether the cockpit is open; after 10 usable samples of
each, `cockpit_effect` gives the median frame rate with it open and closed. What SCFM costs merely by reading
telemetry cannot be measured by SCFM: compare with the game's own display while SCFM is closed.

**Drawing cost** (`scfm/ui/static/quiet.js`): the pages paint every value at each frame, and the browser redraws
whatever is written, even with the same value. On a recording of the user's (landed, 2026-12-27) the cockpit made
about 220 writes per frame, over 99 % of them identical. `quiet.js`, loaded first by both pages, drops writes that
change nothing; `swap` does the same for new nodes nobody keeps a reference to. `/api/events` also sends a page at
most 10 updates a second (cockpit) or 4 (status page), always ending with the latest state. Whether this was what
slowed the game is not verified.

**Redaction and placeholders:** with 5.0.205 the quantum status "unavailable" was served as "-": a
placeholder had been learned as the player's name. Placeholders and the app's own state words are never
learned; the name field itself is always masked.

**Not verified:** on Windows with the game, the performance figures (graphics card included), the firewall prompt on first start and the token file's
permissions; a real Game.log.

## 12. Testing

Nothing in the core requires a game or hardware. Run **`uv run pytest`** for the current suite.
The original scaffold checks include:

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

**5.0 coverage:** Hand-built descriptors exercise quantum presence/types, missing/legacy
schemas, invalid numeric data, transition/seat-exit clearing and stale-link clearing.
Local real gRPC tests cover Bearer metadata, auth-failure retry suspension, credential
updates during a live stream, and repeated-sequence detection. HTTP tests cover secret
non-disclosure and the existing write-endpoint guards. No CIG proto sources are vendored.

**Next live checks:**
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
   or to drop the indicator. There is no third route in this schema. The Hull B does not: the field
   was absent in every frame of a real flight with its arms extended (2026-12-28). Hull C: not tested.
   There is a third route after all, Game.log: `<Ship Transform Request>` gives each request to extend or retract
   (Hull B, 2026-12-29; `scfm/gamelog/arms.py`). The holo view follows it; the LED still reads the field only.
2. ⚠ **Does `WeaponState.name` report the mining head?** Determines whether the Mining page
   has any real content.
3. **Which ships populate the new quantum/shield/master-mode values?** Capture spooling,
   alignment, a long leg, normal exit, early interruption, no named destination, empty
   fuel, seat exit and reconnect on the actual 5.0 PU executable.
4. **Future game actions.** Query `ListTriggerableActions` only when implementing a
   deliberately requested action feature. Never guess action names from old keybind XML.

---

## 14. Sources

**Official telemetry sources (reviewed 2026-12-21):**

- [CIG SDK version manifest](https://github.com/cig-oss/starcitizen-sdk/blob/main/SDK_VERSION.md):
  5.0.0 contract; prefer this manifest over the website chrome's inconsistent release label.
- [CIG 5.0 telemetry guide](https://developers.robertsspaceindustries.com/sc/sdk/5.0.0/telemetry/):
  setup, authentication, lifetime, presence and action guidance.
- [Quantum travel reference](https://developers.robertsspaceindustries.com/sc/sdk/5.0.0/api/sc-game-telemetry-v1/messages/vehiclequantumtravel/).
- [Official SDK repository](https://github.com/cig-oss/starcitizen-sdk): canonical API/types
  definitions. Consult as reference; continue loading the installed schema dynamically.

**Historical telemetry and hardware sources:**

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
