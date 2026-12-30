"""Mock mode: the hand-built schema, the generated scenario and the launch decision."""
import asyncio
import datetime as dt
import json
from pathlib import Path

import pytest

from scfm.app import use_mock
from scfm.core import Core
from scfm.haul_route import OverCapacity, _objectives, plan_haul_route
from scfm.mock import scenario
from scfm.mock.actions import MockActions
from scfm.mock.schema import make_pool
from scfm.schema.requirements import ACTIONS, ACTOR, COCKPIT, EVENTS, PERF, PHASE_A
from scfm.schema.verify import verify
from scfm.state import StateStore, translate, translate_cockpit
from scfm.state.tri import UNSUPPORTED, Known
from scfm.telemetry.actions import ALLOWLIST
from scfm.telemetry.recording import replay_events
from scfm.telemetry.session import decode_schema, read_header
from scfm.ui.server import StatusHub

STARTED = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.timezone.utc)
ALL = PHASE_A + COCKPIT + ACTOR + PERF + EVENTS + ACTIONS


@pytest.fixture(scope="module")
def recording(tmp_path_factory):
    path = tmp_path_factory.mktemp("mock") / "sub" / "mock-session.jsonl"
    scenario.write(path, started_at=STARTED)
    return path


@pytest.fixture(scope="module")
def events(recording):
    pool = decode_schema(read_header(recording)["schema"])
    return list(replay_events(recording, pool))


def test_mock_schema_passes_every_requirement():
    assert [(c.req, c.reason) for c in verify(make_pool(), ALL) if not c.ok] == []


def test_recording_is_a_readable_v2_loop_at_5_hz(recording, events):
    header = read_header(recording)
    assert header["version"] == 2
    assert [c for c in verify(decode_schema(header["schema"]), ALL) if not c.ok] == []
    times = [t for t, _, _ in events]
    assert times == sorted(times) and scenario.LOOP_S - 1 <= times[-1] < scenario.LOOP_S
    frames = [t for t, kind, _ in events if kind == "frame"]
    assert max(b - a for a, b in zip(frames, frames[1:])) <= 0.25


def test_scenario_is_deterministic(recording, tmp_path):
    again = tmp_path / "again.jsonl"
    scenario.write(again, started_at=STARTED)
    assert again.read_bytes() == recording.read_bytes()


def test_gamelog_lines_hold_no_player_handle_or_id(events):
    lines = [p for _, kind, p in events if kind == "gamelog"]
    # the route lines say "Player Selected Quantum Target" and "Player has selected": words, not a handle
    assert lines and not any("Player[" in line or "PlayerId" in line or "Handle" in line for line in lines)


def _dedup(values):
    out = []
    for v in values:
        if not out or out[-1] != v:
            out.append(v)
    return out


def test_frames_cover_takeoff_quantum_and_landing(events):
    store, seen = StateStore(), []
    for t, kind, msg in events:
        if kind != "frame":
            continue
        view = translate_cockpit(msg, set())
        store.update(translate(msg, set()), t, view)
        seen.append((store.snapshot(t), view))

    def known(values):
        return [v.value for v in values if isinstance(v, Known)]

    assert _dedup(known(s.gear for s, _ in seen)) == [
        "DEPLOYED", "RETRACTING", "RETRACTED", "DEPLOYING", "DEPLOYED"]
    assert _dedup(known(s.is_landed for s, _ in seen)) == [True, False, True]
    phases = _dedup(known(s.quantum_state for s, _ in seen))
    at = phases.index("ALIGNING")
    assert phases[at:at + 3] == ["ALIGNING", "TRAVELING", "COOLDOWN"]
    progress = known(s.quantum_progress for s, _ in seen)
    assert progress == sorted(progress) and progress[0] < 0.05 and progress[-1] > 0.95
    for name in ("speed", "shield_level", "altitude"):      # health falls in steps: see the light hit
        assert len(set(known(getattr(v, name) for _, v in seen))) > 10, name
    altitude = known(v.altitude for _, v in seen)
    assert altitude[0] == altitude[-1] == scenario.PAD_M and max(altitude) > 10_000


