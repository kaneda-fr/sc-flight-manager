# SC Flight Manager

Star Citizen telemetry → VKB SEM LEDs, with job-aware controls.
Design: [docs/plans/2026-11-28-sc-flight-manager-design.md](docs/plans/2026-11-28-sc-flight-manager-design.md).

Status: **phase 0 scaffold.** Schema probe and checks, LED encoder, device layer, discovery
tool, status app. Telemetry → LED policy (phase A) is next.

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
