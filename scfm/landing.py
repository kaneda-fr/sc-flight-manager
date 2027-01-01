"""Approach speed and PULL UP over the ground (WP38). Advice only: nothing is pressed.

Pure: the caller passes the frames and a monotonic clock. Two kinds of approach, never both:
- ground, near a planet, in two phases. The descent, from high above: total speed against the altitude over
  the pad, when a landing there taught its altitude, else over the sea. The final, once the radar altitude
  reads 2 km: radar altitude and vertical speed. Nothing about the terrain ahead, nor the way to the pad.
  Where the game sends no altitude (Hurston), the density of the air tells the height over the pad (scfm/air.py);
- station, in space: no altitude and no position. The distance left is the game's when it gives one for
  this place, else an estimate: the way flown on earlier visits, from the end of the quantum travel or from
  the edge of the armistice zone to the pad, less what was flown since. On a first visit, the usual way from
  the end of a jump. Without any, only the distance the ship needs to stop.

The braking a ship can do is measured on the player's own descents, smoothed per ship class and
saved in `<cache>/landing.json`. It starts low, and one descent is never trusted alone: cargo and
gravity change it. All constants are placeholders to tune on recordings of real descents.
"""
from __future__ import annotations

import asyncio
import json
import math
from collections import deque
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from scfm import air
from scfm.cargo import _read_json, _write
from scfm.state.tri import UNSUPPORTED, Known

DEFAULT_BRAKE = 6.0             # m/s2 net along the descent, before anything is learned
MIN_BRAKE, MAX_BRAKE = 1.0, 60.0    # assumed plausible band
ALPHA_UP, ALPHA_DOWN = 0.5, 0.1     # a gentle descent says little about what the ship can do
MARGIN = 0.7                    # share of the braking the target speed counts on
REACTION_S, WARNING_S = 2.0, 1.0    # before the braking starts: for the target, for PULL UP
MIN_TARGET = 2.0                # m/s: the last metres
CEILING_M, LEAVE_M = 2000.0, 2200.0
APPROACH_S = 30.0               # with the gear up, an approach is a ground this near at this rate
MIN_DESCENT = 3.0               # m/s; slower is no approach, and no alarm
TOUCHDOWN = 6.0                 # m/s: with the gear down, no alarm below
CLIMB, CLIMB_S = 3.0, 3.0       # m/s for so long: a go-around
GLITCH_S = 0.5                  # a jump of the radar altitude must last this long to count
GAP_S = 1.0                     # a longer silence between two frames starts over
WINDOW_S = 1.0                  # braking is measured over this long
TREND_S, TREND_LEAST = 2.0, 0.2     # the path ahead: how the speed changed over this long; m/s2, less is steady
FRESH_S, FRESH_LEAST = 0.6, 3.0  # the last moments decide alone when they differ by more than this, m/s2
ALARM_ON_S, ALARM_KEEP_S = 0.2, 1.0
LEARN_DROP, LEARN_FLOOR_M = 10.0, 5.0   # m/s lost in one window; not in the last metres (touchdown)
LOOK_AHEAD, LOOK_LEAST_M = 0.25, 10.0   # SLOW, ON PATH, FAST: said of the path ahead, once this share of the way
                                        # is flown; in the last metres, of the speed now
CURVE_M = (0, 5, 10, 20, 35, 50, 75, 100, 150, 200, 300, 400, 500, 700, 900, 1200, 1600, 2000)


DESCENT_TOP_M, DESCENT_END_M = 40_000.0, 1000.0     # a quantum travel to a planet is said to end near 30 km
DESCENT_MIN, DESCENT_S = 10.0, 600.0    # a descent sinks at least so fast, and is down within so long
SINK_S, LEVEL_S = 1.0, 20.0             # it starts after so long, and ends after so long without sinking
PAD_ALPHA = 0.5                 # pads of one place differ in height
DESCENT_SINK = math.sin(math.radians(45))   # the way down aimed at: the descent rate as a share of the speed
DESCENT_CURVE_M = (0, 250, 500, 1000, 1500, 2000, 3000, 4000, 5000, 7500, 10_000, 15_000, 20_000, 30_000, 40_000,
                   50_000)