def test_shields_drain_in_nav_and_charge_again_in_scm(events):
    seen = [(t, translate_cockpit(msg, set())) for t, kind, msg in events if kind == "frame"]
    nav = [(t, v) for t, v in seen if "NAV" in str(v.master_mode.value)]
    after = [(t, v) for t, v in seen if t > nav[-1][0] and v.power_shield_generators.value]
    levels = [v.shield_level.value for _, v in nav]
    assert levels[0] > 0.95 and levels == sorted(levels, reverse=True)
    assert all(v.shield_level.value == 0 and not any(v.shield_faces.value)
               for t, v in nav if t > nav[0][0] + 8)              # empty before the quantum jump
    levels = [v.shield_level.value for _, v in after]
    assert levels[0] < 0.05 and levels == sorted(levels) and levels[-1] == 1


def test_shields_start_empty_and_charge_when_the_ship_powers_up(events):
    seen = [(t, translate_cockpit(msg, set())) for t, kind, msg in events if kind == "frame"]
    assert all(v.shield_level.value == 0 and not any(v.shield_faces.value)
               for _, v in seen if not v.power_shield_generators.value)
    on = next(t for t, v in seen if v.power_shield_generators.value)
    levels = [v.shield_level.value for t, v in seen if on <= t < on + 11]
    assert levels[0] < 0.05 and levels == sorted(levels) and levels[-1] == 1


def test_the_quantum_drive_spools_as_soon_as_the_ship_is_in_nav(events):
    store, nav = StateStore(), []
    for t, kind, msg in events:
        if kind != "frame":
            continue
        view = translate_cockpit(msg, set())
        store.update(translate(msg, set()), t, view)
        ratio = store.snapshot(t).quantum_spool_ratio
        if "NAV" in str(view.master_mode.value):
            nav.append((t, ratio.value))
        elif not nav:
            assert ratio.value == 0                                  # never in SCM
    start = nav[0][0]
    before = [x for t, x in nav if t < scenario.TRAVEL[0]]
    assert before == sorted(before) and before[-1] == 1
    assert next(x for t, x in nav if t >= start + 2) > 0.1         # well before there is a target


def test_the_quantum_drive_holds_its_lock_before_the_jump(events):
    """Calibrated but not gone yet, for a few seconds: long enough to see LOCK on the page."""
    held = [t for t, kind, msg in events if kind == "frame"
            for v in [translate(msg, set())]
            if v.quantum_state.value == "IDLE" and v.quantum_calibration_ratio.value == 1
            and t < scenario.TRAVEL[0]]
    assert held and scenario.TRAVEL[0] - held[0] >= 3


def test_the_mock_ship_is_in_the_cargo_table(events):
    view = translate_cockpit(events[0][2] if events[0][1] == "frame" else
                             next(p for _, k, p in events if k == "frame"), set())
    table = json.loads(Path("scfm/data/ships.json").read_text())["ships"]
    assert view.vehicle_class_name.value in table


def test_contracts_reach_the_mission_and_cargo_layers(events):
    hub, now = StatusHub(), [0.0]
    core = Core(hub, clock=lambda: now[0], cargo_table={scenario.SHIP_CLASS: 696},
                replay_file=Path("mock-session.jsonl"), mock=True)
    core.on_link("live")
    core.replay_loop()
    shots = {}
    for t, kind, payload in events:
        now[0] = t
        if kind == "frame":
            core.on_frame(payload)
        else:
            core.replay_gamelog(payload)
        for mark in (5, 60, 148 + scenario.HIGH_S):
            if t >= mark and mark not in shots:
                shots[mark] = hub.snapshot()

    early, cruise, end = shots[5], shots[60], shots[148 + scenario.HIGH_S]
    m = cruise["missions"]
    assert m["status"] == "ok" and len(m["active"]) == 3
    assert all(c["kind"] == "cargo" and c["source"] == "log" for c in m["active"])
    places = {s["place"] for s in early["missions"]["stations"]}
    assert places == {"Lorville", "Area18", "Port Tressler", "Seraphim Station"}
    assert m["capacity"]["capacity_scu"] == 696          # more contracted than that: see WP22
    assert _objectives(m)                                   # plannable by the route button
    assert m["totals"]["scu_remaining"] > 0
    assert len(end["missions"]["active"]) == 2
    (done,) = end["missions"]["ended"]
    assert done["status"] == "complete" and done["reward_auec"] > 0
    values = cruise["cockpit"]["values"]
    assert cruise["cockpit"]["status"] == "live" and values["tracked_contract"]["title"]
    assert "unsupported" not in json.dumps(cruise["cockpit"]["availability"])
    assert cruise["recording"]["mock"] is True


