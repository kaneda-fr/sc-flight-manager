"""Where the cockpit window goes. Pure, so it is tested; the pywebview calls are not.

The Xeneon Edge is auto-detected only: no flag, no manual display choice.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WindowSpec:
    x: int
    y: int
    width: int
    height: int


def plan_cockpit_window(xeneon) -> WindowSpec | None:
    """`xeneon`: a scfm.display.xeneon.Display or None. None means no cockpit window."""
    if xeneon is None:
        return None
    return WindowSpec(xeneon.x, xeneon.y, xeneon.width, xeneon.height)


def cockpit_to_open(xeneon_status, already_offered: bool) -> WindowSpec | None:
    """Should a Xeneon seen after startup open the cockpit? `xeneon_status` is the hub's
    `xeneon` part ({"display": {...}|None, "touch": bool}). Offered once per run: a
    window the user closed stays closed (the tray item reopens it)."""
    if already_offered or not isinstance(xeneon_status, dict):
        return None
    d = xeneon_status.get("display")
    if not isinstance(d, dict):
        return None
    try:
        return WindowSpec(int(d["x"]), int(d["y"]), int(d["width"]), int(d["height"]))
    except (KeyError, TypeError, ValueError):
        return None