PLANET_M = 20_000.0             # above sea level; higher, or without an altitude, is space
STATION_MAX_BRAKE = 150.0       # all thrusters against the speed, without gravity
NEAR_STOP_M = 150.0             # with something near (PROX), a longer stop is too fast


LEAST_WAY_M, MOST_WAY_M = 200.0, 200_000.0      # a plausible way from the mark to the pad
WAY_ALPHA = 0.5
FIRST_WAY_M = 23_000.0          # a place never landed at: 22.9 to 25.3 km in 9 of 12 arrivals, never less, 72 at most
ARRIVED_M = 50_000.0            # a jump that ends farther from its target was given up; real ends: 8 km at most
OUTSIDE_M = 3000.0              # after a take-off the zone is entered from outside only once this far flown
WAY_END = 0.08                  # the last part of an estimated way is worth nothing
STATION_CURVE_M = (0, 10, 25, 50, 100, 200, 350, 500, 750, 1000, 1500, 2000, 3500, 5000, 7500, 10_000, 15_000,
                   20_000, 35_000, 50_000, 75_000, 100_000, 200_000)


def _speed(height: float, brake: float, delay: float) -> float:
    """The descent rate that `brake` stops within `height`, after `delay` seconds without braking."""
    return brake * (math.sqrt(delay * delay + 2 * max(0.0, height) / brake) - delay)


def target_speed(height: float, brake: float) -> float:
    return max(MIN_TARGET, _speed(height, MARGIN * brake, REACTION_S))


def safe_speed(height: float, brake: float) -> float:
    """Faster than this, the ship no longer stops above the ground."""
    return max(MIN_DESCENT, _speed(height, brake, WARNING_S))


def _path(speed: float, target: float, line: bool = False) -> str:
    """Where the ship is against the corridor, 60 % of the target speed and up; with `line`, against the target itself."""
    if speed > 1.05 * target + 0.5:
        return "fast"
    least = 0.95 * target - 0.5 if line else 0.6 * target
    return "slow" if target > 5 and speed < least else "on"


def _grade(speed: float, target: float, limit: float, line: bool = False) -> str:
    """The same, with "over" once past what the ship can still stop from."""
    path = _path(speed, target, line)
    return "over" if path == "fast" and speed > limit else path


def _curve(heights, brake: float) -> list[list[float]]:
    return [[h, round(target_speed(h, brake), 1), round(safe_speed(h, brake), 1)] for h in heights]


def _ease(speed: float, brake: float) -> float:
    """The share of the full braking the target curve asks for at this speed: it eases off near the ground,
    because the curve keeps REACTION_S in hand."""
    return speed / (speed + MARGIN * brake * REACTION_S)


def _run(speed: float, rate: float, brake: float, share: float):
    """(metres to a standstill, speed after so many metres) if the ship goes on as now.

    `rate` is how the speed changes now, m/s2; a braking eases off as the ship slows, as on the target curve, so
    that a ship flying the curve stays on it. `share` is the part of the speed that uses up the metres.
    """
    if rate >= 0:
        return math.inf, lambda way: math.sqrt(speed * speed + 2 * rate * way / share)
    ease = MARGIN * brake * REACTION_S
    full = -rate / _ease(speed, brake) / share
    return ((speed + ease) ** 2 - ease * ease) / (2 * full), \
        lambda way: max(0.0, math.sqrt(max(0.0, (speed + ease) ** 2 - 2 * full * way)) - ease)


