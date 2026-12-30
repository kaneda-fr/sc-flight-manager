# AGENTS.md

Rules for anyone, human or coding agent, changing this repo. Read this before editing.

## What this is

A Windows app that reads Star Citizen's local telemetry (gRPC, 127.0.0.1:2942) and drives
VKB Gladiator EVO and SEM LEDs, with job-aware macros later. Behaviour, hardware facts and
phasing live in [docs/plans/2026-11-28-sc-flight-manager-design.md](docs/plans/2026-11-28-sc-flight-manager-design.md).
The design doc is the source of truth: when code and doc disagree, fix one of them in the
same change and say which.

## Commands

```
uv sync                    # install
uv run pytest              # all tests; must pass before any commit
uv run pytest tests/test_vkb_protocol.py -q   # one file
uv run scfm                # on macOS: mock mode (synthetic telemetry; --no-mock to disable)
uv run scfm --headless     # status page only, works on macOS/Linux
uv run scfm --headless --dev   # plus the read-only debug port on the network
uv run python -m scfm.dev      # its client (connect HOST, info, tail, pull ...)
```

Python 3.12, managed with uv. Add dependencies with `uv add`, never by hand-editing the lock.

## Hard rules

- **No protobuf codegen.** The schema is read from StarCitizen.exe at launch and loaded with
  `DescriptorPool.AddSerializedFile`. Bind fields by name, never by number; numbers change
  between patches.
- **Every field the app reads is listed in `scfm/schema/requirements.py`.** A new field read
  without a requirement is a bug: preflight cannot mark it Unsupported after a patch.
- **Degrade, don't remap.** A missing or changed field becomes Unsupported. Do not guess a
  replacement field.
- **Don't commit game data or third-party sources.** No dumped schemas (`schema-*.pb`), no
  copies of the unlicensed community `sc-telemetry-api` protos, no StarCitizen.exe excerpts.
  Test fixtures build their descriptors in code (`tests/schema_fixtures.py`).
- **Game files are read on the player's PC only** (`scfm/gamedata`): nothing from `Data.p4k` is shipped or committed,
  and encrypted entries are never decrypted. It leaves the PC only through dev mode, when the player's own computer
  asks for it; what arrives there stays in `~/.cache/scfm/remote/`.
- **VKB protocol facts come from MobiFlight's VKB support** (authoritative) with pyvkb as a
  secondary source. Cite the source in the design doc when you add or change a hardware fact.
  Unverified facts stay marked as unverified until `tools/discover_vkb.py` confirms them.
- **The status server stays loopback-only.** Keep the Host-header check in
  `scfm/ui/server.py`; never bind to anything but 127.0.0.1.
- **One exception, requested by the user: the dev port** (`scfm/dev/`, design doc §11.4). Off
  unless `--dev` or the window's *Dev mode* switch, which is never saved; GET routes only; a
  token is required; private or loopback peers only; no `Origin`. Never give it a
  callback that acts (game action, passphrase, settings).
- **Redact before storing or serving.** Game.log lines, frames and app log records go through
  `scfm/telemetry/redact.py`. A new way out of the app must use it.
- **The core never blocks the event loop.** Blocking work (file probe, HID, process scan)
  goes through `asyncio.to_thread`.
- `webview.start()` must own the main thread; the asyncio core runs on its own thread.

## Testing

- Write the failing test first, then the code.
- Hardware is behind a sink interface (`LedWriter(sink)`); test with a fake sink, not mocks
  of `hid`.
- Code that needs Windows or real devices (`scfm/ui/shell.py`, HID calls) cannot be tested
  here. Say so in the change description instead of claiming it works.

## Commits

Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`), one logical
change per commit, tests passing. Never commit secrets, `.env`, `discovery.json` or caches.

## Layout

```
scfm/schema/      locate exe, probe embedded schema, load pool, verify, diff
scfm/mock/        mock mode: hand-built schema, generated session, no-op actions
scfm/gamedata/    base layouts and contract reputation from the player's own Data.p4k
scfm/vkb/         LED report encoder, inventory (ids, PIDs, buttons), HID devices
scfm/ui/          aiohttp status server, status page, tray + window shell
scfm/dev/         dev mode: debug port (server, rings, token) and its client
scfm/preflight.py launch checks with a per-exe cache
scfm/supervisor.py  re-check loop (5 s), publishes to the status hub
tools/            discover_vkb.py (hardware discovery), dump_schema.py
tests/            pytest + hypothesis
```
