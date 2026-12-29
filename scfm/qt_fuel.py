"""Quantum fuel per Gm, learned from the player's own jumps.

The telemetry has no consumption figure, so each jump is measured: fuel and remaining
distance when the drive starts TRAVELING, fuel again when it stops. The rate (fraction of
the tank per Gm) is smoothed per ship class and saved in `<cache>/qt_fuel.json`. A jump
that cannot be measured cleanly is dropped; nothing is estimated without a measurement.
While traveling, the fuel used so far gives a provisional rate, blended into the stored one
and never saved.
"""
from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path

from scfm.cargo import _read_json, _write
from scfm.state.model import ShipState
from scfm.state.tri import Known

ALPHA = 0.3                        # weight of a new sample once a ship class has one
MIN_GM = 0.5                       # shorter jumps are mostly noise
MIN_RATE, MAX_RATE = 0.0001, 0.2   # assumed plausible band, fraction of the tank per Gm
ARRIVED = 0.05                     # this little of the start distance left counts as arrived
REFUEL_EPSILON = 1e-6              # float jitter; any larger rise mid-jump is a refuel
LIVE_FULL_GM = 20                  # this far into a jump the live rate replaces the stored one


def _value(tri):
    return tri.value if isinstance(tri, Known) else None


class _Jump:
    def __init__(self, ship: str, fuel: float, metres: float, destination) -> None:
        self.ship, self.fuel, self.metres, self.destination = ship, fuel, metres, destination
        self.last_fuel = fuel
        self.left: float | None = None      # remaining distance at the latest TRAVELING frame
        self.spoiled = False
        self.now_fuel: float | None = None  # fuel at the latest TRAVELING frame


class QtFuelMeter:
    def __init__(self) -> None:
        self._rates: dict[str, tuple[float, int]] = {}    # ship class -> (rate, samples)
        self._ship: str | None = None                     # last ship class seen
        self._jump: _Jump | None = None
        self._traveling = False

    def observe(self, state: ShipState, ship: str | None) -> bool:
        """Feed one raw frame. True when a jump just added a sample."""
        self._ship = ship or self._ship
        fuel = _value(state.quantum_fuel)
        if _value(state.quantum_state) != "TRAVELING":
            jump, self._jump, self._traveling = self._jump, None, False
            # an unreadable state is not an arrival
            if jump is None or not isinstance(state.quantum_state, Known):
                return False
            return self._sample(jump, ship, fuel)
        metres = _value(state.quantum_remaining_distance_m)
        destination = _value(state.quantum_destination)
        jump = self._jump
        if jump is not None and destination is not None and jump.destination is not None \
                and destination != jump.destination:
            jump = self._jump = None
            self._traveling = False
        if not self._traveling:                 # only the first frame of a jump starts one
            self._traveling = True
            if ship and fuel is not None and metres is not None:
                self._jump = _Jump(ship, fuel, metres, destination)
        elif jump is not None:
            # the game can stop giving the distance just as the ship arrives: it has arrived all the same
            if metres is not None or jump.left is None or jump.left > ARRIVED * jump.metres:
                jump.left = metres
            jump.now_fuel = fuel
            if ship != jump.ship:
                jump.spoiled = True
            if fuel is not None:
                jump.spoiled = jump.spoiled or fuel > jump.last_fuel + REFUEL_EPSILON
                jump.last_fuel = fuel
        return False

    def abandon(self) -> None:
        """Telemetry was interrupted: the jump in progress can no longer be trusted."""
        self._jump, self._traveling = None, False

    def _sample(self, jump: _Jump, ship: str | None, fuel: float | None) -> bool:
        if jump.spoiled or ship != jump.ship or fuel is None or jump.left is None \
                or fuel > jump.last_fuel + REFUEL_EPSILON:
            return False
        travelled = jump.metres if jump.left <= ARRIVED * jump.metres else jump.metres - jump.left
        gm, used = travelled / 1e9, jump.fuel - fuel
        if gm < MIN_GM or used <= 0 or not MIN_RATE <= used / gm <= MAX_RATE:
            return False
        rate, samples = self._rates.get(ship, (used / gm, 0))
        self._rates[ship] = (ALPHA * (used / gm) + (1 - ALPHA) * rate, samples + 1)
        return True

    def rate(self) -> tuple[float | None, int]:
        """(fraction of the tank per Gm, samples) for the last ship class seen."""
        return self._rates.get(self._ship, (None, 0))

    def estimate(self) -> tuple[float | None, int, bool]:
        """(rate to show, stored samples, True when it includes the jump in progress)."""
        stored, samples = self.rate()
        jump = self._jump
        if jump is None or jump.spoiled or jump.ship != self._ship \
                or jump.left is None or jump.now_fuel is None:
            return stored, samples, False
        gm, used = (jump.metres - jump.left) / 1e9, jump.fuel - jump.now_fuel
        if gm < MIN_GM or used <= 0 or not MIN_RATE <= used / gm <= MAX_RATE:
            return stored, samples, False
        weight = 1 if stored is None else min(1, gm / LIVE_FULL_GM)
        return (1 - weight) * (stored or 0) + weight * used / gm, samples, True

    # ---- persistence ----

    def to_json(self) -> dict:
        return {"ships": {name: {"fuel_per_gm": rate, "samples": samples}
                          for name, (rate, samples) in self._rates.items()}}

    def merge_json(self, data) -> None:
        """Add saved rates; a class already sampled in this session wins."""
        ships = data.get("ships") if isinstance(data, dict) else None
        for name, raw in (ships.items() if isinstance(ships, dict) else ()):
            if not isinstance(raw, dict):
                continue
            rate, samples = raw.get("fuel_per_gm"), raw.get("samples")
            if isinstance(rate, float) and math.isfinite(rate) and MIN_RATE <= rate <= MAX_RATE \
                    and type(samples) is int and samples > 0:
                self._rates.setdefault(name, (rate, samples))


async def load_rates(meter: QtFuelMeter, path: Path | None) -> None:
    if path is not None:
        meter.merge_json(await asyncio.to_thread(_read_json, path))


async def save_rates(meter: QtFuelMeter, path: Path | None) -> None:
    if path is not None:
        await asyncio.to_thread(_write, path, json.dumps(meter.to_json(), indent=1))
