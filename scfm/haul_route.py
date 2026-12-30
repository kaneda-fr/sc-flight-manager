"""Distance-first planning for the currently tracked cargo objectives, within the hold.

What is aboard depends only on which objectives are done, so the search state stays
(done objectives, terminal). Design: cockpit plan, WP22.
"""
from __future__ import annotations

import asyncio
import contextlib
import heapq
import math
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import count
from typing import Protocol

import aiohttp


_STATION_LIMIT = 8
_OBJECTIVE_LIMIT = 18
_CACHE_SECONDS = 12 * 60 * 60
_REFERENCE_SPEED_M_S = 0.2 * 299_792_458
# UEX has no distance between a station and the place under it in the same orbit (Lorville / Everus Harbor):
# use a small distance and a short flight with margin, to be tuned with real flights.
SAME_ORBIT_GM = 0.05
SAME_ORBIT_SECONDS = 600
_LOCATION_TYPES = (
    ("id_space_station", "space_stations"), ("id_outpost", "outposts"),
    ("id_poi", "poi"), ("id_city", "cities"),
)
_PLACE_FIELDS = ("space_station_name", "outpost_name", "poi_name", "city_name")
_NAME_FIELDS = ("name", "nickname", "displayname", "fullname")


UEX_OFF = "UEX is off. Turn it on in the SC Flight Manager window."


def uex_enabled(snapshot: dict) -> bool:
    """The player's setting as published (scfm/uex_setting.py)."""
    return (snapshot.get("uex") or {}).get("enabled", True)


class RouteUnavailable(ValueError):
    """The available mission or distance data cannot support a complete plan."""


class OverCapacity(RouteUnavailable):
    """No order of the pickups and deliveries stays within the hold. `needed_scu` is the peak
    load of the best order without that limit."""

    def __init__(self, capacity_scu: float, needed_scu: float) -> None:
        super().__init__(f"No route fits the hold: needs {needed_scu:g} of {capacity_scu:g}.")
        self.capacity_scu, self.needed_scu = capacity_scu, needed_scu


class DistanceSource(Protocol):
    async def terminals(self) -> list[dict]: ...
    async def distance(self, origin: int, destination: int) -> float | None: ...
    async def locations(self, endpoint: str) -> list[dict]: ...


def _name(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold()) if isinstance(value, str) else ""


@dataclass(frozen=True)
class _Objective:
    place: str
    pickup: bool
    prerequisite: int = 0
    scu: float = 0                      # what it loads or unloads
    mission_id: str = ""
    color: int = 0
    approx: bool = False                # an amount the game has not given


def _amount(value: float) -> float:
    value = round(value, 3)
    return int(value) if value == int(value) else value


def _left(leg: dict) -> float | None:
    total = leg.get("scu_total")
    return None if total is None else _amount(max(total - (leg.get("scu_done") or 0), 0))


def _objectives(missions: dict) -> list[_Objective]:
    """One per pending leg. A delivery without a prerequisite is already aboard."""
    objectives = []
    contracts = [c for c in missions.get("active", []) if c["kind"] == "cargo"]
    for number, contract in enumerate(contracts):
        pending = [leg for leg in contract["legs"] if not leg["done"]]
        pickups = {}
        sources = [leg["id"] for leg in contract["legs"] if leg["action"] == "pickup"]
        only = sources[0] if len(sources) == 1 else None        # then every delivery comes from it
        for leg in sorted(pending, key=lambda leg: leg["action"] != "pickup"):
            place = leg.get("place")
            if not place or _name(place) == "unknown":
                raise RouteUnavailable("A cargo objective has an unknown station.")
            own = {"mission_id": contract["id"], "color": leg.get("color", number)}
            if leg["action"] == "pickup":
                loads = [_left(d) for d in pending
                         if d["action"] == "dropoff" and (d.get("from_pickup") or only) == leg["id"]]
                pickups[leg["id"]] = 1 << len(objectives)
                objectives.append(_Objective(
                    place, True, scu=_amount(sum(x or 0 for x in loads)),
                    approx=not loads or None in loads, **own))
            elif leg["action"] == "dropoff":
                source = leg.get("from_pickup") or only
                if (pickups and not source) or (
                    source and not any(p["id"] == source and p["action"] == "pickup" for p in contract["legs"])
                ):
                    raise RouteUnavailable("The pickup for a delivery is unknown.")
                left = _left(leg)
                objectives.append(_Objective(place, False, pickups.get(source, 0), scu=left or 0,
                                             approx=left is None, **own))
    if not objectives:
        raise RouteUnavailable("No pending cargo pickups or deliveries.")
    if len(objectives) > _OBJECTIVE_LIMIT:
        raise RouteUnavailable(f"Route planning supports up to {_OBJECTIVE_LIMIT} pending objectives.")
    return objectives


