"""What Game.log announces and the telemetry does not: the ship being delivered to the hangar, a restricted
area, a vehicle impounded and why. Published as `notices`; nothing is saved.

Delivery: the request and the elevator are two unrelated lines. The elevator that starts down within
MATCH_S of the request is taken as ours: other hangars' elevators are logged too. When none does (the pilot
is far from the hangar), nothing is said. Known from the small hangar of one station only.
"""
from __future__ import annotations

import datetime as dt
import re

_TIME = re.compile(r"^<(\d{4}-\d\d-\d\dT[\d:.]+)Z?>")
_PLATFORM = re.compile(r"\[(LoadingPlatformManager_ShipElevator[^\]]*)\] Platform state changed to (\w+)")
_NOTE = re.compile(r'Added notification "(.*?):? *" \[\d+\] to queue')
STAGES = ("LoweringPlatform", "ClosingLoadingGate", "ClosedIdle", "OpeningLoadingGate", "RaisingPlatform")
MATCH_S = 2.0
STALLED_S, READY_S = 120.0, 90.0        # a delivery takes about 55 s
RESTRICTED_S = 300.0                    # in case its end is never written: seen once only
IMPOUNDED_S = 60.0


class Notices:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._asked: float | None = None            # log time of a request whose elevator is not known yet
        self._platform: str | None = None
        self._stage, self._ship_until = 0, 0.0
        self._restricted_until = 0.0
        self._impounded, self._impounded_until = None, 0.0

    def line(self, line: str, now: float) -> None:
        """A line just written. `now`: the app's clock, which times what is shown."""
        if "SetVehicleSpawningInformations>" in line:
            self._asked, self._platform, self._stage = _stamp(line), None, 0
        elif "OnLoadingPlatformStateChanged>" in line:
            if m := _PLATFORM.search(line):
                self._move(m[1], m[2], _stamp(line), now)
        elif "<SHUDEvent_OnNotification>" in line:
            m = _NOTE.search(line)
            text = m[1] if m else ""
            if text.startswith("Restricted Area - Vehicles Will Be Impounded"):
                self._restricted_until = now + RESTRICTED_S
            elif text.startswith("Vehicle Impounded"):
                self._restricted_until = 0.0
                self._impounded = text.partition(":")[2].strip() or "Unknown reason"
                self._impounded_until = now + IMPOUNDED_S
            elif text.startswith("Leaving Restricted Area") or line.rstrip().endswith('"Restricted Area'):
                self._restricted_until = 0.0

    def _move(self, platform: str, state: str, at: float | None, now: float) -> None:
        if self._asked is not None and state == STAGES[0] and at is not None:
            if abs(at - self._asked) <= MATCH_S:
                self._platform, self._stage, self._ship_until = platform, 1, now + STALLED_S
            self._asked = None
        elif platform != self._platform:
            return
        elif state in STAGES:
            self._stage = max(self._stage, STAGES.index(state) + 1)
        elif state == "OpenIdle" and self._stage == len(STAGES):    # up again, with the ship on it
            self._stage, self._ship_until, self._platform = len(STAGES) + 1, now + READY_S, None

    def status(self, now: float) -> dict:
        ship, last = None, len(STAGES) + 1
        if self._stage and now < self._ship_until:
            ship = {"state": "ready" if self._stage == last else "arriving", "stage": self._stage, "stages": last}
        return {"ship": ship, "restricted": now < self._restricted_until,
                "impounded": self._impounded if now < self._impounded_until else None}


def _stamp(line: str) -> float | None:
    m = _TIME.match(line)
    try:
        return dt.datetime.fromisoformat(m[1] + "+00:00").timestamp() if m else None
    except ValueError:
        return None
