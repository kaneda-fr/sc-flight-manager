"""Events -> missions. Pure; the hub `missions` payload comes from `snapshot`."""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import datetime

from scfm.mission import MISSION_TYPES, classify, contract_key, scu_progress

from scfm.gamelog.events import (Accepted, DoneId, DoneWords, Ended, Event, InUniverse, Item, Joined, Leg, Marker, MissionTag,
                                 Objective, ObjectiveState, Reward)
from scfm.gamelog.payments import Payments

MAX_ENDED_SHOWN = 10
MAX_ENDED_KEPT = 200
REWARD_WINDOW_S = 5.0
SETTLE_S = 60.0                  # in the universe: the missions still open are listed 3 s before it is loaded
MIN_MATCH = 3
SPOT_M = 500                     # two markers this close are one place: 100 m at most in one, 2.3 km to the next (2026-12-30)
SPOTS_READ = 200                 # the latest legs with a position
VAGUE = {"campsite"}             # many places have this name
_SYSTEM = re.compile(r"\s*\w+ system\s*", re.I)       # "Stanton System": no place to fly to
# From the title, English only: "Senior Rank - Medium Cargo Haul".
_SIZE = re.compile(r"\b(extra[\s-]+large|small|medium|large)\b(?=.*\b(?:cargo|haul))", re.I)
_RANK = re.compile(r"\b([a-z]+)\s+rank\b", re.I)