def _terminal_matches(terminals: list[dict]) -> dict[str, int]:
    by_name = defaultdict(list)
    for row in terminals:
        place = next((row[field] for field in _PLACE_FIELDS if row.get(field)), row.get("name"))
        site = (row.get("star_system_name"), row.get("orbit_name"), row.get("moon_name"), _name(place))
        record = (site, row.get("has_freight_elevator") != 1, row["id"])
        for field in (*_PLACE_FIELDS, *_NAME_FIELDS):
            key = _name(row.get(field))
            if key:
                by_name[key].append(record)
    return {key: min((non_cargo, identity) for _, non_cargo, identity in rows)[1]
            for key, rows in by_name.items() if len({site for site, _, _ in rows}) == 1}


def _location_key(terminal: dict) -> tuple[str, int] | None:
    for field, endpoint in _LOCATION_TYPES:
        identity = terminal.get(field)
        if type(identity) is int and identity > 0:
            return endpoint, identity
    return None


async def _location_services(source: DistanceSource, terminals: dict[int, dict],
                             visits: list[int]) -> dict[int, dict[str, bool | None]]:
    keys = {terminal: _location_key(terminals[terminal]) for terminal in visits}
    lookups = {key[0] for key in keys.values() if key is not None}
    catalogs = {}

    async def load(endpoint: str) -> None:
        catalogs[endpoint] = {
            row["id"]: row for row in await source.locations(endpoint)
            if row.get("is_available_live") == 1 and type(row.get("id")) is int
        }

    try:
        async with asyncio.timeout(3):
            async with asyncio.TaskGroup() as group:
                for endpoint in sorted(lookups):
                    group.create_task(load(endpoint))
    except TimeoutError:
        pass  # Keep the route and any service catalogs that responded.

    # UEX's terminal catalog can list cargo facilities omitted by the location catalog.
    cargo_flags = ("has_freight_elevator", "has_loading_dock")
    positives = defaultdict(set)
    for row in terminals.values():
        key = _location_key(row)
        if key is not None:
            positives[key].update(flag for flag in cargo_flags if row.get(flag) == 1)

    result = {}
    for terminal, key in keys.items():
        endpoint, identity = key or ("", 0)
        row = catalogs.get(endpoint, {}).get(identity, {})
        flight = (row.get("has_refuel"), row.get("has_repair"))
        freight, dock = (1 if flag in positives.get(key, ()) else row.get(flag) for flag in cargo_flags)
        result[terminal] = {
            "flight": True if 1 in flight else False if flight == (0, 0) else None,
            "hangar_cargo": False if freight == 0 else
                            True if freight == 1 and endpoint in ("space_stations", "cities") else None,
            "external_cargo": True if dock == 1 else False if dock == 0 else None,
        }
    return result


def _same_orbit(a: dict, b: dict) -> bool:
    return bool(a.get("star_system_name") and a.get("orbit_name")) and (
        a.get("star_system_name"), a.get("orbit_name")) == (b.get("star_system_name"), b.get("orbit_name"))


_GATEWAY = re.compile(r"(?P<to>.+) Gateway \((?P<system>.+)\)")


def _gates(terminals: list[dict]) -> dict[str, set[str]]:
    """The systems each system has an open gate to, from UEX's gateway stations: "Pyro Gateway (Nyx)"."""
    found = defaultdict(set)
    for row in terminals:
        if match := _GATEWAY.fullmatch(row.get("space_station_name") or ""):
            found[match["system"]].add(match["to"])
    return {system: {to for to in others if system in found.get(to, ())} for system, others in found.items()}


