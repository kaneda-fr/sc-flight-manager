"""Whether a ship's arms (the Hull series) are out, from Game.log.

The telemetry field `transformation` is absent on the Hull B, arms in or out. Game.log has a line each time the
pilot moves them: `<Ship Transform Request> Interaction [TransformDeploy]`, or `[TransformRetract]`. It is the
request, not the end of the move: a move the game refuses would show too. Seen on a Hull B only (2026-12-28 and
2026-12-29). The ids stay in memory.
"""
from __future__ import annotations

import re

_REQUEST = re.compile(r"<Ship Transform Request> Interaction \[Transform(Deploy|Retract)\].*?, Vehicle: (\w+)_(\d+),")
_SPAWN = re.compile(r"SetVehicleSpawningInformations - VehicleEntityId: \[(\d+)\]")


class Arms:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._ships: dict[str, tuple[str, str]] = {}        # class name -> vehicle id, state

    def line(self, line: str) -> None:
        if "<Ship Transform Request>" in line:
            if m := _REQUEST.search(line):
                self._ships[m[2]] = (m[3], "extended" if m[1] == "Deploy" else "retracted")
        elif "SetVehicleSpawningInformations" in line:      # called to the hangar: nothing known of its arms
            if m := _SPAWN.search(line):
                self._ships = {name: ship for name, ship in self._ships.items() if ship[0] != m[1]}

    def status(self) -> dict[str, str]:
        return {name: state for name, (_, state) in self._ships.items()}