def _ahead(left: float, speed: float, rate: float, brake: float, share: float = 1.0,
           steps: int = 24) -> list[list[float]]:
    """Where the ship goes if nothing changes: [metres left, speed], to the ground or to a standstill."""
    if left <= 0 or speed <= 0 or share <= 0:
        return []
    stop, after = _run(speed, rate, brake, share)
    last = (MIN_TARGET + 2 * MARGIN * brake * REACTION_S) * MIN_TARGET / (2 * MARGIN * brake)   # flown at MIN_TARGET
    lands = left - stop <= last
    way = left if lands else stop
    out = []
    for i in range(steps + 1):
        height, then = max(0.0, left - way * i / steps), after(way * i / steps)
        out.append([round(height, 1), round(max(then, min(speed, MIN_TARGET)) if lands else then, 1)])
    return out


def _later(left: float, speed: float, rate: float, brake: float, share: float = 1.0) -> tuple[float, float]:
    """(metres left, speed) a little further on that path: what the words are said of."""
    if left <= LOOK_LEAST_M or speed <= 0 or share <= 0:
        return left, speed
    way = LOOK_AHEAD * left
    return left - way, _run(speed, rate, brake, share)[1](way)


def _value(tri):
    return tri.value if isinstance(tri, Known) else None


class _Brakes:
    """What each ship class was measured to do."""
    def __init__(self, most: float, fixed: bool = False) -> None:
        self._most, self._fixed = most, fixed
        self._known: dict[str, tuple[float, int]] = {}      # ship class -> (m/s2, samples)

    def get(self, ship: str | None) -> tuple[float, int]:
        return self._known.get(ship, (DEFAULT_BRAKE, 0))

    def learn(self, ship: str | None, best: float) -> bool:
        if self._fixed or ship is None or not MIN_BRAKE <= best <= self._most:
            return False
        brake, samples = self.get(ship)
        if best < brake and samples == 0:
            return False                    # nothing learned yet: gentle braking proves nothing
        alpha = ALPHA_UP if best > brake else ALPHA_DOWN
        self._known[ship] = (brake + alpha * (best - brake), samples + 1)
        return True

    def to_json(self) -> dict:
        return {name: {"brake_ms2": brake, "samples": samples}
                for name, (brake, samples) in self._known.items()}

    def merge_json(self, ships) -> None:
        if self._fixed:
            return
        for name, raw in (ships.items() if isinstance(ships, dict) else ()):
            if not isinstance(raw, dict):
                continue
            brake, samples = raw.get("brake_ms2"), raw.get("samples")
            if isinstance(brake, float) and math.isfinite(brake) and MIN_BRAKE <= brake <= self._most \
                    and type(samples) is int and samples > 0:
                self._known.setdefault(name, (brake, samples))


class _Meter:
    """Braking over the last second, and the best of this approach."""
    def __init__(self, most: float) -> None:
        self._most = most
        self.reset()

    def reset(self) -> None:
        self._window: deque[tuple[float, float]] = deque()      # (time, speed)
        self.best = 0.0

    def feed(self, speed: float, now: float, *, counts: bool) -> float:
        window = self._window
        if window and abs(window[-1][1] - speed) > self._most * max(now - window[-1][0], 0.02) + 1:
            window.clear()                  # no ship does that: a glitch, or the ground
        window.append((now, speed))
        while now - window[0][0] > WINDOW_S + 1e-6:
            window.popleft()
        span, lost = now - window[0][0], window[0][1] - speed
        if span < WINDOW_S / 2:
            return 0.0
        braking = lost / span
        if counts and span >= 0.8 * WINDOW_S and lost >= min(LEARN_DROP, window[0][1] / 2) \
                and lost >= 2 and speed >= 0:
            self.best = max(self.best, braking)
        return braking


def _slope(samples) -> float:
    t0, v0 = (sum(x) / len(samples) for x in zip(*samples))
    spread = sum((t - t0) ** 2 for t, _ in samples)
    return sum((t - t0) * (v - v0) for t, v in samples) / spread if spread else 0.0