def _jumps(gates: dict[str, set[str]], origin: str | None, destination: str | None) -> list[dict]:
    """The jumps from one system to another, the fewest; none in the same system or without a known way."""
    if origin == destination:
        return []
    ways, seen = deque([(origin, [])]), {origin}
    while ways:
        system, way = ways.popleft()
        for to in sorted(gates.get(system, set()) - seen):
            path = [*way, {"gate": f"{to} Gateway", "exit": f"{system} Gateway", "system": to}]
            if to == destination:
                return path
            seen.add(to)
            ways.append((to, path))
    return []


def _flight_time(origin: dict, destination: dict, distance: float, here: bool,
                 live: dict | None) -> tuple[int | None, str]:
    if here:
        return 0, "here"
    eta = live.get("eta_seconds") if live else None
    if type(eta) in (float, int) and math.isfinite(eta) and eta >= 0:
        return math.ceil(eta), "live"
    start, end = origin.get("star_system_name"), destination.get("star_system_name")
    if not start or not end or start != end:
        return None, "unavailable"
    return max(1, math.ceil(distance * (1e9 / _REFERENCE_SPEED_M_S))), "reference"


def _aboard(objectives: list[tuple[int, _Objective]], mask: int) -> list[_Objective]:
    """The deliveries whose cargo is in the hold once the objectives in `mask` are done."""
    return [job for bit, job in objectives
            if not job.pickup and not mask & bit and (not job.prerequisite or mask & job.prerequisite)]


def _unload_order(stops: list[dict]) -> None:
    """Each stop's `load_by_contract`, the next cargo to come off first (the bar's left end)."""
    def next_unload(entry: dict, after: int) -> int:
        for index in range(after + 1, len(stops)):
            later = next((e["scu"] for e in stops[index]["load_by_contract"]
                          if e["mission_id"] == entry["mission_id"]), 0)
            if later < entry["scu"]:
                return index
        return len(stops)

    ranked = [sorted(stop["load_by_contract"], key=lambda e: next_unload(e, index))
              for index, stop in enumerate(stops)]
    for stop, entries in zip(stops, ranked, strict=True):
        stop["load_by_contract"] = entries


def _best_route(origin: int, places: dict[int, str], jobs: dict[int, list[tuple[int, _Objective]]],
                distances: dict[tuple[int, int], float], capacity: float | None) -> dict | None:
    """The shortest complete order that never holds more than `capacity`; None if there is none."""
    ordered = sorted((row for rows in jobs.values() for row in rows), key=lambda row: row[0])
    start_load = _amount(sum(job.scu for job in _aboard(ordered, 0)))
    if capacity is not None and start_load > capacity:
        return None

    def work_at(terminal: int, mask: int, load: float) -> tuple[int, float, int, int, float, float]:
        loads = deliveries = 0
        loaded, before = 0, None                # amount picked up; on board when loading starts
        # unload, then load what fits, then unload what was loaded for this same station
        for loading in (False, True, False):
            if loading:
                before = load
            for bit, job in jobs.get(terminal, []):
                if mask & bit or job.pickup is not loading:
                    continue
                if loading:
                    if capacity is not None and load + job.scu > capacity:
                        continue                # whole pickups only: it waits for room
                    loads += 1
                    load = _amount(load + job.scu)
                    loaded = _amount(loaded + job.scu)
                elif not job.prerequisite or mask & job.prerequisite:
                    deliveries += 1
                    load = _amount(load - job.scu)
                else:
                    continue
                mask |= bit
        return mask, load, loads, deliveries, loaded, before

    start, load, *_ = work_at(origin, 0, start_load)
    goal = (1 << len(ordered)) - 1
    sequence = count()
    queue = [(0.0, next(sequence), start, load, origin, (origin,))]
    cheapest = {(start, origin): 0.0}
    while queue:
        distance, _, mask, load, terminal, path = heapq.heappop(queue)
        if distance != cheapest[mask, terminal]:
            continue
        if mask == goal:
            mask, load, peak = 0, start_load, start_load
            stops = []
            for visit in path:
                mask, load, loads, deliveries, loaded, before = work_at(visit, mask, load)
                if loads or deliveries:
                    peak = max(peak, load)
                    by_contract: dict[str, dict] = {}
                    for job in _aboard(ordered, mask):
                        entry = by_contract.setdefault(
                            job.mission_id, {"mission_id": job.mission_id, "color": job.color, "scu": 0})
                        entry["scu"] = _amount(entry["scu"] + job.scu)
                    stops.append({"terminal": visit, "place": places[visit],
                                  "pickups": loads, "deliveries": deliveries, "load_after_scu": load,
                                  "load_scu": loaded,
                                  "free_before_load_scu": (None if capacity is None
                                                           else _amount(capacity - before)),
                                  "load_by_contract": [e for e in by_contract.values() if e["scu"]]})
            _unload_order(stops)
            return {"distance_gm": round(distance, 3), "start_load_scu": start_load,
                    "peak_scu": peak, "stops": stops}
        for target in jobs:
            completed, carried, *_ = work_at(target, mask, load)
            if target == terminal or completed == mask:
                continue
            total = distance + distances[terminal, target]
            if total < cheapest.get((completed, target), math.inf):
                cheapest[completed, target] = total
                heapq.heappush(queue, (total, next(sequence), completed, carried, target, (*path, target)))
    return None


