"""Game.log line -> event. Pure. A line that does not match is ignored, never guessed.

Privacy: the log holds the player's handle and ids (`Player[..] PlayerId[..]`). Only the
named fields below are captured, so those never reach an event.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from scfm.mission import scu_progress

_TIME = re.compile(r"^<(\d{4}-\d\d-\d\dT[\d:.]+Z?)>")
_ZERO_ID = "00000000-0000-0000-0000-000000000000"


@dataclass(frozen=True)
class Accepted:
    time: str
    mission_id: str
    title: str


@dataclass(frozen=True)
class Marker:
    time: str
    mission_id: str
    generator: str | None
    contract: str | None
    objective_id: str | None
    definition_id: str | None = None
    zone: str | None = None     # what `at` is measured in
    at: tuple[float, float, float] | None = None        # metres


@dataclass(frozen=True)
class MissionTag:
    time: str
    mission_id: str
    mission_type: str


@dataclass(frozen=True)
class Leg:
    time: str
    mission_id: str | None      # None when the line does not carry it (UpdateActiveObjective)
    objective_id: str
    action: str | None          # "dropoff" | "pickup" | None (unknown)
    done: float | None          # None with `total` for a "Collect <goods> from <place>" line
    total: float | None
    commodity: str | None
    place: str | None


@dataclass(frozen=True)
class Objective:
    """An objective that is not a hauling leg with numbers or goods: only its words are known."""
    time: str
    mission_id: str
    objective_id: str
    text: str


@dataclass(frozen=True)
class DoneWords:
    """The words of a finished objective; the next line, a `DoneId`, says which one."""
    time: str
    text: str


@dataclass(frozen=True)
class DoneId:
    time: str
    mission_id: str
    objective_id: str


@dataclass(frozen=True)
class Item:
    """A thing to carry, with the objectives that end when it is picked up and dropped off."""
    time: str
    mission_id: str
    item_id: str
    name: str
    pickup_id: str | None
    dropoff_id: str | None


@dataclass(frozen=True)
class ObjectiveState:
    time: str
    mission_id: str
    objective_id: str
    completed: bool


@dataclass(frozen=True)
class Ended:
    time: str
    mission_id: str
    status: str                 # complete | abandoned | failed


@dataclass(frozen=True)
class Reward:
    time: str
    auec: int


@dataclass(frozen=True)
class Joined:
    """The player asked for the universe: from here on the game lists again the missions it still has."""
    time: str


@dataclass(frozen=True)
class InUniverse:
    """The universe is loaded (the menu loads too, and does not count)."""
    time: str


Event = Accepted | Marker | MissionTag | Leg | Objective | DoneWords | DoneId | Item | ObjectiveState | Ended | Reward | Joined | InUniverse

_NOTIFICATION = re.compile(r'Added notification "(.*)" \[\d+\] to queue')
_NOTE_MISSION = re.compile(r"MissionId: \[([^\]]*)\]")
_NOTE_OBJECTIVE = re.compile(r"ObjectiveId: \[([^\]]*)\]")
_MARKUP = re.compile(r"<EM\d>.*?</EM\d>|<[^>]+>")
_MARKER_MISSION = re.compile(r"missionId \[([^\]]+)\]")
_MARKER_GEN = re.compile(r"generator name \[([^\]]*)\]")
_MARKER_CONTRACT = re.compile(r"contract \[([^\]]*)\]")
_MARKER_DEF = re.compile(r"contractDefinitionId\[([^\]]*)\]")
_MARKER_OBJ = re.compile(r"objectiveId \[([^\]\s]+)")
_MARKER_AT = re.compile(r"zoneHostId \[(\d+)\], position \[x: (-?[\d.]+), y: (-?[\d.]+), z: (-?[\d.]+)\]")
_DONE_WORDS = re.compile(r'Added notification "Objective Complete: ([^"]+)$')
_DONE_ID = re.compile(r'^<[^>]+>\s+: " \[\d+\] to queue')
_COMMS_TYPE = re.compile(r"Missions\.MissionType\.(\w+)")
_COMMS_MISSION = re.compile(r"Mission: \[([^\]]+)\]")
_UPDATE_ID = re.compile(r"\bid=([\w-]+)")
_UPDATE_TEXT = re.compile(r"\[Text=(.*?)\](?=\s*(?:\[|$))")
_OBJECTIVE_STATE = re.compile(
    r"mission_id (\S+) - objective_id (\S+) - state MISSION_OBJECTIVE_STATE_(\w+)")
_END_MISSION = re.compile(r"MissionId\[([^\]]+)\]")
_COMPLETION = re.compile(r"CompletionType\[([^\]]*)\]")
_MISSION_ENDED = re.compile(r"mission_id (\S+) - mission_state MISSION_STATE_(\w+)")
_ITEM = re.compile(r"Mission Item (\S+) \((\d+)\) registered with mission id (\S+), phase id \S*, "
                   r"pickup objective id (\S*), drop off objective id (\S*)")
_CLASS_EDGES = re.compile(r"^(?:Carryable_)?(?:[^_]+_)*?\d+x\d+x\d+_|_\d+$|_[a-z](?=_\d+$)")
_AWARD = re.compile(r"^Awarded ([\d,]+) aUEC")


def end_status(text: str, *, strict: bool = False) -> str | None:
    """complete | abandoned | failed from a CompletionType or mission state word. In strict
    mode an unrecognised word gives None (a state that is not an ending)."""
    low = text.lower()
    if "abandon" in low or "cancel" in low or "withdr" in low:
        return "abandoned"
    if "complet" in low and "incomplet" not in low:
        return "complete"
    if "fail" in low or "expire" in low or not strict:
        return "failed"
    return None


def item_name(class_name: str) -> str:
    """`Carryable_.._05x05x05_Commodity_consumer_goods_HLX99Processors_1` -> "HLX99 Processors".
    The game's own words, when it wrote some, are better."""
    words = _CLASS_EDGES.sub("", class_name).removeprefix("Commodity_").split("_")
    if any(c.isupper() for c in words[-1]):              # a product, after its family
        return re.sub(r"(?<=[a-z0-9])(?=[A-Z][a-z])", " ", words[-1])
    text = " ".join(w for w in words if w)
    return text[:1].upper() + text[1:]