def missions_at(tmp_path, seconds, **hauls):
    """The mock's missions block after `seconds` of the loop."""
    path = tmp_path / "s.jsonl"
    scenario.write(path, started_at=STARTED, **hauls)
    hub, now = StatusHub(), [0.0]
    core = Core(hub, clock=lambda: now[0], cargo_table={scenario.SHIP_CLASS: 696},
                replay_file=path, mock=True)
    core.on_link("live")
    core.replay_loop()
    for t, kind, payload in replay_events(path, decode_schema(read_header(path)["schema"])):
        if t > seconds:
            break
        now[0] = t
        (core.on_frame if kind == "frame" else core.replay_gamelog)(payload)
    return hub.snapshot()


class MockDistances:
    """Four stations in four orbits."""
    NAMES = ("Lorville", "Seraphim Station", "Area18", "Port Tressler")

    async def terminals(self):
        return [{"id": i, "type": "commodity", "is_available_live": 1, "space_station_name": name}
                for i, name in enumerate(self.NAMES, 1)]

    async def distance(self, origin, destination):
        return 10.0 * abs(origin - destination)

    async def locations(self, endpoint):
        return []


def test_the_mock_hauls_only_fit_if_something_is_unloaded_before_loading(tmp_path):
    snap = missions_at(tmp_path, 5)
    assert snap["missions"]["totals"]["scu_remaining"] > 696        # all at once would not fit
    route = asyncio.run(plan_haul_route(snap, MockDistances()))
    assert 0 < route["peak_scu"] <= 696 and route["approx"] is False
    unload = next(i for i, s in enumerate(route["stops"]) if s["deliveries"])
    assert any(s["pickups"] for s in route["stops"][unload + 1:] + [route["stops"][unload]])


def test_the_over_capacity_hauls_have_no_route(tmp_path):
    snap = missions_at(tmp_path, 5, hauls=scenario.OVER_CAPACITY_HAULS)
    with pytest.raises(OverCapacity) as caught:
        asyncio.run(plan_haul_route(snap, MockDistances()))
    assert caught.value.needed_scu > caught.value.capacity_scu == 696


@pytest.mark.parametrize("platform, flags, expected", [
    ("darwin", {}, True),
    ("darwin", {"no_mock": True}, False),
    ("darwin", {"replay": Path("r.jsonl")}, False),
    ("darwin", {"exe": Path("StarCitizen.exe")}, False),
    ("win32", {}, False),
    ("linux", {}, False),
    ("win32", {"mock": True}, True),
    ("linux", {"mock": True}, True),
])
def test_use_mock(platform, flags, expected):
    args = {"mock": False, "no_mock": False, "replay": None, "exe": None, **flags}
    assert use_mock(platform, **args) is expected


def test_mock_actions_never_leave_the_process():
    client = MockActions()
    client.set_passphrase("x")
    assert asyncio.run(client.list_actions()) == ("ok", set(ALLOWLIST))
    assert asyncio.run(client.trigger("v_lights")) == "ok"


def test_status_page_labels_mock_telemetry():
    assert "MOCK" in Path("scfm/ui/static/index.html").read_text(encoding="utf-8")


def test_the_mock_descent_shows_the_guide_an_alarm_then_a_landing_on_speed(events):
    hub, now = StatusHub(), [0.0]
    core = Core(hub, clock=lambda: now[0], cargo_table={}, replay_file=Path("mock-session.jsonl"), mock=True)
    core.on_link("live")
    alarms = []
    for lap in range(3):
        seen = []
        for t, kind, payload in events:
            now[0] = lap * scenario.LOOP_S + t
            if kind == "frame":
                core.on_frame(payload)
                seen.append((t, hub.snapshot()["landing"]))
        shown = [(t, x) for t, x in seen if x]
        high = [(t, x) for t, x in shown if x["phase"] == "descent"]
        assert high[0][1]["height_m"] > 10_000 and high[0][1]["above_pad"] is (lap > 0)      # taught by the first landing
        assert {"fast", "on"} <= {x["path"] for _, x in high}
        steady = [x["path"] for t, x in high if 130 < t < 170]          # the same on every lap: on the green line
        assert steady and set(steady) == {"on"}
        assert all(b - a < 0.3 for (a, _), (b, _) in zip(shown, shown[1:]))      # one approach, down to the pad
        assert shown and all(t > 104 for t, _ in shown)              # not at take-off, not in cruise
        alarms.append([t for t, x in shown if x["pull_up"]])
        assert alarms[-1] and max(alarms[-1]) < 124 + scenario.HIGH_S                  # then it brakes in time
        assert not any(x["path"] == "fast" for t, x in shown if t > 125 + scenario.HIGH_S)
        assert seen[-1][1] is None
        core.replay_loop()
    assert len(alarms[-1]) / scenario.HZ >= 1
    assert core.landing.brake()[1] == 0                          # a made-up pilot teaches no braking