class _Trend:
    """How a speed changes now, m/s2, from its last seconds. Too small to tell is no change."""
    def __init__(self) -> None:
        self._window: deque[tuple[float, float]] = deque()      # (time, speed)

    def reset(self) -> None:
        self._window.clear()

    def feed(self, speed: float, now: float, brake: float) -> float:
        window = self._window
        window.append((now, speed))
        while now - window[0][0] > TREND_S + 1e-6:
            window.popleft()
        # the shortest end of the window that is long enough to tell, however unevenly the frames come
        start = next((i for i in range(len(window) - 3, -1, -1) if now - window[i][0] >= FRESH_S - 1e-6), 0)
        if start:
            fresh = list(window)[start:]
            whole = _slope(window)
            if abs(_slope(fresh) - whole) > max(FRESH_LEAST, abs(whole) / 2):
                window.clear()                  # the pilot changed the braking: what came before says nothing
                window.extend(fresh)
        if now - window[0][0] < TREND_S / 4:
            return 0.0
        rate = _slope(window)
        if abs(rate) < TREND_LEAST:
            return 0.0
        mean = sum(v for _, v in window) / len(window)
        if rate < 0 < speed and mean > 0:       # the slope is that of the middle of the window
            rate *= _ease(speed, brake) / _ease(mean, brake)
        return rate