def _norm(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _same_place(a: str | None, b: str | None) -> bool:
    x, y = _norm(a), _norm(b)
    return len(x) >= MIN_MATCH and len(y) >= MIN_MATCH and (x == y or x in y or y in x)


def _seconds(stamp: str | None) -> float | None:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() if stamp else None
    except ValueError:
        return None


def _giver(generator: str | None) -> str | None:
    if not generator:
        return None
    return generator.split("_")[0] or None


def _title_info(title: str) -> dict:
    """{size, rank} as the title states them, else None. `size` is the contract type."""
    size, rank = _SIZE.search(title), _RANK.search(title)
    return {"size": " ".join(re.split(r"[\s-]+", size.group(1))).title() if size else None,
            "rank": rank.group(1).title() if rank else None}


def _num(value: float):
    return int(value) if value == int(value) else value


A_TO_B = "HaulCargo_AToB_"                   # a contract from one station to one other


class _Leg:
    def __init__(self, objective_id: str, action: str) -> None:
        self.id, self.action = objective_id, action
        self.commodity: str | None = None
        self.place: str | None = None
        self.done_scu: float = 0
        self.total: float | None = None
        self.completed = False
        self.said: int | None = None             # order in which its text was first announced
        self.source: _Leg | None = None          # drop-off: the pickup it is listed under
        self.spots: dict[str, tuple[float, float, float]] = {}      # zone -> its marker there
        self.told: str | None = None             # what the game said, when `place` comes from the marker
        self.named = False                       # `place` comes from the marker

    @property
    def goods(self) -> str | None:
        return self.commodity or (self.source.commodity if self.source else None)

    @property
    def done(self) -> bool:
        return self.completed or (self.total is not None and self.total > 0
                                  and self.done_scu >= self.total)

    def remaining(self) -> float:
        if self.total is None or self.done:
            return 0
        return max(self.total - self.done_scu, 0)

    def public(self) -> dict:
        total = self.total
        done = total if (self.done and total is not None) else self.done_scu
        source = {} if self.source is None else {
            "from_pickup": self.source.id,
            **({"commodity_inferred": True} if self.commodity is None else {})}
        return {"id": self.id, "action": self.action, "commodity": self.goods, **source,
                "place": self.place,
                "scu_done": _num(done) if total is not None else None,
                "scu_total": _num(total) if total is not None else None, "done": self.done}


def _action_of(objective_id: str) -> str | None:
    for action in ("pickup", "dropoff"):
        if objective_id.startswith(action + "_"):
            return action
    return None


class _Mission:
    def __init__(self, mission_id: str) -> None:
        self.id = mission_id
        self.title: str | None = None
        self.accepted_at: str | None = None
        self.generator: str | None = None
        self.contract: str | None = None
        self.definition_id: str | None = None
        self.tag_kind: str | None = None
        self.legs: dict[str, _Leg] = {}
        self.words: dict[str, str] = {}          # objective id -> its text, for scfm/mission_book.py
        self.items: dict[str, Item] = {}         # entity id -> what to carry; the id stays here
        self.status: str | None = None
        self.ended_at: str | None = None
        self.reward: int | None = None

    @property
    def known(self) -> bool:
        """Seen in the log with something to show: accepted, or any leg (a contract tracked
        again after a reset comes back through its markers, objectives and states)."""
        return self.title is not None or bool(self.legs)

    def kind(self) -> str:
        low = (self.tag_kind or "generic").lower()
        if low != "generic":                     # which real hauls carry too: then the generator tells
            return "cargo" if "haul" in low or "cargo" in low else low
        if (self.contract or "").startswith("HaulCargo_") or (self.generator or "").endswith("_Hauling"):
            return "cargo"
        return "other"

    def leg(self, objective_id: str, action: str | None) -> _Leg | None:
        found = self.legs.get(objective_id)
        if found is None:
            action = action or _action_of(objective_id)
            if action is None:
                return None
            found = self.legs[objective_id] = _Leg(objective_id, action)
        elif action and not _action_of(objective_id):
            found.action = action
        return found

    def dropoffs(self) -> list[_Leg]:
        return [leg for leg in self.legs.values() if leg.action == "dropoff"]


def _attach(legs: list[_Leg], contract: str | None = None) -> None:
    """Lists each announced drop-off under the nearest "Collect" announced before it (of the
    same goods, when the drop-off names its own). The game shows them nested in that order.
    From one station to another there is no "Collect" text: pickup_<id>_3 loads what dropoff_<id>_3 delivers."""
    collects: list[_Leg] = []
    for leg in legs:
        leg.source = None
    for leg in sorted((leg for leg in legs if leg.said is not None), key=lambda leg: leg.said):
        if leg.action == "pickup":
            if leg.commodity is not None:
                collects.append(leg)
        else:
            leg.source = next((p for p in reversed(collects)
                               if leg.commodity in (None, p.commodity)), None)
    pickups = {leg.id: leg for leg in legs if leg.action == "pickup"}
    if (contract or "").startswith(A_TO_B) and len(pickups) > 1:        # just one: it is every delivery's
        for leg in legs:
            if leg.action == "dropoff" and leg.source is None:
                leg.source = pickups.get(leg.id.replace("dropoff_", "pickup_", 1))


def _pickup_lines(leg: _Leg, undone: int, drops: list[_Leg]) -> list[tuple]:
    """(commodity, scu) an undone pickup leg loads; (None, None) when the game does not say.
    `drops` are the contract's drop-offs, `undone` its open pickups with none listed under."""
    if leg.total is not None:                    # a "Collect n/m SCU" text gave its own numbers
        return [(leg.commodity, leg.remaining())]
    own = [d for d in drops if d.source is leg]
    if own:
        if any(d.total is None and not d.done for d in own):
            return [(leg.commodity, None)]
        return [(leg.commodity or own[0].goods, sum(d.remaining() for d in own))]
    drops = [d for d in drops if d.source is None]        # the rest is under another pickup
    if undone != 1 or not drops or any(d.total is None and not d.done for d in drops):
        return [(None, None)]
    needed: dict = {}
    for d in drops:
        if d.remaining() > 0:
            needed[d.goods] = needed.get(d.goods, 0) + d.remaining()
    return list(needed.items())


def _loads(leg: _Leg, undone: int, drops: list[_Leg]) -> list[dict]:
    """A pickup leg's `loads`: what is still to load, or its own numbers once done. A leg with
    its own total ("Collect n/m SCU") also says how much of it is loaded (`scu_done`)."""
    own = [d for d in drops if d.source is leg]
    totals = {}
    if leg.total is None and own and all(d.total is not None for d in own):
        totals = {"scu_total": _num(sum(d.total for d in own))}
    if not leg.done:
        lines = _pickup_lines(leg, undone, drops)
    elif totals:
        lines = [(leg.commodity, totals["scu_total"])]
    elif leg.commodity is not None or leg.total is not None:
        lines = [(leg.commodity, leg.total)]
    else:
        lines = []
    loaded = {} if leg.total is None else {"scu_done": _num(leg.total if leg.done else leg.done_scu)}
    return [{"commodity": c, "scu": None if scu is None else _num(scu), **totals, **loaded}
            for c, scu in lines]


def _stations(entries: list, matched: set, progress: dict | None) -> dict:
    """`stations` (something left to load or unload, most to move first) and
    `pickups_unplaced`. `entries` are (contract, legs); a contract's index is its colour.
    `progress` is the tracked contract's objective, `matched` the log missions it can be."""
    stations: dict[str, dict] = {}              # normalised name -> place, deliveries, pickups

    def station(place: str) -> dict:
        return stations.setdefault(_norm(place), {"place": place, "deliveries": {}, "pickups": {}})

    for color, (out, legs) in enumerate(entries):
        for leg in legs:
            if leg.action == "dropoff" and leg.remaining() > 0:
                lines = station(leg.place or "Unknown")["deliveries"]
                key = (out["id"], color, leg.goods)
                lines[key] = lines.get(key, 0) + leg.remaining()
    # Where the tracked "Collect ... from <place>" applies; never to one of several candidates.
    collect = progress["place"] if progress and progress["action"] == "collect" else None
    collect_id = next(iter(matched)) if len(matched) == 1 else None
    unplaced: dict = {}
    for color, (out, legs) in enumerate(entries):
        drops = [leg for leg in legs if leg.action == "dropoff"]
        if out["kind"] != "cargo" and not any(d.total for d in drops):
            continue                             # a parcel or person, not cargo
        undone = [leg for leg in legs if leg.action == "pickup" and not leg.done]
        hint = collect if out["id"] == collect_id and not any(
            _norm(leg.place) == _norm(collect) for leg in undone) else None
        open_count = sum(not any(d.source is leg for d in drops) for leg in undone)
        for leg in undone:
            place = leg.place
            if place is None and hint:
                place, hint = hint, None
            loads = [(c, scu) for c, scu in _pickup_lines(leg, open_count, drops) if scu != 0]
            if not loads:
                continue
            lines = station(place)["pickups"] if place else unplaced
            for commodity, scu in loads:
                key = (out["id"], color, commodity)
                lines[key] = None if scu is None else scu + (lines.get(key) or 0)

    def rows(lines: dict) -> list[dict]:
        return [{"mission_id": mission, "color": color, "commodity": commodity,
                 "scu": None if scu is None else _num(scu)}
                for (mission, color, commodity), scu in lines.items()]

    result = []
    for s in stations.values():
        known = [scu for scu in s["pickups"].values() if scu is not None]
        result.append({"place": s["place"], "load": _num(sum(known)) if known else None,
                       "unload": _num(sum(s["deliveries"].values())),
                       "pickups": rows(s["pickups"]), "deliveries": rows(s["deliveries"])})
    result.sort(key=lambda s: (-((s["load"] or 0) + s["unload"]), s["place"]))
    return {"stations": result, "pickups_unplaced": rows(unplaced)}


_DELIVER = re.compile(r"^deliver\s+(.+?)\s+to\s+(.+)$", re.I)
_CARRY = re.compile(r"^(?:deliver\s+(?P<a>.+?)\s+to|collect\s+(?P<b>.+?)\s+from)\s+(?P<place>.+?)\s*\.?$", re.I)


def _said(m: _Mission, key: str) -> tuple[str | None, str | None]:
    """(goods, place) as the game's words for this objective say them."""
    leg, words = m.legs.get(key), _CARRY.match(m.words.get(key, ""))
    named = leg.place if leg and leg.named else None
    if words:
        return words["a"] or words["b"], named if named and _SYSTEM.fullmatch(words["place"]) else words["place"]
    return (leg.commodity, leg.place) if leg and leg.said is not None else (None, named)


def _parcels(m: _Mission, places: dict) -> tuple[list[dict], dict[str, str]]:
    """What the mission has to carry, like things of one pickup and drop-off together, and the
    name of what each objective moves."""
    groups: dict[tuple, dict] = {}
    names: dict[str, str] = {}
    for item in m.items.values():
        up, down = m.legs.get(item.pickup_id), m.legs.get(item.dropoff_id)
        said = _DELIVER.match(m.words.get(item.dropoff_id, ""))
        name = (up.commodity if up else None) or (said[1] if said else None) or item.name
        dropped = bool(down and down.done)
        row = groups.setdefault((name, item.pickup_id, item.dropoff_id), {
            "name": name, "count": 0, "from": places.get((m.id, item.pickup_id)) or (up.place if up else None),
            "to": places.get((m.id, item.dropoff_id)) or (down.place if down else None),
            "picked": dropped or bool(up and up.done), "dropped": dropped})
        row["count"] += 1
        for key in (item.pickup_id, item.dropoff_id):
            if key:
                names.setdefault(key, name)
    return list(groups.values()), names


class Tracker:
    def __init__(self) -> None:
        self._namer: Callable[[str, tuple], str | None] | None = None
        self.reset()

    def reset(self) -> None:
        self._missions: dict[str, _Mission] = {}
        self._objective_owner: dict[str, str] = {}       # objective id -> mission id
        self._last_ended: _Mission | None = None
        self._said = 0
        self._done_words: DoneWords | None = None
        self._places: dict | None = None                 # see _where
        self._payments = Payments()
        self._unheard: set[str] | None = None            # open before the player joined, not listed again; None: no join seen
        self._arrived: str | None = None

    def name_spots(self, namer: Callable[[dict[str, tuple]], str | None]) -> None:
        """`namer` gives the station of a marker ({zone: its position there}), for the stops the game does not name."""
        self._namer, self._places = namer, None

    def _name_legs(self) -> None:
        if self._namer is None:
            return
        for m in self._missions.values():
            shared: dict[str, dict] = {}
            if (m.contract or "").startswith(A_TO_B):       # one station to load, one to unload: any marker tells
                for leg in m.legs.values():
                    shared.setdefault(leg.action, {}).update(leg.spots)
            for leg in m.legs.values():
                if leg.named or leg.place is not None and not _SYSTEM.fullmatch(leg.place):
                    continue
                name = self._namer({**shared.get(leg.action, {}), **leg.spots})
                if name:
                    leg.told, leg.place, leg.named, self._places = leg.place, name, True, None

    def _mission(self, mission_id: str) -> _Mission:
        if self._unheard:
            self._unheard.discard(mission_id)
        return self._missions.setdefault(mission_id, _Mission(mission_id))

    # ---- events ----

    def balance(self, value: int | None, now: float) -> bool:
        """The wallet, None while unknown. True when it paid a finished mission."""
        return self._payments.balance(value, now)

    def apply(self, event: Event, where: str | None = None, now: float | None = None) -> None:
        """`where` is the player's innermost location as the event happens; None for old
        lines read back from the log. A pickup leg that completes keeps it. `now` is the clock
        given to `balance`, None for old lines too: what they paid is not known."""
        if not isinstance(event, (Reward, MissionTag, DoneWords)):
            self._places = None
        if isinstance(event, DoneWords):
            self._done_words = event
        elif isinstance(event, DoneId):
            words, self._done_words = self._done_words, None
            if words and words.time == event.time and event.mission_id in self._missions:
                self._missions[event.mission_id].words.setdefault(event.objective_id, words.text)
        elif isinstance(event, Joined):
            self._unheard, self._arrived = {m.id for m in self._missions.values() if m.status is None}, None
        elif isinstance(event, InUniverse):
            self._arrived = event.time if self._unheard is not None else None
        elif isinstance(event, Accepted):
            m = self._mission(event.mission_id)
            if m.title is None:
                m.title, m.accepted_at = event.title, event.time
        elif isinstance(event, Marker):
            m = self._mission(event.mission_id)
            m.generator = event.generator or m.generator
            m.contract = event.contract or m.contract
            m.definition_id = event.definition_id or m.definition_id
            if event.objective_id:
                leg = m.leg(event.objective_id, None)
                if leg is not None and event.zone and event.at:
                    leg.spots[event.zone] = event.at
                self._objective_owner[event.objective_id] = m.id
        elif isinstance(event, MissionTag):
            self._mission(event.mission_id).tag_kind = event.mission_type
        elif isinstance(event, Leg):
            self._apply_leg(event, where)
        elif isinstance(event, Objective):
            self._mission(event.mission_id).words[event.objective_id] = event.text
        elif isinstance(event, Item):
            items = self._mission(event.mission_id).items
            if event.pickup_id or event.item_id not in items:       # it is written twice, first without
                items[event.item_id] = event
        elif isinstance(event, ObjectiveState):
            m = self._mission(event.mission_id)
            leg = m.leg(event.objective_id, None) if m else None
            if leg is not None:
                self._objective_owner[event.objective_id] = m.id
            if leg is not None and event.completed:
                was_done = leg.done
                leg.completed = True
                if leg.total is not None:
                    leg.done_scu = leg.total
                self._record_pickup(leg, was_done, where)
        elif isinstance(event, Ended):
            m = self._mission(event.mission_id)
            if m.status is None:
                m.status, m.ended_at = event.status, event.time
                self._last_ended = m
                if now is not None and m.status == "complete":
                    self._payments.completed(m, now)
                self._prune()
            elif m.status == "failed" and event.status == "abandoned":
                m.status = "abandoned"           # the second of the two lines says it better
        elif isinstance(event, Reward):
            m = self._last_ended
            if m is not None and m.reward is None:
                gap = (_seconds(event.time) or 0) - (_seconds(m.ended_at) or 0)
                if 0 <= gap <= REWARD_WINDOW_S:
                    m.reward = event.auec

    def settle(self, now: float) -> set[str] | None:
        """Once after each arrival in the universe, when the game has had the time to list the missions it still has:
        the ids of those. The others are over (the game drops them when the player stays away) and forgotten here,
        neither failed nor abandoned. None the rest of the time. `now`: seconds, as the log's stamps."""
        arrived = _seconds(self._arrived)
        if arrived is None or now - arrived < SETTLE_S:
            return None
        for mission_id in self._unheard:
            self._missions.pop(mission_id, None)
        self._unheard, self._arrived, self._places = None, None, None
        return {m.id for m in self._missions.values() if m.status is None}

    @staticmethod
    def _record_pickup(leg: _Leg, was_done: bool, where: str | None) -> None:
        if leg.action == "pickup" and leg.done and not was_done and leg.place is None:
            leg.place = where

    def _apply_leg(self, e: Leg, where: str | None) -> None:
        mission_id = e.mission_id or self._objective_owner.get(e.objective_id)
        if mission_id is None:
            return
        m = self._mission(mission_id)
        self._objective_owner[e.objective_id] = mission_id
        leg = m.leg(e.objective_id, e.action or "dropoff")
        if leg is None:
            return
        was_done = leg.done
        if leg.said is None:
            self._said += 1
            leg.said = self._said
        if e.total is not None:
            leg.done_scu, leg.total = e.done, e.total
        leg.commodity = e.commodity or leg.commodity
        if e.place and not (leg.named and _SYSTEM.fullmatch(e.place)):
            leg.place, leg.named = e.place, False
        self._record_pickup(leg, was_done, where)

    def _prune(self) -> None:
        ended = sorted((m for m in self._missions.values() if m.status and m.known),
                       key=lambda m: m.ended_at or "")
        for m in ended[:-MAX_ENDED_KEPT]:
            del self._missions[m.id]

    # ---- output ----

    def last_ended_accepted_at(self) -> str | None:
        """When the most recently ended contract was accepted: the start of the last run when the
        app never saw it active (it read the log after the hand-in)."""
        ended = [m for m in self._missions.values() if m.known and m.status and m.ended_at]
        return max(ended, key=lambda m: _seconds(m.ended_at) or 0).accepted_at if ended else None

    def earnings(self, override=lambda key: None) -> dict:
        """{earned_auec, types: [{type, count, earned_auec, unknown}]} of the completed missions, best
        type first. `unknown`: how many of them have no known amount. `override`: the pilot's type
        for a contract key (scfm/mission.py), if any."""
        types: dict[str, dict] = {}
        for m in self._missions.values():
            if not (m.known and m.status == "complete"):
                continue
            kind = override(contract_key(m.definition_id, m.title)) or classify(m.title, None) \
                or (m.kind() if m.kind() in MISSION_TYPES and m.kind() != "other" else None) \
                or classify((m.contract or "").replace("_", " "), None) or "other"
            row = types.setdefault(kind, {"type": kind, "count": 0, "earned_auec": 0, "unknown": 0})
            row["count"] += 1
            row["earned_auec"] += m.reward or 0
            row["unknown"] += m.reward is None
        rows = sorted(types.values(), key=lambda r: (-r["earned_auec"], -r["count"], r["type"]))
        return {"earned_auec": sum(r["earned_auec"] for r in rows), "types": rows}

    def completed_contracts(self) -> list[str | None]:
        """The contract definition ids of the completed missions, one for each; None when not known."""
        return [m.definition_id for m in self._missions.values() if m.known and m.status == "complete"]

    def open_missions(self) -> list[dict]:
        """The missions this log says are open, in order, for scfm/mission_book.py."""
        return [self._brief(m) for m in self._missions.values() if m.known and m.status is None]

    def ended_missions(self) -> list[dict]:
        """All that ended, even those accepted in an earlier log: these have no title."""
        return [self._brief(m) for m in self._missions.values() if m.status]

    def hear(self, tracked: dict | None) -> None:
        """The telemetry's objective names the stop when the log did not: the one of the same goods, or the only one
        left without a place. Nothing when two missions are alike."""
        text = (tracked or {}).get("objective") or ""
        words = _CARRY.match(text)
        if not words or scu_progress(text) and scu_progress(text)["total"] is not None:
            return
        alike = [m for m in self._missions.values() if m.status is None and (
            m.definition_id == tracked["contract_id"] if m.definition_id and tracked.get("contract_id") else m.title == tracked.get("title"))]
        if len(alike) != 1:
            return
        m, action = alike[0], "dropoff" if words["a"] else "pickup"
        if text in m.words.values():
            return
        left = [k for k, leg in m.legs.items() if leg.action == action and not leg.done and not _said(m, k)[1]]
        source = {item.dropoff_id: item.pickup_id for item in m.items.values()}
        same = [k for k in left if action == "dropoff" and _norm(_said(m, source.get(k) or "")[0]) == _norm(words["a"])]
        for keys in (same, left):
            if len(keys) == 1:
                m.words[keys[0]], self._places = text, None
                return

    def _where(self) -> dict[tuple[str, str], str]:
        """(mission id, objective id) -> its place: the game's words, else the name of another stop at the same spot,
        even of a finished mission. An unnamed spot where two open missions meet gets a name too."""
        self._name_legs()
        if self._places is not None:
            return self._places
        said = {(m.id, k): _said(m, k)[1] for m in self._missions.values() for k in {**m.legs, **m.words}}
        placed = [(m, k, leg) for m in self._missions.values() for k, leg in m.legs.items() if leg.spots][-SPOTS_READ:]
        group = list(range(len(placed)))

        def root(i: int) -> int:
            while group[i] != i:
                i = group[i]
            return i

        for i, (_, _, a) in enumerate(placed):
            for j in range(i):
                b = placed[j][2]
                if any(z in b.spots and math.dist(at, b.spots[z]) <= SPOT_M for z, at in a.spots.items()):
                    group[root(i)] = root(j)
        spots: dict[int, list] = {}
        for i, (m, k, _) in enumerate(placed):
            spots.setdefault(root(i), []).append((m, (m.id, k)))
        places = {key: name for key, name in said.items() if name and _norm(name) not in VAGUE}
        vague = [[key] for key, name in said.items() if name and _norm(name) in VAGUE
                 and not any(key == k for stops in spots.values() for _, k in stops)]
        unnamed = 0
        for stops in spots.values():
            names = [said.get(key) for _, key in stops if said.get(key)]
            name = next((n for n in names if _norm(n) not in VAGUE), None)
            if name is None and names:
                vague.append([key for _, key in stops])
                continue
            if name is None and len({m.id for m, _ in stops if m.status is None}) > 1:
                unnamed += 1
                name = f"Unnamed place {unnamed}"
            if name:
                for _, key in stops:
                    places.setdefault(key, name)
        for n, keys in enumerate(vague, 1):
            name = next(said[key] for key in keys if said.get(key))
            places.update({key: f"{name} {n}" for key in keys})
        self._places = places
        return places

    def _brief(self, m: _Mission) -> dict:
        places = self._where()
        parcels, names = _parcels(m, places)
        # only what the game put into words or gave a parcel: it also makes objectives it never shows
        ids = [k for k in dict.fromkeys([*m.words, *m.legs, *names])
               if k in m.words or k in names or (m.id, k) in places or m.legs[k].place]
        legs = []
        for key in ids:
            leg = m.legs.get(key)
            legs.append({"action": leg.action if leg else _action_of(key),
                         "place": places.get((m.id, key)) or (leg.place if leg else None),
                         "goods": (leg.goods if leg else None) or names.get(key), "done": bool(leg and leg.done),
                         "text": m.words.get(key)})
        return {"id": m.id, "title": m.title or m.contract or "Unknown contract", "giver": _giver(m.generator),
                "definition_id": m.definition_id, "accepted_at": m.accepted_at, "legs": legs, "parcels": parcels}

    def outcomes(self) -> dict:
        """How many missions ended each way: {complete, failed, abandoned}."""
        ended = [m.status for m in self._missions.values() if m.known and m.status]
        return {status: ended.count(status) for status in ("complete", "failed", "abandoned")}

    def ended_since(self, stamp: str | None) -> tuple:
        """(SCU delivered, contracts completed) by the contracts that ended at or after
        `stamp`; (0, 0) without one."""
        since = _seconds(stamp)
        delivered, completed = 0, 0
        for m in self._missions.values():
            at = _seconds(m.ended_at)
            if since is None or at is None or at < since or not (m.status and m.known):
                continue
            complete = m.status == "complete"
            completed += complete
            delivered += sum((leg.total or 0) if complete or leg.done else leg.done_scu
                             for leg in m.dropoffs())
        return _num(delivered), completed

    def snapshot(self, capacity_status: dict | None = None, status: str = "ok",
                 destination: str | None = None, tracked: dict | None = None) -> dict:
        """The hub `missions` dict. `tracked` is the telemetry's tracked contract
        ({contract_id, title, giver, objective}); it is listed (source "telemetry") when no
        active log mission has the same contract definition id."""
        capacity = None
        if capacity_status and capacity_status.get("capacity_scu") is not None:
            capacity = capacity_status["capacity_scu"]
        self._name_legs()
        active = [m for m in self._missions.values() if m.known and m.status is None]
        tracked_title = tracked.get("title") if tracked else None
        progress = scu_progress(tracked.get("objective")) if tracked else None
        matched = {m.id for m in active if tracked and self._is_tracked(m, tracked, progress)}
        self._count_delivered([m for m in active if m.id in matched], progress)
        entries = []        # (public contract dict, [(leg, remaining)])
        for m in active:
            title = m.title or (tracked_title if m.id in matched else None) \
                or m.contract or "Unknown contract"
            entries.append(self._entry(m.id, title, _giver(m.generator), m.kind(), m.contract,
                                       m.accepted_at, "log", list(m.legs.values())))
        if tracked and not matched:
            legs = []
            if progress:
                leg = _Leg("telemetry-objective",
                           "pickup" if progress["action"] == "collect" else "dropoff")
                leg.done_scu, leg.total = progress["done"] or 0, progress["total"]
                leg.commodity, leg.place = progress["commodity"], progress["place"]
                legs.append(leg)
            entries.append(self._entry(f"telemetry:{tracked.get('contract_id') or tracked_title}",
                                       tracked_title or "Tracked contract", tracked.get("giver"),
                                       "cargo" if legs and (progress["total"] is not None
                                       or classify(tracked_title, None) == "cargo") else "other",
                                       None, None, "telemetry", legs))
        active_out, by_place, dests = [], {}, []
        t_total = t_done = t_remaining = 0
        for color, (out, legs) in enumerate(entries):
            out["legs"] = []
            drops = [leg for leg in legs if leg.action == "dropoff"]
            undone = sum(leg.action == "pickup" and not leg.done
                         and not any(d.source is leg for d in drops) for leg in legs)
            for leg in legs:
                item = leg.public()
                item["color"] = color
                if leg.action == "pickup":
                    item["loads"] = _loads(leg, undone, drops)
                left = leg.remaining() if leg.action == "dropoff" else 0
                item["share"] = round(left / capacity, 4) if (
                    leg.action == "dropoff" and capacity) else None
                out["legs"].append(item)
                if left > 0:
                    place = by_place.setdefault(leg.place or "Unknown", {})
                    entry = place.setdefault(leg.goods or "Unknown", [0, set()])
                    entry[0] += left
                    entry[1].add(out["id"])
                    if destination and _same_place(destination, leg.place):
                        dests.append({"mission_id": out["id"], "title": out["title"],
                                      "color": color, "commodity": leg.goods or "Unknown",
                                      "scu": _num(left)})
            t_total, t_done, t_remaining = (t_total + out["scu_total"], t_done + out["scu_done"],
                                            t_remaining + out["scu_remaining"])
            active_out.append(out)
        by_dropoff = []
        for place, items in by_place.items():
            rows = sorted(({"commodity": c, "scu": _num(v[0]), "missions": len(v[1])}
                           for c, v in items.items()), key=lambda r: (-r["scu"], r["commodity"]))
            by_dropoff.append({"place": place, "scu": _num(sum(r["scu"] for r in rows)),
                               "items": rows})
        by_dropoff.sort(key=lambda p: (-p["scu"], p["place"]))
        cap_out = None
        if capacity is not None:
            free = _num(capacity - t_remaining)
            cap_out = {"class_name": capacity_status.get("class_name"),
                       "ship_name": capacity_status.get("ship_name"),
                       "capacity_scu": capacity, "free_scu": free, "over": free < 0}
        ended = sorted((m for m in self._missions.values() if m.known and m.status),
                       key=lambda m: m.ended_at or "", reverse=True)
        return {
            "status": status,
            "active": active_out,
            "ended": [{"id": m.id, "title": m.title or m.contract or "Unknown contract",
                       "giver": _giver(m.generator), "status": m.status,
                       "ended_at": m.ended_at, "reward_auec": m.reward}
                      for m in ended[:MAX_ENDED_SHOWN]],
            "totals": {"contracts": len(active_out), "scu_total": _num(t_total),
                       "scu_done": _num(t_done), "scu_remaining": _num(t_remaining),
                       "earned_auec": sum(m.reward or 0 for m in ended)},
            "by_dropoff": by_dropoff,
            **_stations(entries, matched, progress),
            "destination": ({"name": destination, "scu": _num(sum(d["scu"] for d in dests)),
                             "items": dests} if dests else None),
            "capacity": cap_out}

    def _count_delivered(self, missions: list[_Mission], progress: dict | None) -> None:
        """Keep what the telemetry says is delivered: the log announces a drop-off once, at 0. Nothing when
        more than one drop-off fits."""
        if not progress or progress["action"] != "deliver":
            return
        legs = [leg for m in missions for leg in m.dropoffs() if leg.total == progress["total"]
                and (progress["place"] in (leg.place, leg.told) or _SYSTEM.fullmatch(leg.told or leg.place or ""))
                and progress["commodity"] in (None, leg.goods)]
        if len(legs) != 1:
            return
        legs[0].done_scu = max(legs[0].done_scu, progress["done"])
        # near the station the telemetry has its name, where the log only said the star system
        if progress["place"] and not _SYSTEM.fullmatch(progress["place"]):
            (m,) = [m for m in missions if legs[0] in m.legs.values()]
            for leg in m.dropoffs() if (m.contract or "").startswith(A_TO_B) else legs:
                if leg.place and _SYSTEM.fullmatch(leg.place):
                    leg.told, leg.place, leg.named = leg.place, progress["place"], True
                    self._places = None

    @staticmethod
    def _is_tracked(m: _Mission, tracked: dict, progress: dict | None) -> bool:
        """The log mission is the telemetry's tracked contract: same definition id, else (no id
        known, e.g. re-created after a reset) the same title or the same drop-off place and
        commodity."""
        if m.definition_id and tracked.get("contract_id"):
            return m.definition_id == tracked["contract_id"]
        if m.title and tracked.get("title") and m.title == tracked["title"]:
            return True
        return bool(progress and progress["place"] and any(
            progress["place"] in (leg.place, leg.told) and leg.commodity == progress["commodity"]
            for leg in m.dropoffs()))

    @staticmethod
    def _entry(mission_id, title, giver, kind, contract, accepted_at, source, legs):
        _attach(legs, contract)
        drops = [leg for leg in legs if leg.action == "dropoff"]
        total = sum(leg.total or 0 for leg in drops)
        remaining = sum(leg.remaining() for leg in drops)
        return ({"id": mission_id, "title": title, "giver": giver, "kind": kind,
                 **_title_info(title),
                 "contract": contract, "accepted_at": accepted_at, "source": source,
                 "legs": [], "scu_total": _num(total), "scu_done": _num(total - remaining),
                 "scu_remaining": _num(remaining)}, legs)
