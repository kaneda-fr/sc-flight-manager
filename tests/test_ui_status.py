from pathlib import Path

from scfm.preflight import Report
from scfm.schema.diff import Change
from scfm.schema.verify import Check, FieldReq, RpcReq
from scfm.ui.status import devices_status, schema_status
from scfm.vkb.device import HidInfo, ScannedDevice

F = FieldReq("sc.game.telemetry.v1.VehicleFlightState", "gear", "enum", presence=True)
R = RpcReq("sc.game.telemetry.v1.GameTelemetryService", "TelemetryStream", "a", "b")


def test_schema_status_is_plain_json():
    report = Report(Path("C:/RSI/StarCitizen/LIVE/Bin64/StarCitizen.exe"), "4.10.3.1", "ab" * 32,
                    "cache", [Check(F, False, "presence changed"), Check(R, True)],
                    {(F.message, F.field)}, [Change("+", "x.y", "bool (9)")])
    s = schema_status(report)
    assert s["channel"] == "LIVE" and s["source"] == "cache" and s["telemetry_ok"] is True
    assert s["checks"] == [
        {"name": "VehicleFlightState.gear", "ok": False, "reason": "presence changed"},
        {"name": "GameTelemetryService.TelemetryStream", "ok": True, "reason": ""},
    ]
    assert s["changes"] == ["+ x.y: bool (9)"]


def test_devices_status_marks_the_led_interface():
    info = HidInfo(b"p", 0x0200, "EVO R", "", 1, 4, 0, 0x208, "Gladiator EVO R")
    unknown = HidInfo(b"q", 0x1234, "?", "", 1, 4, 0, 0, None)
    out = devices_status([ScannedDevice(info, [0x59]), ScannedDevice(unknown, "denied")])
    assert out[0] == {"pid": "0x0200", "known_as": "Gladiator EVO R", "release": "0x0208",
                      "led_interface": True, "path": "p", "error": None}
    assert out[1]["known_as"].startswith("UNKNOWN") and out[1]["error"] == "denied"