class _Station:
    """The approach of a station: armistice zone entered from outside, or gear lowered in flight."""
    def __init__(self, fixed_brakes: bool = False) -> None:
        self.brakes = _Brakes(STATION_MAX_BRAKE, fixed_brakes)
        self.ways: dict[str, dict[str, float]] = {}         # place -> {mark: metres to the pad}
        self._meter = _Meter(STATION_MAX_BRAKE)
        self._trend = _Trend()
        self.is_planet: Callable[[str], bool] = lambda name: False
        self.landed()

    def landed(self) -> None:
        self._since_pad: float | None = None                # metres flown since a take-off that was seen
        self._came_from_outside = self._gear_was_up = False
        self._flown: dict[str, float] = {}                  # mark -> metres since
        self._in_zone: bool | None = None
        self._at: float | None = None
        self._bound_for: str | None = None                  # quantum destination
        self._jump_left: float | None = None                # what the game said was left, as the jump ended
        self._place: str | None = None
        self._trend.reset()
        self.pause()

    def pause(self) -> None:
        """No approach now; what says that the ship is arriving, not leaving, is kept."""
        self._meter.reset()
        self._active = False

    def took_off(self) -> None:
        """On a pad: what comes next is a way out."""
        self._since_pad = 0.0

    def traveling(self, state) -> None:
        """In quantum travel: where it ends is a mark."""
        self._came_from_outside = True
        self._bound_for = _value(state.quantum_destination)
        self._jump_left = _value(state.quantum_remaining_distance_m)
        self._flown = {"quantum": 0.0}

    def _follow(self, view, speed: float | None, zone: bool | None, now: float) -> None:
        """Count the way since each mark."""
        if speed is not None and self._at is not None:
            way_on = speed * (now - self._at)
            self._flown = {mark: way + way_on for mark, way in self._flown.items()}
            if self._since_pad is not None:
                self._since_pad += way_on
        self._at = now
        # a hangar lies outside the zone that surrounds it (Baijini Point, Lorville): leaving it enters the zone
        outside = self._since_pad is None or self._since_pad >= OUTSIDE_M
        if zone is False and outside:
            self._came_from_outside = True
        if zone is True and self._in_zone is False and outside:
            self._flown["zone"] = 0.0
        self._in_zone = zone if zone is not None else self._in_zone
        places = _value(view.location_hierarchy)
        self._place = places[-1] if places else self._place

    def _distance(self, state) -> tuple[float | None, bool]:
        """(metres to the pad, estimated)."""
        given = _value(state.quantum_remaining_distance_m)
        if given and self._place and _value(state.quantum_destination) == self._place:
            return given, False
        for mark in ("zone", "quantum"):                    # the nearer mark is the better one
            for place in (self._place, self._bound_for):
                way = self.ways.get(place, {}).get(mark)
                if way is not None and mark in self._flown:
                    left = way - self._flown[mark]
                    return (left if left > WAY_END * way else None), True
        if self._first_visit():
            left = FIRST_WAY_M - self._flown["quantum"]
            return (left if left > WAY_END * FIRST_WAY_M else None), True
        return None, True

    def _first_visit(self) -> bool:
        """Out of a jump that reached a place to land at. A gateway is a way through first."""
        name = self._bound_for
        return "quantum" in self._flown and self._jump_left is not None and self._jump_left <= ARRIVED_M \
            and name is not None and not name.endswith(" Gateway") and not self.is_planet(name)

    def observe(self, state, view, ship: str | None, now: float) -> tuple[dict | None, bool]:
        speed, zone, gear = _value(view.speed), _value(view.armistice_zone), _value(state.gear)
        self._gear_was_up |= gear == "RETRACTED"
        self._follow(view, speed, zone, now)
        distance, estimated = self._distance(state) if speed is not None else (None, True)
        brake, samples = self.brakes.get(ship)
        rate = self._trend.feed(speed, now, brake) if speed is not None else self._trend.reset()
        lowered = self._gear_was_up and gear in ("DEPLOYED", "DEPLOYING")
        if speed is None or not (
                lowered or zone is True and self._came_from_outside
                or distance is not None and "quantum" in self._flown):
            learned = self.learn(ship)
            self.pause()
            return None, learned
        self._active = True
        self._meter.feed(speed, now, counts=True)
        stop = speed * WARNING_S + speed * speed / (2 * brake)
        near = str(_value(state.prox)).startswith(("MINOR", "MAJOR"))
        warn = "fast" if near and stop > NEAR_STOP_M else None
        out = {"active": True, "mode": "station", "speed_ms": round(speed, 1), "stop_m": round(stop),
               "now": warn, "path": warn, "pull_up": False, "gear": gear,
               "descents": samples}
        if distance is not None:
            target = target_speed(distance, brake)
            then, flown = _later(distance, speed, rate, brake)
            out.update(distance_m=round(distance), estimated=estimated, target_ms=round(target, 1),
                       path=out["path"] or _path(flown, target_speed(then, brake), line=True),
                       now=_grade(speed, target, safe_speed(distance, brake)), curve=_curve(STATION_CURVE_M, brake),
                       ahead=_ahead(round(distance), speed, rate, brake))
        return out, False

    def learn(self, ship: str | None) -> bool:
        best, self._meter.best = self._meter.best, 0.0
        return self._active and self.brakes.learn(ship, best)

    def learn_way(self) -> bool:
        """The ship has just landed: the way flown since each mark is this station's."""
        if not self._active or not self._place:
            return False
        ways = {mark: way for mark, way in self._flown.items() if LEAST_WAY_M <= way <= MOST_WAY_M}
        known = self.ways.setdefault(self._place, {}) if ways else {}
        for mark, way in ways.items():
            known[mark] = known.get(mark, way) + WAY_ALPHA * (way - known.get(mark, way))
        return bool(ways)

    def merge_ways(self, data) -> None:
        for place, ways in (data.items() if isinstance(data, dict) else ()):
            for mark, way in (ways.items() if isinstance(ways, dict) else ()):
                if mark in ("quantum", "zone") and isinstance(way, float) and LEAST_WAY_M <= way <= MOST_WAY_M:
                    self.ways.setdefault(place, {}).setdefault(mark, way)


