"""Events -> missions. Pure; the hub `missions` payload comes from `snapshot`."""
from __future__ import annotations

import re
from datetime import datetime

from scfm.mission import scu_progress

from scfm.gamelog.events import (Accepted, Ended, Event, Leg, Marker, MissionTag,
                                 ObjectiveState, Reward)

MAX_ENDED_SHOWN = 10
MAX_ENDED_KEPT = 200
REWARD_WINDOW_S = 5.0
MIN_MATCH = 3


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


def _num(value: float):
    return int(value) if value == int(value) else value


class _Leg:
    def __init__(self, objective_id: str, action: str) -> None:
        self.id, self.action = objective_id, action
        self.commodity: str | None = None
        self.place: str | None = None
        self.done_scu: float = 0
        self.total: float | None = None
        self.completed = False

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
        return {"id": self.id, "action": self.action, "commodity": self.commodity,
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
        self.status: str | None = None
        self.ended_at: str | None = None
        self.reward: int | None = None

    @property
    def known(self) -> bool:
        """Seen in the log with something to show: accepted, or any leg (a contract tracked
        again after a reset comes back through its markers, objectives and states)."""
        return self.title is not None or bool(self.legs)

    def kind(self) -> str:
        if self.tag_kind:
            low = self.tag_kind.lower()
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


def _pickup_lines(leg: _Leg, undone: int, drops: list[_Leg]) -> list[tuple]:
    """(commodity, scu) an undone pickup leg loads; (None, None) when the game does not say."""
    if leg.total is not None:                    # a "Collect n/m SCU" text gave its own numbers
        return [(leg.commodity, leg.remaining())]
    if undone != 1 or not drops or any(d.total is None and not d.done for d in drops):
        return [(None, None)]
    needed: dict = {}
    for d in drops:
        if d.remaining() > 0:
            needed[d.commodity] = needed.get(d.commodity, 0) + d.remaining()
    return list(needed.items())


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
                key = (out["id"], color, leg.commodity)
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
        for leg in undone:
            place = leg.place
            if place is None and hint:
                place, hint = hint, None
            lines = station(place)["pickups"] if place else unplaced
            for commodity, scu in _pickup_lines(leg, len(undone), drops):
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


class Tracker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._missions: dict[str, _Mission] = {}
        self._objective_owner: dict[str, str] = {}       # objective id -> mission id
        self._last_ended: _Mission | None = None

    def _mission(self, mission_id: str) -> _Mission:
        return self._missions.setdefault(mission_id, _Mission(mission_id))

    # ---- events ----

    def apply(self, event: Event, where: str | None = None) -> None:
        """`where` is the player's innermost location as the event happens; None for old
        lines read back from the log. A pickup leg that completes keeps it."""
        if isinstance(event, Accepted):
            m = self._mission(event.mission_id)
            if m.title is None:
                m.title, m.accepted_at = event.title, event.time
        elif isinstance(event, Marker):
            m = self._mission(event.mission_id)
            m.generator = event.generator or m.generator
            m.contract = event.contract or m.contract
            m.definition_id = event.definition_id or m.definition_id
            if event.objective_id:
                m.leg(event.objective_id, None)
                self._objective_owner[event.objective_id] = m.id
        elif isinstance(event, MissionTag):
            self._mission(event.mission_id).tag_kind = event.mission_type
        elif isinstance(event, Leg):
            self._apply_leg(event, where)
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
                self._prune()
        elif isinstance(event, Reward):
            m = self._last_ended
            if m is not None and m.reward is None:
                gap = (_seconds(event.time) or 0) - (_seconds(m.ended_at) or 0)
                if 0 <= gap <= REWARD_WINDOW_S:
                    m.reward = event.auec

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
        leg.done_scu, leg.total = e.done, e.total
        leg.commodity = e.commodity or leg.commodity
        leg.place = e.place or leg.place
        self._record_pickup(leg, was_done, where)

    def _prune(self) -> None:
        ended = sorted((m for m in self._missions.values() if m.status and m.known),
                       key=lambda m: m.ended_at or "")
        for m in ended[:-MAX_ENDED_KEPT]:
            del self._missions[m.id]

    # ---- output ----

    def snapshot(self, capacity_status: dict | None = None, status: str = "ok",
                 destination: str | None = None, tracked: dict | None = None) -> dict:
        """The hub `missions` dict. `tracked` is the telemetry's tracked contract
        ({contract_id, title, giver, objective}); it is listed (source "telemetry") when no
        active log mission has the same contract definition id."""
        capacity = None
        if capacity_status and capacity_status.get("capacity_scu") is not None:
            capacity = capacity_status["capacity_scu"]
        active = [m for m in self._missions.values() if m.known and m.status is None]
        tracked_title = tracked.get("title") if tracked else None
        progress = scu_progress(tracked.get("objective")) if tracked else None
        matched = {m.id for m in active if tracked and self._is_tracked(m, tracked, progress)}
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
                leg.done_scu, leg.total = progress["done"], progress["total"]
                leg.commodity, leg.place = progress["commodity"], progress["place"]
                legs.append(leg)
            entries.append(self._entry(f"telemetry:{tracked.get('contract_id') or tracked_title}",
                                       tracked_title or "Tracked contract", tracked.get("giver"),
                                       "cargo" if legs else "other", None, None, "telemetry", legs))
        active_out, by_place, dests = [], {}, []
        t_total = t_done = t_remaining = 0
        for color, (out, legs) in enumerate(entries):
            out["legs"] = []
            for leg in legs:
                item = leg.public()
                item["color"] = color
                left = leg.remaining() if leg.action == "dropoff" else 0
                item["share"] = round(left / capacity, 4) if (
                    leg.action == "dropoff" and capacity) else None
                out["legs"].append(item)
                if left > 0:
                    place = by_place.setdefault(leg.place or "Unknown", {})
                    entry = place.setdefault(leg.commodity or "Unknown", [0, set()])
                    entry[0] += left
                    entry[1].add(out["id"])
                    if destination and _same_place(destination, leg.place):
                        dests.append({"mission_id": out["id"], "title": out["title"],
                                      "color": color, "commodity": leg.commodity or "Unknown",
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
            leg.place == progress["place"] and leg.commodity == progress["commodity"]
            for leg in m.dropoffs()))

    @staticmethod
    def _entry(mission_id, title, giver, kind, contract, accepted_at, source, legs):
        drops = [leg for leg in legs if leg.action == "dropoff"]
        total = sum(leg.total or 0 for leg in drops)
        remaining = sum(leg.remaining() for leg in drops)
        return ({"id": mission_id, "title": title, "giver": giver, "kind": kind,
                 "contract": contract, "accepted_at": accepted_at, "source": source,
                 "legs": [], "scu_total": _num(total), "scu_done": _num(total - remaining),
                 "scu_remaining": _num(remaining)}, legs)