def _clean(text: str) -> str:
    return " ".join(_MARKUP.sub("", text).split())


def _action(progress_action: str | None) -> str | None:
    return {"deliver": "dropoff", "collect": "pickup"}.get(progress_action or "")


def _first(rx: re.Pattern, line: str) -> str | None:
    m = rx.search(line)
    return m.group(1) if m else None


def _notification(time: str, line: str) -> Event | None:
    m = _NOTIFICATION.search(line)
    if not m:
        words = _first(_DONE_WORDS, line.rstrip())
        return DoneWords(time, _clean(words)) if words else None
    text = m.group(1)
    mission = _first(_NOTE_MISSION, line)
    if text.startswith("Awarded"):
        award = _AWARD.match(text)
        return Reward(time, int(award.group(1).replace(",", ""))) if award else None
    if not mission or mission == _ZERO_ID:
        return None
    if text.startswith("Contract Accepted:"):
        title = _clean(text[len("Contract Accepted:"):]).removesuffix(":").strip()
        return Accepted(time, mission, title) if title else None
    if text.startswith("New Objective:"):
        objective = _first(_NOTE_OBJECTIVE, line)
        words = _clean(text[len("New Objective:"):]).removesuffix(":").strip()
        progress = scu_progress(words)
        if not objective or not words:
            return None
        if progress is None:
            return Objective(time, mission, objective, words)
        return Leg(time, mission, objective, _action(progress["action"]),
                   progress["done"], progress["total"], progress["commodity"], progress["place"])
    return None


def parse_line(line: str) -> Event | None:
    t = _TIME.match(line)
    if not t:
        return None
    time = t.group(1)
    if "<SHUDEvent_OnNotification>" in line:
        return _notification(time, line)
    if "<CLocalMissionPhaseMarker::CreateMarker>" in line:
        mission = _first(_MARKER_MISSION, line)
        if not mission:
            return None
        at = _MARKER_AT.search(line)
        return Marker(time, mission, _first(_MARKER_GEN, line), _first(_MARKER_CONTRACT, line),
                      _first(_MARKER_OBJ, line), _first(_MARKER_DEF, line),
                      at and at.group(1), at and tuple(float(v) for v in at.groups()[1:]))
    if _DONE_ID.match(line):
        mission, objective = _first(_NOTE_MISSION, line), _first(_NOTE_OBJECTIVE, line)
        return DoneId(time, mission, objective) if mission and mission != _ZERO_ID and objective else None
    if "SendCommsNotification" in line:
        kind, mission = _first(_COMMS_TYPE, line), _first(_COMMS_MISSION, line)
        return MissionTag(time, mission, kind) if kind and mission else None
    if "<CMissionLogEntry::UpdateActiveObjective>" in line:
        objective, text = _first(_UPDATE_ID, line), _first(_UPDATE_TEXT, line)
        progress = scu_progress(text.strip() if text else None)
        if not objective or progress is None:
            return None
        return Leg(time, None, objective, _action(progress["action"]),
                   progress["done"], progress["total"], progress["commodity"], progress["place"])
    if "::OnItemRegistered>" in line:
        m = _ITEM.search(line)
        return Item(time, m.group(3), m.group(2), item_name(m.group(1)), m.group(4) or None,
                    m.group(5) or None) if m else None
    if "<ObjectiveUpserted>" in line or "<ObjectiveComplete>" in line:
        m = _OBJECTIVE_STATE.search(line)
        return ObjectiveState(time, m.group(1), m.group(2), m.group(3) == "COMPLETED") if m else None
    if "<EndMission>" in line:
        mission, completion = _first(_END_MISSION, line), _first(_COMPLETION, line)
        if not mission or completion is None:
            return None
        return Ended(time, mission, end_status(completion))
    if "<MissionEnded>" in line:
        m = _MISSION_ENDED.search(line)
        status = end_status(m.group(2), strict=True) if m else None
        return Ended(time, m.group(1), status) if status else None
    if "[CIG] {Join PU}" in line:
        return Joined(time)
    if "<Context Establisher Done>" in line and 'gamerules="SC_Default"' in line:
        return InUniverse(time)
    return None
