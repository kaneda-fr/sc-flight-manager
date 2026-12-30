"""Build scfm/data/ships.json (class_name -> cargo SCU, and the longest side in metres) from api.star-citizen.wiki.

    uv run python tools/build_ship_table.py [--out PATH]

Pages through /api/v2/vehicles (meta.last_page) and keeps ships with cargo_capacity > 0.
Capacities are credited to api.star-citizen.wiki in the README. Needs network.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

URL = "https://api.star-citizen.wiki/api/v2/vehicles"
PAGE_SIZE = 100
OUT = Path(__file__).resolve().parent.parent / "scfm" / "data" / "ships.json"


def fetch_page(number: int) -> dict:
    query = urllib.parse.urlencode({"page[size]": PAGE_SIZE, "page[number]": number})
    request = urllib.request.Request(f"{URL}?{query}", headers={"Accept": "application/json",
                                                                 "User-Agent": "scfm-ship-table"})
    for attempt in range(4):        # the API drops the odd TLS handshake
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


def extract(vehicles) -> dict[str, float]:
    ships: dict[str, float] = {}
    for v in vehicles:
        name, scu = v.get("class_name"), v.get("cargo_capacity")
        if isinstance(name, str) and name and isinstance(scu, (int, float)) \
                and not isinstance(scu, bool) and scu > 0:
            ships[name] = max(scu, ships.get(name, 0))
    return dict(sorted(ships.items()))


def sizes(vehicles) -> dict[str, float]:
    """The longest side of each ship, metres: what a square landing pad has to take."""
    out: dict[str, float] = {}
    for v in vehicles:
        name, box = v.get("class_name"), v.get("sizes") or {}
        sides = box.get("length"), box.get("beam")
        if isinstance(name, str) and name and all(type(x) in (int, float) and x > 0 for x in sides):
            out[name] = round(float(max(sides)), 1)
    return dict(sorted(out.items()))


def build(fetch=fetch_page, today: datetime.date | None = None) -> dict:
    ships: dict[str, float] = {}
    longest: dict[str, float] = {}
    page, last = 1, 1
    while page <= last:
        body = fetch(page)
        last = int(body.get("meta", {}).get("last_page", 1))
        ships.update(extract(body.get("data", [])))
        longest.update(sizes(body.get("data", [])))
        page += 1
    return {"source": "api.star-citizen.wiki",
            "generated": (today or datetime.date.today()).isoformat(),
            "ships": dict(sorted(ships.items())),
            "longest_side_m": dict(sorted(longest.items()))}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args(argv)
    table = build()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(table, indent=1) + "\n", encoding="utf-8")
    print(f"{len(table['ships'])} ships with cargo -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