def _commodity_terminals(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row.get("is_available_live") == 1
            and row.get("type") == "commodity" and type(row.get("id")) is int]


def _current_hierarchy(snapshot: dict) -> list:
    """Where the player is, outermost first; empty without live telemetry."""
    cockpit = snapshot.get("cockpit") or {}
    if snapshot.get("link") != "live" or cockpit.get("status") != "live":
        return []
    return (cockpit.get("values") or {}).get("location_hierarchy") or []


async def location_services(snapshot: dict, source: DistanceSource) -> dict | None:
    """Services of the station the player is at (the deepest known place), or None when
    not at one. RouteUnavailable when UEX cannot be read."""
    hierarchy = _current_hierarchy(snapshot)
    if not hierarchy:
        return None
    catalog = _commodity_terminals(await source.terminals())
    matches = _terminal_matches(catalog)
    place = next((place for place in reversed(hierarchy) if _name(place) in matches), None)
    if place is None:
        return None
    terminals = {row["id"]: row for row in catalog}
    terminal = matches[_name(place)]
    key = _location_key(terminals[terminal])
    if key is not None and not await source.locations(key[0]):
        raise RouteUnavailable("The UEX service catalog is unavailable.")
    services = await _location_services(source, terminals, [terminal])
    return {"place": place, **services[terminal]}


