"""Rule shapes several LEDs share (phase-A plan, "Shared helpers").

Each takes the label to print in `reason` and a tri-state value. Unknown and
unsupported are always dark, and the reason says which, so a click on a dark
LED tells "the frame didn't say" from "this build can't say".
"""
from __future__ import annotations

from scfm.policy.led import Led, off
from scfm.state.tri import Known, Tri, describe

_SEVERITY = {
    "NOMINAL": ("green", "solid"), "OFF": ("off", "solid"),
    "MINOR_ON": ("amber", "solid"), "MINOR_FLASHING": ("amber", "slow"),
    "MAJOR_ON": ("red", "solid"), "MAJOR_FLASHING": ("red", "fast"),
}
_DEPLOYABLE = {
    "DEPLOYED": ("green", "solid"), "DEPLOYING": ("alt", "fast"),
    "RETRACTING": ("alt", "fast"), "RETRACTED": ("off", "solid"),
}


def _lookup(table: dict, label: str, value: Tri) -> Led:
    if not isinstance(value, Known):
        return off(f"{label}: {describe(value)}")
    color, pattern = table.get(value.value, ("off", "solid"))
    return Led(color, pattern, f"{label}: {value.value}")


def status(label: str, value: Tri) -> Led:
    """Annunciator where nominal is good news: NOMINAL is green."""
    return _lookup(_SEVERITY, label, value)


def alarm(label: str, value: Tri) -> Led:
    """Annunciator that should be dark until something is wrong."""
    if isinstance(value, Known) and value.value == "NOMINAL":
        return off(f"{label}: NOMINAL")
    return _lookup(_SEVERITY, label, value)


def deployable(label: str, value: Tri) -> Led:
    return _lookup(_DEPLOYABLE, label, value)


def fuel(label: str, value: Tri) -> Led:
    """Assumes a 0-1 fraction: unverified until Milestone 1 (plan, fuel helper)."""
    if not isinstance(value, Known):
        return off(f"{label}: {describe(value)}")
    v = value.value
    if v > 1.0:
        return off(f"{label}: {v:g}, unexpected scale")
    if v > 0.25:
        return Led("green", "solid", f"{label}: {v:.2f} > 0.25")
    if v >= 0.10:
        return Led("amber", "slow", f"{label}: {v:.2f} in 0.10-0.25")
    return Led("red", "fast", f"{label}: {v:.2f} < 0.10")


def stock(label: str, value: Tri) -> Led:
    """Countermeasure stock."""
    if not isinstance(value, Known):
        return off(f"{label}: {describe(value)}")
    n = value.value
    if n == 0:
        return Led("red", "slow", f"{label}: 0 left")
    if n <= 2:
        return Led("amber", "solid", f"{label}: {n} left")
    return Led("green", "solid", f"{label}: {n} left")


def on_ground(is_landed: Tri) -> tuple[bool, str]:
    """(landed?, text for the reason). Unknown or unsupported counts as
    airborne, the alarm side: a false alarm on the ground beats a silent one
    in the air."""
    if isinstance(is_landed, Known) and is_landed.value:
        return True, "is_landed: True (landed)"
    if isinstance(is_landed, Known):
        return False, "is_landed: False (airborne)"
    return False, f"is_landed: {describe(is_landed)} (treated as airborne)"
