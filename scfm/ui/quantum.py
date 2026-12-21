"""Read-only quantum travel presentation. Never extrapolate missing telemetry."""
from __future__ import annotations

import math

from scfm.state.model import ShipState
from scfm.state.tri import Known, UNSUPPORTED


def duration(seconds: float) -> str:
    total = math.ceil(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"


def distance(metres: float) -> str:
    if metres >= 1e9:
        return f"{metres / 1e9:,.2f} Gm"
    if metres >= 1000:
        return f"{metres / 1000:,.0f} km" if metres >= 100000 else f"{metres / 1000:,.1f} km"
    return f"{metres:,.0f} m"


def quantum_status(state: ShipState | None, link: str, received_at: float | None = None) -> dict:
    state = state or ShipState()
    names = ("state", "destination", "eta_seconds", "remaining_distance_m",
             "spool_ratio", "calibration_ratio", "fuel", "progress")
    fields = {name: getattr(state, "quantum_" + name) for name in names}
    availability = {name: "known" if isinstance(v, Known) else
                    "unsupported" if v is UNSUPPORTED else "unknown" for name, v in fields.items()}
    values = {name: v.value if isinstance(v, Known) and link == "live" else None
              for name, v in fields.items()}
    phase = values["state"]
    if phase != "TRAVELING":
        values["eta_seconds"] = values["remaining_distance_m"] = None
    if phase not in ("ALIGNING", "TRAVELING"):
        values["destination"] = None
    if phase != "TRAVELING":
        values["progress"] = None
    if phase not in ("OFF", "IDLE", "ALIGNING", "TRAVELING", "COOLDOWN"):
        values["spool_ratio"] = values["calibration_ratio"] = None
    status = ("auth_required" if link == "auth_required" else
              "stale" if link == "waiting" else "disconnected" if link != "live" else
              "unsupported" if fields["state"] is UNSUPPORTED else
              "unavailable" if phase is None else "live")
    eta, metres = values["eta_seconds"], values["remaining_distance_m"]
    return {
        **values, "status": status, "availability": availability,
        "received_at": received_at if link == "live" else None,
        "time_remaining": duration(eta) if eta is not None else None,
        "distance_remaining": distance(metres) if metres is not None else None,
        "spool_percent": round(values["spool_ratio"] * 100) if values["spool_ratio"] is not None else None,
        "calibration_percent": round(values["calibration_ratio"] * 100) if values["calibration_ratio"] is not None else None,
        "progress_percent": round(values["progress"] * 100) if values["progress"] is not None else None,
        "fuel_percent": round(values["fuel"] * 100) if values["fuel"] is not None else None,
    }
