"""What Game.log announces and the telemetry does not: the ship being delivered to the hangar, a restricted
area, a vehicle impounded and why, the place in the hangar queue, monitored space, our ship destroyed and an
insurance claim. Published as `notices`; nothing is saved.

Delivery: the request and the elevator are two unrelated lines. The elevator that starts down within
MATCH_S of the request is taken as ours: other hangars' elevators are logged too. When none does (the pilot
is far from the hangar), nothing is said. Known from the small hangar of one station only.

Destroyed ships of other players are logged too. Ours are those whose controls we released or that we were
piloting in a fatal collision; in a crash these lines and the destruction come in the same second, in no
sure order. The ids stay in memory.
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
_QUEUE = re.compile(r"^(?:<[^<>]*>)?\s*Your place: (\d+)\.(?: Max\. estimated wait: ([\d.]+) s)?")
QUEUE_GRACE_S, QUEUE_S = 30.0, 120.0    # after the announced wait; when none is announced
_CONTROL = re.compile(r"Local client node .*?releasing control token for '[^']*' \[(\d+)\]")
_COLLIDED = re.compile(r"<FatalCollision> .*?for vehicle \S+_(\d+) \[[^\]]*PlayerPilot: 1\]")
_DESTROYED = re.compile(r"<Vehicle Destroyed> Vehicle '[^']*' \[(\d+)\].*?destroyed: reason \[([^\]]*)\]")
DESTROYED_S, UNMATCHED_S = 60.0, 2.0
SENT_S, ACCEPTED_S = 30.0, 60.0         # an insurance claim
SAME_ENTRY_S = 2.0                      # the new jurisdiction is told along with the monitored space in it


class Notices:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._asked: float | None = None            # log time of a request whose elevator is not known yet
        self._platform: str | None = None
        self._stage, self._ship_until = 0, 0.0
        self._restricted_until = 0.0
        self._impounded, self._impounded_until = None, 0.0
        self._joining = False                       # the queue's place is on the next line
        self._queue, self._queue_until = None, 0.0
        self._monitored, self._entered = False, 0.0
        self._jurisdiction: str | None = None
        self._landed: bool | None = None
        self._ours: set[str] = set()                # vehicle ids
        self._lost: dict[str, tuple[str, float]] = {}       # destroyed, not known as ours yet
        self._destroyed, self._destroyed_until = None, 0.0
        self._claim, self._claim_until = None, 0.0

    def line(self, line: str, now: float) -> None:
        """A line just written. `now`: the app's clock, which times what is shown."""
        if self._joining:
            self._joining = False
            if m := _QUEUE.match(line):
                wait = None if m[2] is None else int(float(m[2]))
                self._queue = {"place": int(m[1]), "wait_s": wait}
                self._queue_until = now + (QUEUE_S if wait is None else wait + QUEUE_GRACE_S)
        if 'Added notification "Joined hangar queue.' in line:
            self._joining = True
        elif "releasing control token" in line:
            if m := _CONTROL.search(line):
                self._own(m[1], now)
        elif "<FatalCollision>" in line:
            if m := _COLLIDED.search(line):
                self._own(m[1], now)
        elif "<Vehicle Destroyed>" in line:
            if m := _DESTROYED.search(line):
                if m[1] in self._ours:
                    self._destroyed, self._destroyed_until = m[2], now + DESTROYED_S
                else:
                    self._lost[m[1]] = (m[2], now + UNMATCHED_S)
        elif "<Claim request sent>" in line:
            self._claim, self._claim_until = "sent", now + SENT_S
        elif "<RmTokenResponseClaim>" in line:
            ok = "result: Success" in line
            self._claim, self._claim_until = "accepted" if ok else None, now + ACCEPTED_S
        elif "SetVehicleSpawningInformations>" in line:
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
            elif text.startswith("Hangar Request Completed"):
                self._queue = None
            elif text.startswith("Entered Monitored Space"):
                self._monitored, self._entered = True, now
            elif text.startswith("Exited Monitored Space"):
                self._monitored = False

    def observe(self, landed: bool | None, jurisdiction: str | None, traveling: bool, now: float) -> None:
        """What the telemetry says, None when unknown: it ends what the log does not."""
        if traveling:                       # the exit is often not written
            self._monitored = False
        if jurisdiction:
            if self._jurisdiction not in (None, jurisdiction) and now - self._entered > SAME_ENTRY_S:
                self._monitored = False
            self._jurisdiction = jurisdiction
        if landed is not None:
            if landed and self._landed is False:
                self._queue = None
            self._landed = landed

    def _own(self, vehicle: str, now: float) -> None:
        self._ours.add(vehicle)
        reason, until = self._lost.pop(vehicle, (None, 0.0))
        if now <= until:
            self._destroyed, self._destroyed_until = reason, now + DESTROYED_S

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
                "impounded": self._impounded if now < self._impounded_until else None,
                "queue": self._queue if now < self._queue_until else None,
                "monitored": self._monitored,
                "destroyed": self._destroyed if now < self._destroyed_until else None,
                "claim": self._claim if now < self._claim_until else None}


def _stamp(line: str) -> float | None:
    m = _TIME.match(line)
    try:
        return dt.datetime.fromisoformat(m[1] + "+00:00").timestamp() if m else None
    except ValueError:
        return None
