"""Since SCFM started, per game session: how often the player died, the blueprints received and the aUEC spent.
Nothing is saved."""
from __future__ import annotations

import re

_P = "sc.game.telemetry.v1."
_DEATH_READS = {(_P + "TelemetryStreamResponse", "events"), (_P + "EventsFrame", "events"), (_P + "GameEvent", "type")}
_BLUEPRINT = re.compile(r'<SHUDEvent_OnNotification> Added notification "Received Blueprint: (.*?): " \[')


class Session:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.deaths, self.spent = 0, 0
        self.blueprints: list[str] = []
        self._balance: int | None = None

    def frame(self, msg, unsupported) -> None:
        """Every frame: an event is in one frame only."""
        if not _DEATH_READS.isdisjoint(unsupported) or not msg.HasField("events"):
            return
        for event in msg.events.events:
            names = event.DESCRIPTOR.fields_by_name["type"].enum_type.values_by_number
            value = names.get(event.type)
            self.deaths += value is not None and value.name == "GAME_EVENT_TYPE_ACTOR_DEAD"

    def line(self, line: str) -> None:
        """Any Game.log line, also one written before SCFM started."""
        if m := _BLUEPRINT.search(line):
            self.blueprints.append(m[1])

    def balance(self, value: int | None) -> None:
        """The wallet; None: unknown, the next value is then no movement (as in gamelog/payments.py)."""
        before, self._balance = self._balance, value
        if value is not None and before is not None and value < before:
            self.spent += before - value

    def status(self) -> dict:
        return {"deaths": self.deaths, "blueprints": list(self.blueprints), "spent_auec": self.spent}
