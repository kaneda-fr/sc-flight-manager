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
