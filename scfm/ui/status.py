"""Turn internal results into the JSON the status page renders."""
from __future__ import annotations

from scfm.preflight import Report
from scfm.schema.locate import channel_of
from scfm.vkb.device import ScannedDevice


def _short(full: str) -> str:
    return full.rsplit(".", 1)[-1]


def schema_status(report: Report) -> dict:
    checks = []
    for c in report.checks:
        name = (f"{_short(c.req.message)}.{c.req.field}" if hasattr(c.req, "field")
                else f"{_short(c.req.service)}.{c.req.method}")
        checks.append({"name": name, "ok": c.ok, "reason": c.reason})
    return {
        "exe": str(report.exe), "channel": channel_of(report.exe), "version": report.version,
        "fingerprint": report.fingerprint, "source": report.source,
        "telemetry_ok": report.telemetry_ok, "checks": checks,
        "changes": [str(c) for c in report.changes],
    }


def devices_status(devices: list[ScannedDevice]) -> list[dict]:
    return [{
        "pid": f"0x{d.info.pid:04X}",
        "known_as": d.info.known_as or "UNKNOWN (EVO + SEM expected)",
        "release": f"0x{d.info.release:04X}",
        "led_interface": d.led_interface,
        "path": d.info.path.decode(errors="replace"),
        "error": None if isinstance(d.feature_reports, list) else d.feature_reports,
    } for d in devices]


def overall(snapshot: dict) -> str:
    """Tray colour: 'ok', 'degraded' (a field Unsupported, or no LED device) or
    'down' (no schema, or no telemetry stream)."""
    schema = snapshot.get("schema") or {}
    if "error" in schema or not schema.get("telemetry_ok", False):
        return "down"
    checks_ok = all(c["ok"] for c in schema.get("checks", []))
    leds = any(d["led_interface"] for d in snapshot.get("devices", []))
    return "ok" if checks_ok and leds else "degraded"