class _Descent:
    """From high above a planet until the radar altitude takes over: total speed against altitude."""
    def __init__(self) -> None:
        self.pads: dict[str, float] = {}                    # place -> altitude of its pads above sea level
        self.bound_for: str | None = None                   # last quantum destination
        self._trend = _Trend()
        self.reset()

    def reset(self) -> None:
        self.active = False
        self._trend.reset()
        self._sinking_since: float | None = None
        self._level_since: float | None = None

    def _pad(self, view) -> float | None:
        places = (self.bound_for, *reversed(_value(view.location_hierarchy) or ()))
        return next((self.pads[p] for p in places if p in self.pads), None)

    def observe(self, state, view, brake: float, samples: int, now: float, over_pad: bool = False) -> dict | None:
        """`over_pad`: the altitude is already counted from the pads."""
        speed, climb, altitude = _value(view.speed), _value(view.vertical_speed), _value(view.altitude)
        if speed is None or climb is None or altitude is None:
            self.reset()
            return None
        pad, sink, rate = 0.0 if over_pad else self._pad(view), -climb, self._trend.feed(speed, now, brake)
        height = altitude - (pad or 0.0)
        sinking = sink >= DESCENT_MIN and height <= DESCENT_S * sink
        self._sinking_since = (now if self._sinking_since is None else self._sinking_since) if sinking else None
        self._level_since = None if sink > MIN_DESCENT else now if self._level_since is None else self._level_since
        if self.active:
            level = 0.0 if self._level_since is None else now - self._level_since
            self.active = level < (CLIMB_S if sink < -CLIMB else LEVEL_S)
        else:
            self.active = sinking and now - self._sinking_since >= SINK_S - 1e-6 and height >= CEILING_M
        self.active = self.active and DESCENT_END_M <= height <= DESCENT_TOP_M
        if not self.active:
            return None
        target, limit = target_speed(height, brake), safe_speed(height, brake)
        share = min(1.0, sink / max(speed, 0.1))
        then, flown = _later(height, speed, rate, brake, share)
        goal, most = target_speed(then, brake), safe_speed(then, brake)
        return {"active": True, "mode": "ground", "phase": "descent", "height_m": round(height),
                "above_pad": pad is not None, "speed_ms": round(speed, 1), "descent_ms": round(sink, 1),
                "angle_deg": round(math.degrees(math.asin(max(-1.0, min(1.0, sink / max(speed, 0.1)))))),
                "target_ms": round(target, 1), "now": _grade(speed, target, limit),
                "path": _grade(flown, goal, most, line=True),
                "sink_target_ms": round(target * DESCENT_SINK, 1),
                "sink_now": _grade(sink, target * DESCENT_SINK, limit * DESCENT_SINK),
                "sink_path": _grade(flown * share, goal * DESCENT_SINK, most * DESCENT_SINK, line=True), "pull_up": False,
                "gear": _value(state.gear), "descents": samples, "curve": _curve(DESCENT_CURVE_M, brake),
                "ahead": _ahead(round(height), speed, rate, brake, share)}

    def learn_pad(self, view) -> bool:
        """Just landed. Only in an armistice zone: elsewhere the place may be the whole planet."""
        places, altitude = _value(view.location_hierarchy), _value(view.altitude)
        if not places or altitude is None or abs(altitude) > PLANET_M or _value(view.armistice_zone) is not True:
            return False
        known = self.pads.get(places[-1], altitude)
        self.pads[places[-1]] = known + PAD_ALPHA * (altitude - known)
        return True

    def merge_pads(self, data) -> None:
        for place, altitude in (data.items() if isinstance(data, dict) else ()):
            if isinstance(altitude, float) and abs(altitude) <= PLANET_M:
                self.pads.setdefault(place, altitude)