def test_the_light_hit_is_separate_shots_then_hull_damage(events):
    """The page flashes a shield face per impact, and the ship when the hull is hit: both must be seen in the mock."""
    views = [(t, translate_cockpit(msg, set())) for t, kind, msg in events if kind == "frame" and 39 <= t <= 43.5]
    seen = [(t, list(v.shield_faces.value), v.health.value) for t, v in views]
    drops = [sum(a[1][i] - b[1][i] > 0.01 for a, b in zip(seen, seen[1:])) for i in range(4)]
    assert drops == [3, 0, 0, 1]
    hull = [t for (_, _, a), (t, _, b) in zip(seen, seen[1:]) if a - b > 0.002]
    assert len(hull) == 2 and all(next(f for t, f, _ in seen if t == at)[0] == 0 for at in hull)


def test_the_hull_damage_costs_a_thruster_whose_lamp_turns_red(events):
    hub, now, lamps = StatusHub(), [0.0], []
    core = Core(hub, clock=lambda: now[0], cargo_table={}, replay_file=Path("mock-session.jsonl"), mock=True)
    core.on_link("live")
    for now[0], kind, payload in events:
        if kind == "frame" and now[0] < 52:
            core.on_frame(payload)
            lamps.append((now[0], hub.snapshot()["cockpit"]))
    lit = [t for t, c in lamps if c["values"]["annunciators"]["thr"] == "MINOR_ON"]
    red = [t for t, c in lamps if "thr" in c["critical"]]
    assert lit[0] > 42 and 2.9 < red[0] - lit[0] < 3.3 and red[-1] == lit[-1] < 51


def test_the_mock_shows_each_state_of_wp48(events):
    hub, now = StatusHub(), [0.0]
    core = Core(hub, clock=lambda: now[0], cargo_table={}, replay_file=Path("mock-session.jsonl"), mock=True)
    core.on_link("live")
    seen = {}

    def note(snap):
        q, n, s = snap["quantum"], snap["notices"], snap["session"]
        for key, value in (("blocked", q["blocked"]), ("detour", q["detour"]), ("fuel_need", q["fuel_need"]),
                           ("queue", n["queue"]), ("monitored", n["monitored"]), ("destroyed", n["destroyed"]),
                           ("claim", n["claim"]), ("deaths", s["deaths"]), ("blueprints", tuple(s["blueprints"])),
                           ("spent", s["spent_auec"]), ("health", snap["server_health"])):
            seen.setdefault(key, set()).add(tuple(value.items()) if isinstance(value, dict) else value)

    for lap in range(2):                                # the fuel need is known once a jump was flown
        core.replay_loop()
        for t, kind, payload in events:
            now[0] = lap * scenario.LOOP_S + t
            (core.on_frame if kind == "frame" else core.replay_gamelog)(payload)
            note(hub.snapshot())
    assert seen["blocked"] == {None, "failed", "obstructed"}
    assert seen["detour"] == {False, True} and seen["monitored"] == {False, True}
    assert (("place", 1), ("wait_s", 100)) in seen["queue"]
    assert seen["destroyed"] == {None, "Collision"} and seen["claim"] == {None, "sent", "accepted"}
    assert seen["health"] == {None, "ok", "slow", "bad"}
    assert seen["deaths"] == {0, 1} and max(seen["blueprints"], key=len) and max(seen["spent"]) > 0
    needs = [x for x in seen["fuel_need"] if x is not None]
    assert needs and all(0 < x < 1 for x in needs)


def test_the_mock_speed_stays_frozen_in_quantum_as_the_game_leaves_it(events):
    seen = [(translate(msg, set()), translate_cockpit(msg, set())) for _, kind, msg in events if kind == "frame"]
    speeds = {round(v.speed.value) for s, v in seen
              if isinstance(s.quantum_state, Known) and s.quantum_state.value == "TRAVELING"}
    assert speeds == {1150}
