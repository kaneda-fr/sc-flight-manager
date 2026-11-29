"""Milestone 0: confirm the VKB hardware facts that source code cannot.

  uv run tools/discover_vkb.py list
  uv run tools/discover_vkb.py leds    --path <path> [--ids 0-31] [--checksum]
  uv run tools/discover_vkb.py colors  --path <path> --id <n>
  uv run tools/discover_vkb.py buttons --path <path> [--seconds 30]

Answers, per design doc §2.7: the EVO + SEM composite PID (list); which LED id
lights which position on an EVO base (leds); whether green/red alternation and
the dim-green "pattern OFF" trap behave as MobiFlight implies (colors); whether
the mode knob holds its position button or only reports edges (buttons).

Results are appended to discovery.json. Send that file back.
Close VKBDevCfg first: it can hold the device and overwrite LEDs.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scfm.vkb.device import open_device, scan_devices  # noqa: E402
from scfm.vkb.protocol import (  # noqa: E402
    Bicolor, ColorMode, LedConfig, Pattern, alternating, bicolor, build_report,
)

RESULTS = Path("discovery.json")


# ---- pure helpers (tested) ----

def parse_ids(text: str) -> list[int]:
    ids: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            raise ValueError("empty id")
        lo, _, hi = part.partition("-")
        a, b = int(lo), int(hi or lo)
        if a > b or not 0 <= a <= 255 or not 0 <= b <= 255:
            raise ValueError(f"bad range {part!r}")
        ids.extend(range(a, b + 1))
    return ids


def changed_bits(old: bytes, new: bytes) -> list[tuple[int, int, bool]]:
    out = []
    for i, (a, b) in enumerate(zip(old, new)):
        for bit in range(8):
            if (a ^ b) >> bit & 1:
                out.append((i, bit, bool(b >> bit & 1)))
    return out


def set_bits(report: bytes) -> list[tuple[int, int]]:
    return [(i, bit) for i, b in enumerate(report) for bit in range(8) if b >> bit & 1]


# ---- commands ----

def cmd_list(_args) -> dict:
    found = []
    for d in scan_devices():
        i = d.info
        found.append({
            "path": i.path.decode(errors="replace"), "pid": f"0x{i.pid:04X}",
            "known_as": i.known_as or "UNKNOWN (EVO + SEM is expected here)",
            "product": i.product, "serial": i.serial, "release": f"0x{i.release:04X}",
            "usage": f"{i.usage_page:#x}/{i.usage:#x}", "interface": i.interface,
            "feature_reports": d.feature_reports, "led_interface": d.led_interface,
        })
    if not found:
        print("No VKB devices (VID 0x231D) found.")
    for f in found:
        mark = "  <-- LED interface" if f["led_interface"] else ""
        print(f"{f['pid']}  {f['known_as']:38s} release {f['release']}  "
              f"usage {f['usage']}  if {f['interface']}{mark}\n    path: {f['path']}")
    return {"devices": found}


def _send(dev, configs, checksum: bool) -> int:
    return dev.send_feature_report(build_report(configs, checksum=checksum))


def cmd_leds(args) -> dict:
    ids = parse_ids(args.ids)
    dev = open_device(args.path.encode())
    seen = {}
    try:
        print("Each id is lit bright green in turn. Type what lit (e.g. 'SEM A1', "
              "'EVO oval'), or just Enter if nothing did. 'q' quits.")
        for i in ids:
            n = _send(dev, [bicolor(i, Bicolor.GREEN)], args.checksum)
            if n < 0:
                print(f"  id {i}: write REJECTED ({dev.error()})")
                seen[i] = "write rejected"
                continue
            answer = input(f"  id {i:3d}: ").strip()
            _send(dev, [bicolor(i, Bicolor.OFF)], args.checksum)
            if answer == "q":
                break
            seen[i] = answer or None
    finally:
        dev.close()
    lit = {k: v for k, v in seen.items() if v}
    print("\nLit:", json.dumps(lit, indent=1))
    return {"leds": {"path": args.path, "checksum": args.checksum, "results": seen}}


def cmd_colors(args) -> dict:
    i = args.id
    steps = [
        ("green (constant)", bicolor(i, Bicolor.GREEN)),
        ("red (constant)", bicolor(i, Bicolor.RED)),
        ("amber (constant)", bicolor(i, Bicolor.AMBER)),
        ("green, slow blink", bicolor(i, Bicolor.GREEN, Pattern.SLOW)),
        ("ALTERNATING green/red, slow", alternating(i, Pattern.SLOW)),
        ("ALTERNATING green/red, fast", alternating(i, Pattern.FAST)),
        ("COLOR2_ALT_1, slow", LedConfig(i, (0, 3, 0), (0, 5, 0), Pattern.SLOW, ColorMode.COLOR2_ALT_1)),
        ("pattern OFF (expected: dim green, not dark)", LedConfig(i, pattern=Pattern.OFF)),
        ("true off: constant at zero (expected: dark)", bicolor(i, Bicolor.OFF)),
        ("all channels lit, colour 1 (is it really bicolour?)",
         LedConfig(i, (7, 7, 7), pattern=Pattern.CONSTANT)),
        ("blue only, colour 1 (expected: dark on a SEM LED)",
         LedConfig(i, (0, 0, 7), pattern=Pattern.CONSTANT)),
    ]
    dev = open_device(args.path.encode())
    notes = {}
    try:
        print(f"LED id {i}. Describe what you see at each step (Enter = as expected).")
        for label, cfg in steps:
            if _send(dev, [cfg], args.checksum) < 0:
                notes[label] = f"write rejected: {dev.error()}"
                continue
            notes[label] = input(f"  {label}: ").strip() or "as expected"
        _send(dev, [bicolor(i, Bicolor.OFF)], args.checksum)
    finally:
        dev.close()
    return {"colors": {"path": args.path, "id": i, "results": notes}}


def cmd_buttons(args) -> dict:
    dev = open_device(args.path.encode())
    events = []
    try:
        dev.set_nonblocking(False)
        print(f"Reading input reports for {args.seconds}s. Turn the mode knob slowly and "
              "LEAVE it in each position for a second; move SW1/SW2 through centre.")
        print("A bit that stays in 'held' while the knob rests = absolute selector.")
        last = None
        end = time.monotonic() + args.seconds
        while time.monotonic() < end:
            data = bytes(dev.read(64, 100))
            if not data:
                continue
            if last is not None and data != last:
                diff = changed_bits(last, data)
                events.append({"t": round(args.seconds - (end - time.monotonic()), 2),
                               "changed": diff, "held": set_bits(data)})
                print("  changed", [f"{b}.{bit}{'+' if on else '-'}" for b, bit, on in diff],
                      "  held", [f"{b}.{bit}" for b, bit in set_bits(data)])
            last = data
    finally:
        dev.close()
    return {"buttons": {"path": args.path, "events": events}}


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for name in ("leds", "colors", "buttons"):
        s = sub.add_parser(name)
        s.add_argument("--path", required=True, help="device path from 'list'")
        if name != "buttons":
            s.add_argument("--checksum", action="store_true",
                           help="use pyvkb's checksum form (only if plain writes are rejected)")
    sub.choices["leds"].add_argument("--ids", default="0-31")
    sub.choices["colors"].add_argument("--id", type=int, required=True)
    sub.choices["buttons"].add_argument("--seconds", type=int, default=30)
    args = p.parse_args(argv)
    result = {"list": cmd_list, "leds": cmd_leds, "colors": cmd_colors, "buttons": cmd_buttons}[args.cmd](args)
    log = json.loads(RESULTS.read_text()) if RESULTS.exists() else []
    log.append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **result})
    RESULTS.write_text(json.dumps(log, indent=2))
    print(f"\nSaved to {RESULTS.resolve()}")


if __name__ == "__main__":
    main()