async def plan_haul_route(snapshot: dict, source: DistanceSource,
                          trail: tuple[str, ...] | list[str] = ()) -> dict:
    """`trail` is where the player has been, latest last: away from any station (deep space,
    quantum travel) the route starts from the last one seen."""
    missions = snapshot.get("missions") or {}
    hierarchy = _current_hierarchy(snapshot)
    if not hierarchy and not trail:
        raise RouteUnavailable("Start from a known current location.")
    if missions.get("status") != "ok":
        raise RouteUnavailable("Cargo contracts are unavailable.")
    objectives = _objectives(missions)
    catalog = _commodity_terminals(await source.terminals())
    matches = _terminal_matches(catalog)
    system = _name(re.sub(r"\s+system$", "", hierarchy[0], flags=re.I)) if hierarchy else ""

    def station(names) -> int | None:
        """A gateway has its system in UEX's name: "Pyro Gateway (Nyx)"."""
        keys = (key for place in reversed(names) for key in (_name(place), _name(place) + system))
        return next((matches[key] for key in keys if key in matches), None)

    origin = station(hierarchy)
    departed = origin is None
    if departed:
        origin = station(trail)
    if origin is None:
        raise RouteUnavailable("No terminal match for the current location.")

    jobs = defaultdict(list)
    places = {}
    for index, objective in enumerate(objectives):
        destination = matches.get(_name(objective.place))
        if destination is None:
            raise RouteUnavailable(f"No terminal match for {objective.place}.")
        places.setdefault(destination, objective.place)
        jobs[destination].append((1 << index, objective))
    if len(jobs) > _STATION_LIMIT:
        raise RouteUnavailable(f"Route planning supports up to {_STATION_LIMIT} distinct cargo stations.")

    pairs = [(place, target) for place in dict.fromkeys((origin, *jobs))
             for target in jobs if place != target]
    estimates = await asyncio.gather(*(source.distance(*pair) for pair in pairs))
    rows = {row["id"]: row for row in catalog}
    estimated = set()
    for i, (pair, value) in enumerate(zip(pairs, estimates, strict=True)):
        if value is None and _same_orbit(rows.get(pair[0], {}), rows.get(pair[1], {})):
            estimates[i] = SAME_ORBIT_GM
            estimated.add(pair)
    if any(value is None for value in estimates):
        raise RouteUnavailable("Distance estimates are missing for some stations.")
    distances = dict(zip(pairs, estimates, strict=True))
    capacity = (missions.get("capacity") or {}).get("capacity_scu")
    route = await asyncio.to_thread(_best_route, origin, places, jobs, distances, capacity)
    if route is None and capacity is not None:
        unlimited = await asyncio.to_thread(_best_route, origin, places, jobs, distances, None)
        if unlimited is not None:
            raise OverCapacity(capacity, unlimited["peak_scu"])
    if route is None:
        raise RouteUnavailable("No complete pickup and delivery order was found.")
    route.update(capacity_scu=capacity, approx=any(job.approx for job in objectives))
    terminals = {row["id"]: row for row in catalog}
    stops = route["stops"]
    services = await _location_services(source, terminals, [stop["terminal"] for stop in stops])
    quantum = snapshot.get("quantum") or {}
    live_target = (matches.get(_name(quantum.get("destination")))
                   if quantum.get("status") == "live" and quantum.get("state") == "TRAVELING" else None)
    gates, previous = _gates(catalog), origin
    for stop in stops:
        terminal = stop.pop("terminal")
        here = previous == terminal
        distance = 0 if here else distances[previous, terminal]
        flight_time, estimate_source = _flight_time(
            terminals[previous], terminals[terminal], distance, here,
            quantum if terminal == live_target else None,
        )
        if not here and (previous, terminal) in estimated and estimate_source != "live":
            flight_time, estimate_source = SAME_ORBIT_SECONDS, "estimate"
        if here and departed:
            flight_time, estimate_source = None, "unavailable"      # not "here" any more
        stop.update(leg_distance_gm=round(distance, 3), flight_time_seconds=flight_time,
                    flight_time_source=estimate_source, services=services[terminal],
                    jumps=_jumps(gates, terminals[previous].get("star_system_name"),
                                 terminals[terminal].get("star_system_name")))
        if not here:
            live_target = None
        previous = terminal
    return route


