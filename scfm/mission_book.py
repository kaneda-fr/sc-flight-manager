"""Every mission seen and not finished yet, published as `open_missions`.

Game.log starts again with the game, and the telemetry only gives the tracked contract. So the missions are
kept here, saved in `<cache>/open_missions.json`, until the log writes their end, the pilot clears them, or the
player is back in the universe and the game no longer lists them (`keep_only`).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from scfm.cargo import _read_json, _write

KEEP, KEEP_GONE = 40, 300
_TEXT = ("id", "title", "giver", "definition_id", "accepted_at", "objective")


def _stops(row: dict) -> list:
    return sorted((s["action"] or "", (s["text"] or s["place"] or "").lower()) for s in row["legs"])


def _next(row: dict) -> str | None:
    open_legs = [s for s in row["legs"] if not s["done"]]
    leg = next((s for s in open_legs if s["action"] == "pickup"), None) or next(
        (s for s in open_legs if s["action"]), None) or (open_legs[-1] if open_legs else None)
    if leg is None:
        return row["objective"]
    if leg["text"]:
        return leg["text"]
    verb, link = ("Collect", "from") if leg["action"] == "pickup" else ("Deliver", "to")
    return " ".join([verb, *([leg["goods"]] if leg["goods"] else []), *([link, leg["place"]] if leg["place"] else [])])


def _same_place(place: str) -> str:
    return " ".join(place.casefold().split()).rstrip(".")


def _places(row: dict, key=_same_place) -> dict[str, dict[str, str]]:
    """Where the things not delivered yet are picked up and dropped off. A pickup already made
    counts until the drop-off: something else may still wait at that place."""
    if row["parcels"]:
        steps = [(a, p[k]) for p in row["parcels"] if not p["dropped"] for a, k in (("pickup", "from"), ("dropoff", "to"))]
    else:
        steps = [(s["action"], s["place"]) for s in row["legs"] if s["action"] and not s["done"]]
    return {action: {key(place): place for a, place in steps if a == action and place}
            for action in ("pickup", "dropoff")}


def _shared(row: dict, now: dict | None, key=_same_place) -> dict[str, list[str]]:
    """The places of `now`, pickups and drop-offs alike, where `row` still has something to pick up, or to drop off."""
    if now is None:
        return {"pickup": [], "dropoff": []}
    todo = {(s["action"], key(s["place"])) for s in row["legs"] if s["place"] and not s["done"]}
    places = {**now["dropoff"], **now["pickup"]}
    return {action: [place for k, place in places.items() if (action, k) in todo] for action in now}


class MissionBook:
    def __init__(self) -> None:
        self.hubs: dict[str, str] = {}          # part of a hub -> its core (scfm/places.py): one place
        self._rows: dict[str, dict] = {}
        self._gone: dict[str, None] = {}        # ended or cleared: not listed again (ordered, as a set)
        self._current: set[str] = set()
        self._tracked: str | None = None
        self._sure = True                       # the tracked one cannot be a look-alike
        self._seen: tuple | None = None         # the last input: telemetry frames repeat it

    def reset(self) -> None:
        self.__init__()

    def observe(self, open_: list[dict], ended: list[dict], tracked: dict | None) -> bool:
        """What this Game.log and the telemetry say now. True when there is something to save."""
        if (open_, ended, tracked) == self._seen:
            return False
        self._seen = (open_, ended, tracked)
        before = json.dumps(self.to_json())
        here = {m["id"] for m in open_}
        for m in ended:
            if m["id"] not in self._gone:
                if m["id"] not in self._rows:
                    self._drop_twin(m, here)
                self._forget(m["id"])
        for m in open_:
            if m["id"] in self._gone:
                continue
            old = self._rows.get(m["id"])
            took = old is not None and old["took"]
            if not took and (old is None or _stops(old) != _stops(m)):      # its stops come after its acceptance
                took = self._drop_twin(m, here)
            # the log never says that an objective other than a pickup or a drop-off is done
            legs = [s for s in m["legs"] if s["action"]]
            done, total = sum(s["done"] for s in legs), len(legs)
            self._rows[m["id"]] = {**m, "took": took, "objective": old and old["objective"],
                                   "done": max(done, old["done"]) if old else done, "total": max(total, old["total"]) if old else total}
        self._current, self._tracked = here, None
        if tracked and tracked.get("title"):
            self._track(tracked, open_, ended)
        while len(self._rows) > KEEP:
            del self._rows[next(iter(self._rows))]
        while len(self._gone) > KEEP_GONE:
            del self._gone[next(iter(self._gone))]
        return json.dumps(self.to_json()) != before

    def _track(self, tracked: dict, open_: list[dict], ended: list[dict]) -> None:
        def same(m) -> bool:
            return m["title"] == tracked["title"] or bool(m["definition_id"]) and m["definition_id"] == tracked.get("contract_id")
        text, alike = tracked.get("objective"), [m for m in open_ if same(m)]
        if not alike:   # the game started again: its log does not list what was open before
            alike = [m for k, m in self._rows.items() if not k.startswith("telemetry:") and same(m)]
        self._sure = True
        if alike:       # several alike: as many objectives as the HUD says, then its words, else the first
            low, total = (text or "").lower(), tracked.get("total")
            for fits in (lambda m: len(m["legs"]) == total,
                         lambda m: any(w and w.lower() in low for s in m["legs"] for w in (s["text"], s["place"], s["goods"]))):
                alike = [m for m in alike if fits(m)] or alike
            key, self._sure = alike[0]["id"], len(alike) == 1
            if key in self._gone:       # cleared, but the game is tracking it: back with the next look
                del self._gone[key]
                self._rows[key] = {**next(m for m in alike if m["id"] == key), "took": True, "objective": None,
                                   "done": 0, "total": 0}
            for other in [k for k, r in self._rows.items() if k.startswith("telemetry:") and same(r)]:
                del self._rows[other]
        elif any(same(m) for m in ended):       # it just ended, the telemetry is late
            return
        else:
            key = f"telemetry:{tracked.get('contract_id') or tracked['title']}"
            self._gone.pop(key, None)
            if key not in self._rows:
                self._rows[key] = {"id": key, "title": tracked["title"], "giver": tracked.get("giver"),
                                   "definition_id": tracked.get("contract_id"), "accepted_at": None, "took": False,
                                   "legs": [], "parcels": [], "objective": None, "done": 0, "total": 0}
        self._tracked = key
        if (row := self._rows.get(key)) is not None:
            self._current.add(key)
            row["objective"] = text or row["objective"]
            row["done"] = max(row["done"], tracked.get("completed") or 0)
            row["total"] = max(row["total"], tracked.get("total") or 0)

    def _drop_twin(self, m: dict, here: set[str]) -> bool:
        """The same contract, kept from an earlier game under another id: `m` takes its place."""
        for key, row in self._rows.items():
            if key not in here and row["title"] == m["title"] and (
                    key.startswith("telemetry:") or _stops(row) == _stops(m)):
                del self._rows[key]
                return True
        return False

    def _forget(self, key: str) -> None:
        self._rows.pop(key, None)
        self._gone[key] = None

    def keep_only(self, ids: set[str]) -> bool:
        """The game lists these and no other: the rest is over, but for the tracked one. Not remembered as cleared, so
        one that shows up later is back. True when some went."""
        over = [k for k in self._rows if k not in ids and k != self._tracked]
        for key in over:
            del self._rows[key]
        self._seen = None
        return bool(over)

    def clear(self, mission_id: str | None) -> bool:
        """One mission, or with None all; never the tracked one. False when there was none."""
        keys = [k for k in self._rows if k != self._tracked and mission_id in (None, k)]
        for key in keys:
            self._forget(key)
        return bool(keys)

    def status(self) -> list[dict]:
        """Oldest first. `current`: this game session says so too. `shared`: the places of
        the tracked mission where this one has something to pick up, or to drop off."""
        row = self._rows.get(self._tracked)
        key = lambda place: _same_place(self.hubs.get(place, place))
        now = _places(row, key) if row is not None and self._sure else None
        return [{"id": r["id"], "title": r["title"], "giver": r["giver"], "accepted_at": r["accepted_at"],
                 "next": (r["objective"] if k == self._tracked else None) or _next(r), "done": r["done"], "total": r["total"],
                 "parcels": [] if k == self._tracked and not self._sure else r["parcels"],
                 "legs": [{k: s[k] for k in ("action", "place", "goods", "done")} for s in r["legs"] if s["action"]],
                 "shared": _shared(r, None if k == self._tracked else now, key),
                 "tracked": k == self._tracked, "current": k in self._current} for k, r in self._rows.items()]

    def contracts(self) -> dict[str, str | None]:
        """{mission id: its contract definition id}"""
        return {r["id"]: r["definition_id"] for r in self._rows.values()}

    def to_json(self) -> dict:
        return {"missions": list(self._rows.values()), "gone": list(self._gone)}

    def merge_json(self, data) -> None:
        if not isinstance(data, dict):
            return
        rows = data.get("missions") if isinstance(data.get("missions"), list) else []
        gone = data.get("gone") if isinstance(data.get("gone"), list) else []
        self._gone = dict.fromkeys([g for g in gone if isinstance(g, str)] + list(self._gone))
        saved = {r["id"]: r for r in map(_row, rows) if r is not None and r["id"] not in self._gone}
        self._rows = {**saved, **self._rows}
        self._seen = None


def _row(raw) -> dict | None:
    if not isinstance(raw, dict) or not all(isinstance(raw.get(k), str) and raw[k] for k in ("id", "title")):
        return None
    legs = raw.get("legs") if isinstance(raw.get("legs"), list) else []
    count = {k: raw[k] if type(raw.get(k)) is int and raw[k] >= 0 else 0 for k in ("done", "total")}
    text = {k: raw[k] if isinstance(raw.get(k), str) else None for k in _TEXT}
    parcels = raw.get("parcels") if isinstance(raw.get("parcels"), list) else []
    return {**text, **count, "took": raw.get("took") is True, "parcels": [
        {"name": p["name"], "count": p["count"], "picked": p.get("picked") is True, "dropped": p.get("dropped") is True,
         **{k: p[k] if isinstance(p.get(k), str) else None for k in ("from", "to")}}
        for p in parcels if isinstance(p, dict) and isinstance(p.get("name"), str) and type(p.get("count")) is int], "legs": [
        {"action": s.get("action"), "done": s.get("done") is True,
         **{k: s[k] if isinstance(s.get(k), str) else None for k in ("place", "goods", "text")}}
        for s in legs if isinstance(s, dict) and s.get("action") in ("pickup", "dropoff", None)]}


async def load_missions(book: MissionBook, path: Path | None) -> None:
    if path is not None:
        book.merge_json(await asyncio.to_thread(_read_json, path))


async def save_missions(book: MissionBook, path: Path | None) -> None:
    if path is not None:
        await asyncio.to_thread(_write, path, json.dumps(book.to_json(), indent=1))
