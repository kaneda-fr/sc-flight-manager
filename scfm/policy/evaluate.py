"""ShipState (+ page) -> eight described LEDs. Pure; time lives in the store (§5).

The page picks which rule set runs; pages never appear inside the rules (§6).
Salvage and mining are not built in phase A: gear only, the rest dark.
"""
from __future__ import annotations

from scfm.policy import combat, hauling
from scfm.policy.gear import gear
from scfm.policy.led import POSITIONS, Led, off
from scfm.state.model import ShipState

PAGES: dict[str, dict] = {
    "combat": combat.RULES,
    "hauling": hauling.RULES,
    "salvage": {"G1": gear},
    "mining": {"G1": gear},
}


def evaluate(state: ShipState | None, page: str) -> dict[str, Led]:
    """`state` is None when there is no game link: the no-link signature, all
    eight amber slow in unison, which no real flight state produces (§6.6)."""
    if page not in PAGES:
        raise ValueError(f"unknown page {page!r}; expected one of {sorted(PAGES)}")
    if state is None:
        return {pos: Led("amber", "slow", "no game link") for pos in POSITIONS}
    rules = PAGES[page]
    return {pos: rules[pos](state) if pos in rules else off("page not built")
            for pos in POSITIONS}
