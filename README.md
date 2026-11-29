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