class UexDistances:
    """Public terminal, location and distance data cached in memory."""

    def __init__(self) -> None:
        self.enabled = True             # off: every lookup is refused, cached or not
        self.read_prices = None         # the price reader, laid over UEX's prices (trade/prices.py)
        self._catalog: tuple[float, list[dict]] = (0, [])
        self._locations: dict[str, tuple[float, list[dict]]] = {}
        self._distances: dict[tuple[int, int], tuple[float, float]] = {}
        self._tables: dict[str, tuple[float, list[dict]]] = {}
        self._requests: deque[float] = deque()
        self._slots = asyncio.Semaphore(6)
        self._plan_lock = asyncio.Lock()
        self._paused_until = 0.0

    def check(self) -> None:
        if not self.enabled:
            raise RouteUnavailable(UEX_OFF)

    async def _get(self, session: aiohttp.ClientSession, endpoint: str,
                   query: dict[str, int] | None = None):
        async with self._slots:
            self.check()                # here too: it may have waited for its turn
            return await self._request(session, endpoint, query)

    async def _request(self, session: aiohttp.ClientSession, endpoint: str,
                       query: dict[str, int] | None = None):
        """The only place that contacts UEX."""
        now = time.monotonic()
        while self._requests and self._requests[0] <= now - 60:
            self._requests.popleft()
        if len(self._requests) >= 100 or now < self._paused_until:
            return None
        self._requests.append(now)
        try:
            async with session.get(f"https://api.uexcorp.uk/2.0/{endpoint}", params=query,
                                   allow_redirects=False) as response:
                if response.status == 429:
                    self._paused_until = time.monotonic() + 60
                if response.status != 200:
                    return None
                result = await response.json()
                if isinstance(result, dict) and result.get("status") == "requests_limit_reached":
                    self._paused_until = time.monotonic() + 60
                return result.get("data") if isinstance(result, dict) and result.get("status") == "ok" else None
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return None

    @contextlib.asynccontextmanager
    async def session(self, timeout: float = 6):
        """A lookup session for another caller, under the same caches and rate limit."""
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
            yield _UexSession(self, session)

    async def location_services(self, snapshot: dict) -> dict | None:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6)) as session:
            return await location_services(snapshot, _UexSession(self, session))

    async def plan(self, snapshot: dict, trail: tuple[str, ...] = ()) -> dict:
        async with self._plan_lock:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6)) as session:
                source = _UexSession(self, session)
                try:
                    async with asyncio.timeout(29):
                        return await plan_haul_route(snapshot, source, trail)
                except TimeoutError:
                    raise RouteUnavailable("The distance service did not respond in time.") from None


class _UexSession:
    def __init__(self, provider: UexDistances, session: aiohttp.ClientSession) -> None:
        self.provider, self.session = provider, session

    @property
    def read_prices(self):
        return self.provider.read_prices

    async def terminals(self) -> list[dict]:
        self.provider.check()
        now = time.monotonic()
        expires, catalog = self.provider._catalog
        if now < expires:
            return catalog
        result = await self.provider._get(self.session, "terminals")
        if not isinstance(result, list) or not result or not all(isinstance(row, dict) for row in result):
            raise RouteUnavailable("The UEX terminal catalog is unavailable. Try again shortly.")
        self.provider._catalog = (now + _CACHE_SECONDS, result)
        return result

    async def locations(self, endpoint: str) -> list[dict]:
        self.provider.check()
        now = time.monotonic()
        cached = self.provider._locations.get(endpoint)
        if cached and now < cached[0]:
            return cached[1]
        result = await self.provider._get(self.session, endpoint)
        if not isinstance(result, list) or not all(isinstance(row, dict) for row in result):
            return []
        self.provider._locations[endpoint] = (now + _CACHE_SECONDS, result)
        return result

    async def table(self, endpoint: str, seconds: float) -> list[dict]:
        """A whole UEX list, cached for `seconds`; RouteUnavailable when it cannot be read."""
        self.provider.check()
        now = time.monotonic()
        cached = self.provider._tables.get(endpoint)
        if cached and now < cached[0]:
            return cached[1]
        result = await self.provider._get(self.session, endpoint)
        if not isinstance(result, list) or not result or not all(isinstance(row, dict) for row in result):
            raise RouteUnavailable("The UEX price data is unavailable. Try again shortly.")
        self.provider._tables[endpoint] = (now + seconds, result)
        return result

    async def distance(self, origin: int, destination: int) -> float | None:
        self.provider.check()
        now = time.monotonic()
        key = (origin, destination)
        cached = self.provider._distances.get(key)
        if cached and now < cached[0]:
            return cached[1]
        result = await self.provider._get(self.session, "terminals_distances",
                                          {"id_terminal_origin": origin, "id_terminal_destination": destination})
        try:
            distance = float(result["distance"])
        except (KeyError, TypeError, ValueError):
            return None
        if not math.isfinite(distance) or distance < 0:
            return None
        if len(self.provider._distances) >= 2048:
            self.provider._distances.pop(next(iter(self.provider._distances)))
        self.provider._distances[key] = (now + _CACHE_SECONDS, distance)
        return distance