class LandingGuide:
    def __init__(self, fixed_brakes: bool = False) -> None:
        """`fixed_brakes`: the default braking for good, for a mock pilot who flies by it."""
        self._descent = _Descent()
        self._brakes = _Brakes(MAX_BRAKE, fixed_brakes)
        self._meter = _Meter(MAX_BRAKE)
        self._trend = _Trend()
        self._station = _Station(fixed_brakes)
        self._ship: str | None = None
        self.abandon()

    @property
    def is_planet(self) -> Callable[[str], bool]:
        """Says of a jump's target that it is a planet or a moon, not a place to land at."""
        return self._station.is_planet

    @is_planet.setter
    def is_planet(self, ask: Callable[[str], bool]) -> None:
        self._station.is_planet = ask

    def abandon(self) -> None:
        """The telemetry was interrupted: forget the approach, keep what was learned."""
        self._station.landed()
        self._descent.reset()
        self._descent.bound_for = None
        self._forget()

    def _forget(self) -> None:
        self._at: float | None = None
        self._height: float | None = None
        self._odd_since: float | None = None        # radar altitude missing or jumping since
        self._meter.reset()
        self._trend.reset()
        self._active = False
        self._climb_since: float | None = None
        self._danger_since: float | None = None
        self._alarm_until: float | None = None
        self._status: dict | None = None

    def brake(self) -> tuple[float, int]:
        """(m/s2, descents measured) for the last ship class seen, towards the ground."""
        return self._brakes.get(self._ship)

    def status(self) -> dict | None:
        """What the cockpit shows, or None when this is not an approach."""
        return self._status

    def observe(self, state, view, now: float) -> bool:
        """Feed one raw frame. True when a landing just taught something worth saving."""
        ship = _value(view.vehicle_class_name)
        if self._at is not None and (not 0 <= now - self._at <= GAP_S or (ship and ship != self._ship)):
            self.abandon()
        self._ship = ship or self._ship
        landed, traveling = _value(state.is_landed), _value(state.quantum_state) == "TRAVELING"
        if landed is not False or traveling:
            learned = landed is True and (self._learn() | self._station.learn(self._ship)
                                          | self._station.learn_way()
                                          | (self._at is not None and self._descent.learn_pad(view)))
            bound_for = _value(state.quantum_destination) or self._descent.bound_for
            self.abandon()
            if landed is True:
                self._station.took_off()
            if traveling and landed is False:
                self._station.traveling(state)
                self._descent.bound_for = bound_for
            return learned
        view, over_pad = self._with_height(view)
        if not self._near_planet(view):
            learned = self._learn()
            self._forget()
            self._at = now
            self._status, stopped = self._station.observe(state, view, self._ship, now)
            if self._status is None:
                self._status = self._descent.observe(state, view, *self.brake(), now)
            else:
                self._descent.reset()
            return learned or stopped
        self._station.landed()
        high = self._descent.observe(state, view, *self.brake(), now, over_pad)
        climb = _value(view.vertical_speed)
        if climb is None:
            self._forget()
            return False
        descent = -climb
        rate = self._trend.feed(descent, now, self.brake()[0])
        radar, above = _value(state.radar_altitude), _value(view.altitude) if over_pad else None
        by_air = radar is None and above is not None and above > 0
        self._track(above if by_air else radar, descent, now)
        self._at = now
        if self._height is None:
            learned = self._learn()
            self._active, self._alarm_until, self._danger_since, self._status = False, None, None, high
            return learned
        braking = self._meter.feed(descent, now, counts=self._height > LEARN_FLOOR_M)
        gear = _value(state.gear)
        self._follow(descent, gear, now)
        alarm = self._alarm(descent, braking, gear, now)
        learned = self._learn() if self._climb_since is not None else False
        self._status = self._describe(descent, rate, gear, alarm, by_air) if self._active or alarm else high
        return learned

    # ---- one frame ----

    def _with_height(self, view) -> tuple[object, bool]:
        """The view with an altitude made out of the air where the game sends none; is it counted from the pads?"""
        if view.altitude is UNSUPPORTED or _value(view.altitude) is not None:
            return view, False
        places = _value(view.location_hierarchy)
        height = air.height(places, _value(view.atmospheric_density))
        if height is None:
            return view, False
        city = self._descent.bound_for in air.CITIES or places[-1] in air.CITIES
        return replace(view, altitude=Known(height)), city

    @staticmethod
    def _near_planet(view) -> bool:
        if view.altitude is UNSUPPORTED:
            return True                     # cannot tell: the ground alarm is the one that matters
        altitude = _value(view.altitude)
        if altitude is None:
            return air.over_ground(_value(view.location_hierarchy), _value(view.atmospheric_density))
        return altitude < PLANET_M

    def _track(self, radar: float | None, descent: float, now: float) -> None:
        """The radar altitude without its short jumps and gaps."""
        if self._height is None or self._at is None:
            self._height, self._odd_since = radar, None
            return
        expected = max(0.0, self._height - descent * (now - self._at))
        if radar is not None and abs(radar - expected) <= max(15.0, 0.25 * expected):
            self._height, self._odd_since = radar, None
            return
        if self._odd_since is None:
            self._odd_since = now
        lasting = now - self._odd_since >= GLITCH_S
        self._height = radar if lasting else expected
        if lasting:
            self._odd_since = None

    def _follow(self, descent: float, gear: str | None, now: float) -> None:
        if descent < -CLIMB:
            self._climb_since = now if self._climb_since is None else self._climb_since
        else:
            self._climb_since = None
        if self._active:
            gone = self._climb_since is not None and now - self._climb_since >= CLIMB_S
            self._active = not gone and self._height <= LEAVE_M
        elif descent > MIN_DESCENT and self._height <= CEILING_M:
            self._active = gear in ("DEPLOYED", "DEPLOYING") or self._height < APPROACH_S * descent \
                or self._descent.active         # already followed from above

    def _alarm(self, descent: float, braking: float, gear: str | None, now: float) -> bool:
        height, brake = self._height, self.brake()[0]
        danger = height <= CEILING_M and descent > safe_speed(height, brake) \
            and not (gear == "DEPLOYED" and descent <= TOUCHDOWN) \
            and not (height > 0 and braking >= 1.1 * descent * descent / (2 * height))
        if not danger:
            self._danger_since = None
        elif self._danger_since is None:
            self._danger_since = now
        if danger and now - self._danger_since >= ALARM_ON_S - 1e-6:
            self._alarm_until = now + ALARM_KEEP_S
        return self._alarm_until is not None and now < self._alarm_until

    def _describe(self, descent: float, rate: float, gear: str | None, alarm: bool, over_pad: bool) -> dict:
        brake, samples = self.brake()
        target = target_speed(self._height, brake)
        then, flown = _later(self._height, descent, rate, brake)
        return {"active": True, "mode": "ground", "phase": "final", "height_m": round(self._height, 1),
                "above_pad": over_pad,
                "descent_ms": round(descent, 1),
                "target_ms": round(target, 1), "now": _grade(descent, target, safe_speed(self._height, brake)),
                "path": _path(flown, target_speed(then, brake), line=True),
                "pull_up": alarm, "gear": gear, "descents": samples,
                "curve": _curve(CURVE_M, brake), "ahead": _ahead(self._height, descent, rate, brake)}

    def _learn(self) -> bool:
        best, self._meter.best = self._meter.best, 0.0
        return self._brakes.learn(self._ship, best)

    # ---- persistence ----

    def to_json(self) -> dict:
        return {"ships": self._brakes.to_json(), "stations": self._station.brakes.to_json(),
                "ways_m": self._station.ways, "pads_m": self._descent.pads}

    def merge_json(self, data) -> None:
        """Add saved values; a class already measured in this session wins."""
        if isinstance(data, dict):
            self._brakes.merge_json(data.get("ships"))
            self._station.brakes.merge_json(data.get("stations"))
            self._station.merge_ways(data.get("ways_m"))
            self._descent.merge_pads(data.get("pads_m"))


async def load_brakes(guide: LandingGuide, path: Path | None) -> None:
    if path is not None:
        guide.merge_json(await asyncio.to_thread(_read_json, path))


async def save_brakes(guide: LandingGuide, path: Path | None) -> None:
    if path is not None:
        await asyncio.to_thread(_write, path, json.dumps(guide.to_json(), indent=1))
