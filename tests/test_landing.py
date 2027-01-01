"""WP38: approach speed, PULL UP and the learned braking (scfm/landing.py)."""
import asyncio
import json

import pytest

from phase_a_schema import frame, make_pool
from scfm import air
from scfm.core import Core
from scfm.landing import DEFAULT_BRAKE, LandingGuide, load_brakes, safe_speed, save_brakes, target_speed
from scfm.state.cockpit import CockpitState
from scfm.state.model import ShipState
from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known
from scfm.ui.server import StatusHub

SHIP = "CRUS_Starlifter_C2"
DT = 0.1


def known(v):
    return UNKNOWN if v is None else Known(v)


class Flight:
    """Feeds frames; `fly` moves the ship so that height and descent agree."""
    def __init__(self, height, descent, ship=SHIP, gear="RETRACTED"):
        self.guide, self.t, self.ship = LandingGuide(), 0.0, ship
        self.height, self.descent, self.gear = height, descent, gear
        self.learned = 0
        self.altitude = 100.0                                # above sea level: near a planet

    def frame(self, height="same", landed=False, quantum=None):
        h = self.height if height == "same" else height
        self.learned += self.guide.observe(
            ShipState(is_landed=known(landed), gear=known(self.gear), radar_altitude=known(h),
                      quantum_state=known(quantum)),
            CockpitState(vertical_speed=known(-self.descent), vehicle_class_name=known(self.ship),
                         altitude=known(self.altitude)), self.t)
        self.t += DT
        return self.guide.status()

    def fly(self, seconds, brake=0.0):
        out = []
        for _ in range(round(seconds / DT)):
            self.height -= self.descent * DT
            self.descent = max(0.0, self.descent - brake * DT) if brake > 0 else self.descent - brake * DT
            out.append(self.frame())
        return out


def test_the_target_leaves_room_to_stop():
    for height in (2000, 500, 100, 20):
        v = target_speed(height, DEFAULT_BRAKE)
        assert v * 1.0 + v * v / (2 * DEFAULT_BRAKE) < height
        assert v < safe_speed(height, DEFAULT_BRAKE)
    speeds = [target_speed(h, DEFAULT_BRAKE) for h in range(0, 2000, 50)]
    assert speeds == sorted(speeds) and speeds[0] > 0        # slows all the way, never to a hover
    assert target_speed(500, 20) > target_speed(500, 6)


def test_an_approach_shows_the_guide_and_level_flight_does_not():
    assert Flight(500, 30).fly(1)[-1]["active"] is True
    assert Flight(1500, 4).fly(2)[-1] is None                # a slow drift, far from the ground
    assert Flight(60, 0).fly(2)[-1] is None
    assert Flight(60, -20, gear="DEPLOYED").fly(2)[-1] is None         # take-off
    assert Flight(5000, 100).fly(2)[-1] is None              # above the ceiling


def test_the_guide_stays_through_a_hover_and_leaves_on_a_go_around():
    f = Flight(100, 15)
    f.fly(1)
    f.descent = 0
    assert f.fly(5)[-1]["active"]
    f.descent = -10
    assert f.fly(5)[-1] is None


@pytest.mark.parametrize("end", [dict(landed=True), dict(quantum="TRAVELING"), dict(landed=None)])
def test_the_guide_ends_at_once(end):
    f = Flight(100, 15)
    f.fly(1)
    assert f.frame(**end) is None


def test_too_fast_then_on_speed():
    f = Flight(600, 80)
    assert f.fly(0.5)[-1]["path"] == "fast"
    on = Flight(600, 52)
    out = on.fly(0.5)[-1]
    assert out["path"] == "on" and out["pull_up"] is False and out["target_ms"] > 30
    assert Flight(600, 25).fly(0.5)[-1]["path"] == "slow"
    assert Flight(8, 3.2, gear="DEPLOYED").fly(0.5)[-1]["path"] == "on"      # the last metres are never too slow


def test_pull_up_when_the_ground_is_closer_than_the_stop():
    out = Flight(400, 120).fly(0.5)[-1]
    assert out["pull_up"] is True


def test_pull_up_even_with_the_gear_up_and_slow():
    assert Flight(8, 6).fly(0.5)[-1]["pull_up"] is True


def test_no_pull_up_for_a_normal_touchdown():
    f = Flight(12, 4, gear="DEPLOYED")
    assert not any(s and s["pull_up"] for s in f.fly(2.5))


def test_no_pull_up_while_braking_enough():
    f = Flight(700, 100)
    f.fly(1)                                                 # alarm: 100 m/s needs 933 m at the default
    assert f.guide.status()["pull_up"] is True
    assert f.fly(2.5, brake=20)[-1]["pull_up"] is False


def test_pull_up_stays_long_enough_to_be_read():
    f = Flight(400, 120)
    f.fly(0.4)
    f.descent = 5
    f.height = 400
    assert f.frame()["pull_up"] is True
    assert f.fly(2)[-1]["pull_up"] is False


def test_a_radar_glitch_is_ignored_and_a_real_step_is_not():
    f = Flight(600, 30)
    f.fly(1)
    for _ in range(3):
        out = f.frame(height=20)
    assert out["pull_up"] is False and out["height_m"] > 500
    f.height = 60                                            # over a cliff edge: it lasts
    assert f.fly(0.8)[-1]["height_m"] < 60


def test_a_short_loss_of_the_radar_keeps_the_guide():
    f = Flight(600, 30)
    f.fly(1)
    assert f.frame(height=None)["active"]
    for _ in range(12):
        out = f.frame(height=None)
    assert out is None


def test_unsupported_or_missing_readings_give_nothing():
    g = LandingGuide()
    for i in range(20):
        g.observe(ShipState(is_landed=Known(False), radar_altitude=UNSUPPORTED),
                  CockpitState(vertical_speed=Known(-50.0)), i * DT)
        assert g.status() is None
        g.observe(ShipState(is_landed=Known(False), radar_altitude=Known(50.0)), CockpitState(), i * DT)
        assert g.status() is None


def brake_and_land(f, brake):
    f.fly(0.5)
    f.fly(f.descent / brake - 0.3, brake=brake)
    f.frame(landed=True)


def test_braking_is_learned_step_by_step_from_a_low_start():
    f = Flight(1500, 100)
    assert f.guide.brake() == (DEFAULT_BRAKE, 0)
    brake_and_land(f, 20)
    first, samples = f.guide.brake()
    assert f.learned == 1 and samples == 1 and DEFAULT_BRAKE < first < 20      # one descent is not trusted alone
    f.height, f.descent = 1500, 100
    brake_and_land(f, 20)
    assert first < f.guide.brake()[0] <= 20.5


def test_a_gentle_descent_barely_lowers_what_was_learned():
    f = Flight(1500, 100)
    brake_and_land(f, 20)
    before = f.guide.brake()[0]
    f.height, f.descent = 1500, 40
    brake_and_land(f, 4)
    assert before * 0.8 < f.guide.brake()[0] < before


def test_braking_is_kept_per_ship():
    f = Flight(1500, 100)
    brake_and_land(f, 20)
    f.ship, f.height, f.descent = "OTHER", 500, 10
    f.frame()
    assert f.guide.brake() == (DEFAULT_BRAKE, 0)


def test_an_impossible_stop_teaches_nothing():
    f = Flight(300, 150)
    f.fly(0.5)
    f.descent = 0                                            # a crash, or a glitch
    f.fly(1)
    f.frame(landed=True)
    assert f.learned == 0


def test_a_glitch_of_the_vertical_speed_does_not_spoil_the_descent():
    f = Flight(1500, 100)
    f.fly(1)
    f.descent = 10
    f.frame(height=f.height - 10)
    f.descent = 100
    f.height -= 20
    brake_and_land(f, 20)
    assert f.learned == 1 and DEFAULT_BRAKE < f.guide.brake()[0] < 20


def test_an_interruption_teaches_nothing():
    f = Flight(1500, 100)
    f.fly(1)
    f.fly(2, brake=20)
    f.guide.abandon()
    assert f.guide.status() is None
    f.frame(landed=True)
    assert f.learned == 0


def test_the_curve_is_the_same_rule():
    out = Flight(500, 30).fly(1)[-1]
    for height, target, limit in out["curve"]:
        assert target == pytest.approx(target_speed(height, DEFAULT_BRAKE), abs=0.06)
        assert limit == pytest.approx(safe_speed(height, DEFAULT_BRAKE), abs=0.06)


def test_saved_and_loaded(tmp_path):
    path = tmp_path / "landing.json"
    f = Flight(1500, 100)
    brake_and_land(f, 20)
    asyncio.run(save_brakes(f.guide, path))
    again = Flight(500, 10)
    asyncio.run(load_brakes(again.guide, path))
    again.frame()
    assert again.guide.brake() == f.guide.brake()


@pytest.mark.parametrize("raw", ["", "[]", '{"ships": 3}', '{"ships": {"%s": {"brake_ms2": 900.0, "samples": 1}}}' % SHIP,
                                 '{"ships": {"%s": {"brake_ms2": 9.0, "samples": 0}}}' % SHIP])
def test_a_bad_file_is_ignored(tmp_path, raw):
    path = tmp_path / "landing.json"
    path.write_text(raw)
    f = Flight(500, 10)
    asyncio.run(load_brakes(f.guide, path))
    f.frame()
    assert f.guide.brake() == (DEFAULT_BRAKE, 0)


def test_status_is_json():
    json.dumps(Flight(500, 30).fly(1)[-1])


# ---- stations: no altitude ----

class Station:
    """A flight in space: no altitude, whatever the radar altitude says."""
    def __init__(self, speed, ship=SHIP):
        self.guide, self.t, self.ship, self.speed, self.learned = LandingGuide(), 0.0, ship, speed, 0

    def fly(self, seconds, brake=0.0, zone=False, gear="RETRACTED", prox="NOMINAL", landed=False,
            quantum="IDLE", altitude=None, radar=None, place="Port Test", to="Port Test", remaining=None):
        for _ in range(round(seconds / DT)):
            self.speed = max(0.0, self.speed - brake * DT)
            self.learned += self.guide.observe(
                ShipState(is_landed=known(landed), gear=known(gear), radar_altitude=known(radar),
                          quantum_state=known(quantum), prox=known(prox), quantum_destination=known(to),
                          quantum_remaining_distance_m=known(remaining)),
                CockpitState(location_hierarchy=known(("Stanton", place)), speed=known(self.speed), vehicle_class_name=known(self.ship),
                             vertical_speed=known(-50.0), altitude=known(altitude),
                             armistice_zone=known(zone)), self.t)
            self.t += DT
        return self.guide.status()


def test_entering_the_zone_of_a_station_is_an_approach():
    f = Station(300)
    assert f.fly(1) is None
    out = f.fly(1, zone=True)
    assert out["mode"] == "station" and out["speed_ms"] == 300 and out["pull_up"] is False
    assert out["stop_m"] == pytest.approx(300 * 1 + 300 ** 2 / (2 * DEFAULT_BRAKE), abs=1)
    assert "height_m" not in out and "target_ms" not in out


def test_dropping_out_of_quantum_inside_the_zone_is_an_approach():
    f = Station(300)
    f.fly(1, quantum="TRAVELING", zone=True)
    assert f.fly(1, zone=True)["mode"] == "station"


def test_lowering_the_gear_is_an_approach():
    f = Station(60)
    f.fly(1)
    assert f.fly(1, gear="DEPLOYING")["gear"] == "DEPLOYING"


def test_leaving_a_station_is_not_an_approach():
    f = Station(0)
    f.fly(1, landed=True, zone=True, gear="DEPLOYED")
    f.speed = 40
    assert f.fly(2, zone=True, gear="DEPLOYED") is None
    assert f.fly(2, zone=True, gear="RETRACTED") is None
    assert f.fly(2, zone=False) is None


def test_a_station_approach_ends_when_landed_or_out_of_the_zone():
    f = Station(60)
    f.fly(1)
    f.fly(1, zone=True)
    assert f.fly(1, zone=False) is None
    assert f.fly(1, zone=True)["mode"] == "station"
    assert f.fly(DT, zone=True, landed=True) is None


def test_the_radar_never_calls_pull_up_at_a_station():
    f = Station(60)
    f.fly(1)
    out = f.fly(2, zone=True, gear="DEPLOYED", radar=20.0)
    assert out["mode"] == "station" and out["pull_up"] is False
    high = Station(60)                                       # in orbit the altitude can be known
    high.fly(1, altitude=400_000.0)
    assert high.fly(1, zone=True, altitude=400_000.0, radar=20.0)["mode"] == "station"


def test_brake_when_something_is_near_and_the_stop_is_long():
    f = Station(80)
    f.fly(1)
    assert f.fly(1, zone=True)["path"] is None              # no distance yet: no path to be on
    out = f.fly(1, zone=True, prox="MINOR_ON")
    assert (out["path"], out["now"]) == ("fast", "fast")
    f.speed = 10
    assert f.fly(1, zone=True, prox="MINOR_ON")["path"] is None


def test_station_braking_is_learned_apart_from_descents(tmp_path):
    f = Station(300)
    f.fly(1)
    f.fly(10, brake=30, zone=True)
    f.fly(DT, landed=True)
    assert f.learned == 1 and f.guide.brake() == (DEFAULT_BRAKE, 0)
    path = tmp_path / "landing.json"
    asyncio.run(save_brakes(f.guide, path))
    again = Station(100)
    asyncio.run(load_brakes(again.guide, path))
    again.fly(1)
    out = again.fly(1, zone=True)
    assert out["descents"] == 1 and out["stop_m"] < 100 + 100 ** 2 / (2 * DEFAULT_BRAKE)


def visit(f, place="Port Test"):
    """Out of quantum travel, 2 km to the zone, 3 km to the pad."""
    f.speed = 200
    f.fly(1, quantum="TRAVELING", to=place)
    f.fly(10, place=place)
    f.fly(15, zone=True, place=place)
    f.fly(DT, landed=True, zone=True, place=place)


def test_the_first_visit_has_no_distance_and_the_second_has_a_path():
    f = Station(200)
    f.fly(1, quantum="TRAVELING")
    assert f.fly(2) is None
    f = Station(200)
    visit(f)
    f.speed = 200
    f.fly(1, quantum="TRAVELING")
    out = f.fly(5)                                           # known from the drop on, before the zone
    assert out["distance_m"] == pytest.approx(4000, abs=60) and out["estimated"] is True
    assert out["target_ms"] == pytest.approx(target_speed(out["distance_m"], DEFAULT_BRAKE), abs=.2)
    assert out["path"] == "fast" and len(out["curve"]) > 5
    assert out["ahead"][0] == [out["distance_m"], 200] and out["ahead"][-1] == [0, 200]
    f.fly(5)
    assert f.fly(5, zone=True)["distance_m"] == pytest.approx(2000, abs=60)
    out = f.fly(9.5, zone=True)                              # the estimate is worth nothing at the end
    assert "distance_m" not in out and "stop_m" in out


def test_the_zone_corrects_the_distance():
    f = Station(200)
    visit(f)
    f.speed = 200
    f.fly(1, quantum="TRAVELING")
    f.fly(5)                                                 # the zone comes 1 km sooner this time
    assert f.fly(DT, zone=True)["distance_m"] == pytest.approx(3000, abs=60)


def test_a_distance_is_kept_per_station(tmp_path):
    f = Station(200)
    visit(f)
    f.speed = 200
    f.fly(1, quantum="TRAVELING", to="Elsewhere")
    f.fly(1, place="Elsewhere")
    assert "distance_m" not in f.fly(1, zone=True, place="Elsewhere")
    path = tmp_path / "landing.json"
    asyncio.run(save_brakes(f.guide, path))
    again = Station(200)
    asyncio.run(load_brakes(again.guide, path))
    again.fly(1)
    assert again.fly(1, zone=True)["distance_m"] == pytest.approx(2800, abs=60)


def test_the_distance_of_the_game_wins_when_it_is_for_this_place():
    f = Station(100)
    f.fly(1)
    out = f.fly(1, zone=True, remaining=1500.0)
    assert out["distance_m"] == 1500 and out["estimated"] is False
    assert "distance_m" not in f.fly(1, zone=True, remaining=1500.0, to="Elsewhere")


def test_a_learned_distance_alone_is_worth_saving():
    f = Station(200)
    visit(f)
    assert f.learned == 1


# ---- through the core ----

POOL = make_pool()


def telemetry(height, descent, landed=False):
    return frame(POOL, {"vehicle": {"state": {
        "class_name": SHIP, "flight": {
            "state": {"is_landed": landed},
            "instruments": {"radar_altitude": height, "altitude": height, "vertical_speed_indicator": -descent}}}}})


def land(core, clock):
    """A hard but possible descent, then the touchdown."""
    height, descent = 1500.0, 100.0
    core.on_frame(telemetry(height, descent))
    for _ in range(45):
        clock[0] += .1
        height, descent = height - descent * .1, descent - 2
        core.on_frame(telemetry(height, descent))
    shown = core.hub.snapshot()["landing"]
    clock[0] += .1
    core.on_frame(telemetry(height, 0, landed=True))
    return shown


def test_the_core_publishes_saves_and_loads(tmp_path):
    async def run():
        clock, path = [0.0], tmp_path / "landing.json"
        core = Core(StatusHub(), clock=lambda: clock[0], cargo_table={}, landing_path=path)
        core.on_link("live")
        assert core.hub.snapshot()["landing"] is None
        shown = land(core, clock)
        assert shown["active"] and shown["descents"] == 0
        assert core.hub.snapshot()["landing"] is None
        await core.shutdown()
        assert json.loads(path.read_text())["ships"][SHIP]["samples"] == 1
        again = Core(StatusHub(), cargo_table={}, landing_path=path)
        await again.load_state()
        assert again.landing.to_json() == core.landing.to_json()
        await again.shutdown()
    asyncio.run(run())


def test_a_replayed_descent_is_not_saved(tmp_path):
    async def run():
        clock, path = [0.0], tmp_path / "landing.json"
        core = Core(StatusHub(), clock=lambda: clock[0], cargo_table={}, landing_path=path,
                    replay_file=tmp_path / "x.jsonl")
        core.on_link("live")
        land(core, clock)
        assert core.landing.brake()[1] == 1
        await core.shutdown()
        assert not path.exists()
    asyncio.run(run())


def test_losing_the_link_clears_the_guide():
    clock = [0.0]
    core = Core(StatusHub(), clock=lambda: clock[0], cargo_table={})
    core.on_link("live")
    for _ in range(5):
        clock[0] += .1
        core.on_frame(telemetry(500, 0.0 + 40))
    assert core.hub.snapshot()["landing"]["active"]
    core.on_link("waiting")
    assert core.hub.snapshot()["landing"] is None


# ---- the way down from high above, on total speed and altitude ----

class Descent:
    """A straight way down over flat ground at `ground` m above sea level; the radar reads below 2 km."""
    def __init__(self, altitude, speed, sink=0.7, ground=0.0, guide=None):
        self.guide, self.t, self.learned = guide or LandingGuide(), 0.0, 0
        self.altitude, self.speed, self.sink, self.ground = altitude, speed, sink, ground

    def fly(self, seconds, landed=False, quantum="IDLE", to=None, place="ArcCorp", zone=False, radar=True,
            speed_known=True):
        for _ in range(max(1, round(seconds / DT))):
            self.altitude = max(self.ground, self.altitude - self.speed * self.sink * DT)
            above = self.altitude - self.ground
            self.learned += self.guide.observe(
                ShipState(is_landed=known(landed), gear=known("RETRACTED"), quantum_state=known(quantum),
                          quantum_destination=known(to), radar_altitude=known(above if radar and above < 2000 else None)),
                CockpitState(speed=known(self.speed if speed_known else None), altitude=known(self.altitude),
                             vertical_speed=known(-self.speed * self.sink), armistice_zone=known(zone),
                             vehicle_class_name=known(SHIP), location_hierarchy=known(("Stanton", "ArcCorp", place))),
                self.t)
            self.t += DT
        return self.guide.status()


def test_high_above_a_planet_the_guide_follows_total_speed_and_altitude():
    out = Descent(30_000, 400, sink=0.5).fly(2)
    assert (out["mode"], out["phase"], out["pull_up"]) == ("ground", "descent", False)
    assert out["speed_ms"] == 400 and out["angle_deg"] == 30 and out["above_pad"] is False
    assert out["height_m"] == pytest.approx(29_600, abs=1)
    assert out["target_ms"] == pytest.approx(target_speed(29_600, DEFAULT_BRAKE), abs=.2) and out["now"] == "on"
    assert Descent(30_000, 540).fly(2)["now"] == "fast"
    assert Descent(30_000, 900).fly(2)["now"] == Descent(30_000, 900).fly(2)["path"] == "over"
    assert Descent(30_000, 200).fly(2)["path"] == "slow"
    json.dumps(out)


def test_no_descent_guide_in_orbit_in_level_flight_or_going_up():
    assert Descent(60_000, 400).fly(2) is None
    assert Descent(8_000, 200, sink=0.0).fly(5) is None
    assert Descent(8_000, 200, sink=-0.5).fly(5) is None
    assert Descent(30_000, 100, sink=0.12).fly(5) is None    # it would take most of an hour
    assert Descent(8_000, 200).fly(5, speed_known=False) is None


def test_a_short_bump_is_not_a_descent():
    assert Descent(8_000, 200).fly(0.5) is None


def test_the_descent_guide_survives_a_pause_and_leaves_after_a_long_one_or_a_climb():
    f = Descent(20_000, 300)
    f.fly(2)
    f.sink = 0.0
    assert f.fly(10)["phase"] == "descent"
    assert f.fly(15) is None
    f.sink = 0.7
    assert f.fly(2)["phase"] == "descent"
    f.sink = -0.5
    assert f.fly(5) is None


def test_the_final_takes_over_when_the_radar_sees_the_ground():
    f = Descent(2_600, 60, ground=0.0)                       # 42 m/s down: too slow to start a final alone at 2 km
    assert f.fly(2)["phase"] == "descent"
    seen = []
    while f.altitude > 300:
        seen.append(f.fly(DT))
    assert all(seen)                                         # no gap between the two
    phases = [s["phase"] for s in seen]
    assert phases == sorted(phases) and phases[-1] == "final"
    first = next(s for s in seen if s["phase"] == "final")
    assert first["height_m"] == pytest.approx(2000, abs=10) and first["descent_ms"] == 42


def test_a_mountain_is_seen_by_the_radar_not_by_the_altitude():
    f = Descent(8_000, 100, ground=5_000.0)
    assert f.fly(2)["phase"] == "descent"
    assert f.fly(20)["phase"] == "final"


def test_without_a_radar_nothing_is_said_near_the_ground():
    f = Descent(3_000, 100)
    assert f.fly(2, radar=False)["phase"] == "descent"
    while f.altitude > 900:
        out = f.fly(DT, radar=False)
    assert out is None


def land_at(f, place="Area18", zone=True):
    f.fly(1, quantum="TRAVELING", to=place)
    f.altitude, f.speed = f.ground + 1_000, 30
    f.fly(2, place=place, zone=zone)
    f.altitude = f.ground
    f.fly(1, landed=True, place=place, zone=zone)


def test_the_altitude_of_a_pad_is_learned_and_used_on_the_next_descent(tmp_path):
    f = Descent(1_000, 30, ground=700.0)
    land_at(f)
    assert f.learned == 1
    path = tmp_path / "landing.json"
    asyncio.run(save_brakes(f.guide, path))
    guide = LandingGuide()
    asyncio.run(load_brakes(guide, path))
    again = Descent(20_000, 300, ground=700.0, guide=guide)
    again.fly(1, quantum="TRAVELING", to="Area18")
    again.altitude = 20_000
    out = again.fly(2)                                       # known by the destination, the place is still the planet
    assert out["above_pad"] is True and out["height_m"] == pytest.approx(again.altitude - 700, abs=1)
    here = Descent(20_000, 300, guide=guide)                 # or by the place itself
    assert here.fly(2, place="Area18")["above_pad"] is True
    other = Descent(20_000, 300, guide=guide)
    other.fly(1, quantum="TRAVELING", to="Lorville")
    other.altitude = 20_000
    assert other.fly(2)["above_pad"] is False


def test_a_landing_in_the_wild_teaches_no_pad():
    f = Descent(1_000, 30, ground=700.0)
    land_at(f, zone=False)
    assert f.learned == 0 and f.guide.to_json()["pads_m"] == {}


def test_starting_the_app_on_a_pad_teaches_nothing():
    f = Descent(700, 0, ground=700.0)
    f.fly(2, landed=True, place="Area18", zone=True)
    assert f.learned == 0


@pytest.mark.parametrize("pads", [3, {"Area18": "x"}, {"Area18": 900_000.0}, {"Area18": True}])
def test_bad_pad_altitudes_are_ignored(pads):
    guide = LandingGuide()
    guide.merge_json({"pads_m": pads})
    assert guide.to_json()["pads_m"] == {}


@pytest.mark.parametrize("share, path", [(0.4, "slow"), (0.8, "on"), (1.0, "on"), (1.15, "fast"), (3.0, "over")])
def test_the_descent_grades_speed_and_descent_rate_apart(share, path):
    from scfm.landing import DESCENT_SINK, _grade, safe_speed, target_speed
    target, limit = target_speed(8000, DEFAULT_BRAKE), safe_speed(8000, DEFAULT_BRAKE)
    assert _grade(share * target, target, limit) == path
    assert _grade(share * target * DESCENT_SINK, target * DESCENT_SINK, limit * DESCENT_SINK) == path


def test_the_descent_says_how_fast_to_sink():
    from scfm.landing import DESCENT_SINK, _Descent, target_speed
    guide = _Descent()
    def at(speed, sink):
        view = CockpitState(speed=known(speed), vertical_speed=known(-sink), altitude=known(8000.0))
        guide.observe(ShipState(), view, DEFAULT_BRAKE, 0, 0.0)
        return guide.observe(ShipState(), view, DEFAULT_BRAKE, 0, 2.0)
    target = target_speed(8000, DEFAULT_BRAKE)
    out = at(target, target * DESCENT_SINK)
    assert (out["now"], out["sink_now"]) == ("on", "on")
    assert out["sink_target_ms"] == pytest.approx(target * DESCENT_SINK, abs=0.1)
    assert (at(target, target)["now"], at(target, target)["sink_now"]) == ("on", "over")      # straight down
    shallow = at(target, target * 0.2)
    assert (shallow["now"], shallow["sink_now"]) == ("on", "slow")


def test_the_path_ahead_goes_on_as_the_ship_flies_now():
    steady = Flight(500, 30).fly(3)[-1]                             # same rate: straight down to the ground
    assert steady["ahead"][0] == [steady["height_m"], 30]
    assert steady["ahead"][-1] == [0, pytest.approx(30, abs=.2)]
    braking = Flight(500, 40).fly(3, brake=6)[-1]                   # 22 m/s left, lost at 6 m/s2: 40 m to a stop,
    height, rate = braking["height_m"], braking["descent_ms"]       # more when the braking eases off as it slows
    end = braking["ahead"][-1]
    assert end[1] == 0 and height - 2 * rate ** 2 / 12 < end[0] < height - rate ** 2 / 12
    speeds = [v for _, v in braking["ahead"]]
    assert speeds == sorted(speeds, reverse=True)
    falling = Flight(500, 20).fly(3, brake=-4)[-1]                  # not braking at all, and gaining speed
    assert falling["ahead"][-1][0] == 0
    assert falling["ahead"][-1][1] == pytest.approx((falling["descent_ms"] ** 2 + 8 * falling["height_m"]) ** .5, abs=2)


def test_the_path_ahead_of_a_descent_counts_its_angle():
    """The speed is the total one, and only the descent rate uses up the height."""
    from scfm.landing import _ahead
    straight, slanted = _ahead(8000, 300, -10, 6), _ahead(8000, 300, -10, 6, share=.5)
    assert straight[-1][1] == slanted[-1][1] == 0
    assert 8000 - slanted[-1][0] == pytest.approx((8000 - straight[-1][0]) / 2, abs=1)
    assert _ahead(8000, 300, 0, 6)[-1] == [0, 300]
    assert _ahead(100, 0, 0, 6) == [] and _ahead(100, 5, -1, 6, share=0) == []


@pytest.mark.parametrize("start", [8000, 400, 66, 20, 3])
def test_a_pilot_on_the_green_line_sees_the_path_ahead_lie_on_it_down_to_the_ground(start):
    """The line eases its braking off near the ground, so the path ahead must too (user, 2026-12-24)."""
    f = Flight(start, target_speed(start, DEFAULT_BRAKE))
    f.guide = LandingGuide(fixed_brakes=True)
    if start > 2000:
        from scfm.landing import MARGIN, REACTION_S, _ahead
        ease = MARGIN * DEFAULT_BRAKE * REACTION_S
        path = _ahead(start, f.descent, -MARGIN * DEFAULT_BRAKE * f.descent / (f.descent + ease), DEFAULT_BRAKE)
        assert path[-1][0] == 0
        assert all(v == pytest.approx(target_speed(h, DEFAULT_BRAKE), abs=.3) for h, v in path)
        return
    f.height = start + 80                                  # from a little higher, and down along the line
    seen = []
    while f.height > 1:
        f.descent = target_speed(f.height, DEFAULT_BRAKE)
        f.height -= f.descent * DT
        out = f.frame()
        if out and f.height <= start:
            seen.append(out)
    assert seen
    for out in seen:
        assert out["path"] == "on" and out["ahead"][-1][0] == 0, out
        for h, v in out["ahead"]:
            assert v == pytest.approx(target_speed(h, DEFAULT_BRAKE), abs=max(.8, .03 * out["descent_ms"])), (out["height_m"], h)


def test_the_path_ahead_forgets_a_hard_braking_once_it_is_over():
    f = Flight(600, 100)
    f.fly(1)
    f.fly(1.6, brake=40)
    f.descent = target_speed(f.height, DEFAULT_BRAKE)               # back on the line, and flown from there
    out = []
    for _ in range(round(1.2 / DT)):
        f.descent = target_speed(f.height, DEFAULT_BRAKE)
        f.height -= f.descent * DT
        out.append(f.frame())
    assert out[-1]["now"] == out[-1]["path"] == "on"
    assert out[-1]["ahead"][-1][0] < 5


@pytest.mark.parametrize("step", [0.1, 0.2, 0.21, 0.27, 0.33])
def test_the_change_of_braking_never_leaves_the_trend_without_an_answer(step):
    """Frames come unevenly: too few fresh ones would read as no braking, and the path would drop straight down."""
    from scfm.landing import _Trend
    trend, speed, rates = _Trend(), 150.0, []
    for i in range(round(6 / step)):
        speed -= (40 if i * step < 3 else 3) * step
        rates.append((i * step, trend.feed(speed, i * step, DEFAULT_BRAKE)))
    assert all(rate < -1 for t, rate in rates if t > 1), rates
    assert rates[-1][1] == pytest.approx(-3, abs=.5)


def test_a_small_wobble_of_the_speed_does_not_bend_the_path_ahead():
    f, out = Flight(1500, 60), None
    f.fly(2)
    for i in range(20):
        f.descent = 60 + (.2 if i % 2 else -.2)
        out = f.fly(DT)[-1]
    assert out["ahead"][-1] == [0, pytest.approx(out["descent_ms"], abs=.3)]


def test_every_curve_comes_with_the_path_ahead():
    down = Descent(30_000, 540).fly(2)
    assert down["ahead"][0] == [down["height_m"], pytest.approx(540, abs=1)] and down["ahead"][-1][0] == 0
    assert "way_back" not in down


def test_the_word_says_where_the_path_ahead_leads_not_where_the_ship_is():
    target = target_speed(400, DEFAULT_BRAKE)
    def at_400(share, brake):
        f = Flight(400 + share * target * 2.5, share * target)     # about 400 m left at the end
        f.descent += 2.5 * brake
        f.height += 1.25 * 2.5 * brake
        return f.fly(2.5, brake=brake)[-1]
    coasting = at_400(1.0, 0)                                       # right now, but not braking
    assert (coasting["now"], coasting["path"]) == ("on", "fast")
    planned = at_400(1.0, 4)
    assert (planned["now"], planned["path"]) == ("on", "on")
    late = at_400(1.2, 9)                                           # too fast still, and coming back to the line
    assert (late["now"], late["path"]) == ("fast", "on")
    early = at_400(1.0, 14)                                         # braking so hard that it stops far too high
    assert (early["now"], early["path"]) == ("on", "slow")


@pytest.mark.parametrize("share, word", [(0.7, "slow"), (0.9, "slow"), (0.97, "on"), (1.0, "on"), (1.04, "on"),
                                         (1.1, "fast")])
def test_on_path_is_said_only_when_the_path_ahead_meets_the_green_line(share, word):
    """In the corridor is not enough: the point ahead must be on the line itself (user, 2026-12-24)."""
    from scfm.landing import LOOK_AHEAD
    height, target = 400, target_speed(400 * (1 - LOOK_AHEAD), DEFAULT_BRAKE)
    speed = share * target
    out = Flight(height + 2.5 * speed, speed).fly(2.5)[-1]          # coasting: the same speed at the point ahead
    assert out["height_m"] == pytest.approx(height, abs=1)
    assert out["path"] == word
    assert out["now"] == "on" or share < 0.75                       # the colours still say the corridor


def test_a_descent_says_on_path_only_on_the_line_too():
    from scfm.landing import LOOK_AHEAD
    target = target_speed(20_000 * (1 - LOOK_AHEAD), DEFAULT_BRAKE)
    def at(share):
        v = share * target
        out = Descent(20_000 + v * 1.4, v).fly(2)
        return out["path"], out["sink_path"]
    assert at(1.0) == ("on", "on")
    assert at(0.85) == ("slow", "slow")


def test_a_descent_grades_both_path_words_ahead():
    target = target_speed(20_000, DEFAULT_BRAKE)
    out = Descent(20_000 + target * 1.4, target).fly(2)
    assert out["now"] == "on" and out["path"] in ("fast", "over") and out["sink_path"] in ("fast", "over")


def test_a_guide_with_fixed_brakes_neither_learns_nor_loads_them():
    guide = LandingGuide(fixed_brakes=True)
    guide.merge_json({"ships": {SHIP: {"brake_ms2": 20.0, "samples": 3}}, "pads_m": {"Area18": 240.0}})
    f = Flight(1500, 150)
    f.guide = guide
    brake_and_land(f, 20)
    assert guide.brake() == (DEFAULT_BRAKE, 0) and guide.to_json()["pads_m"] == {"Area18": 240.0}


# ---- a planet without an altitude: the air tells the height (Lorville, 2026-12-30) ----

class Air:
    """A way down to Lorville as the game sends it: no altitude, a radar altitude only near the ground."""
    def __init__(self, height, sink, to="Lorville", gear="RETRACTED", places=("Stanton System", "Hurston", "Lorville")):
        self.guide, self.t, self.height, self.sink, self.to, self.gear = LandingGuide(), 0.0, height, sink, to, gear
        self.places = places

    def fly(self, seconds, landed=False, zone=True, indoors=False, radar=None, quantum="IDLE"):
        for _ in range(round(seconds / DT)):
            self.height -= self.sink * DT
            thin = next((d / 1000 for d in range(2040, 1000, -1) if (air.height(("Hurston",), d / 1000) or -1e9) >= self.height), 1.0)
            self.guide.observe(
                ShipState(is_landed=known(landed), gear=known(self.gear), radar_altitude=known(radar),
                          quantum_state=known(quantum), quantum_destination=known(self.to)),
                CockpitState(location_hierarchy=known(self.places), speed=known(abs(self.sink)),
                             vehicle_class_name=known(SHIP), vertical_speed=known(-self.sink), armistice_zone=known(zone),
                             atmospheric_density=known(air.INDOORS if indoors else thin)), self.t)
            self.t += DT
        return self.guide.status()


def test_lorville_is_a_landing_not_a_station():
    out = Air(8000, 80).fly(3)
    assert (out["mode"], out["phase"], out["above_pad"]) == ("ground", "descent", True)
    assert out["height_m"] == pytest.approx(7760, abs=40)


def test_the_final_goes_on_over_the_pad_while_the_radar_sees_nothing():
    f = Air(2300, 60)
    f.fly(2)
    out = f.fly(8)
    assert (out["phase"], out["above_pad"]) == ("final", True) and out["height_m"] == pytest.approx(1700, abs=40)
    f.height, f.sink, f.gear = 60, 8, "DEPLOYED"
    f.fly(1)
    assert f.fly(1, radar=44.0)["above_pad"] is False        # the radar, once it sees the ground, is the one that counts


def test_too_fast_over_the_pad_is_pull_up():
    f = Air(2100, 150)
    f.fly(2)
    assert f.fly(10)["pull_up"] is True


def test_in_lorville_s_hangar_the_landing_goes_on():
    f = Air(60, 8, gear="DEPLOYED")
    f.fly(2)
    out = f.fly(1, indoors=True, zone=False, radar=20.0)
    assert out["mode"] == "ground" and out["height_m"] <= 20


def test_taking_off_from_lorville_shows_no_approach():
    f = Air(0, 0, gear="DEPLOYED")
    f.fly(1, landed=True, indoors=True, zone=False, radar=1.0)
    f.sink = -5
    assert f.fly(5, indoors=True, zone=False, radar=10.0) is None
    f.sink = -60
    assert f.fly(2) is None
    f.gear = "RETRACTED"
    assert f.fly(20) is None


def test_another_planet_without_an_altitude_has_the_radar_alone():
    f = Air(1000, 40, to="Area18", places=("Stanton System", "ArcCorp", "Area18"), gear="DEPLOYED")
    assert f.fly(1) is None
    out = f.fly(2, radar=300.0)
    assert (out["mode"], out["phase"], out["above_pad"]) == ("ground", "final", False)


# ---- stations: first visit, and the way out ----

def test_leaving_a_station_s_hangar_into_its_zone_is_not_an_approach():
    f = Station(0)                                           # Baijini Point, 2026-12-30: no armistice zone inside
    f.fly(1, landed=True, gear="DEPLOYED")
    f.speed = 30
    assert f.fly(5, gear="DEPLOYED") is None
    assert f.fly(5, zone=True) is None
    f.speed = 400
    assert f.fly(20, zone=True) is None
    f.fly(1)
    assert f.fly(1, zone=True)["mode"] == "station"          # back from a real way out


def test_a_first_visit_counts_the_usual_way_from_the_end_of_the_jump():
    f = Station(500)
    f.fly(1, quantum="TRAVELING", remaining=2_000.0)
    out = f.fly(10)
    assert out["estimated"] is True and out["distance_m"] == pytest.approx(18_000, abs=100)
    assert "distance_m" not in (f.fly(35) or {})


@pytest.mark.parametrize("left, planet", [(9_000_000.0, False), (2_000.0, True), (None, False)])
def test_no_usual_way_after_a_jump_given_up_or_to_a_planet(left, planet):
    f = Station(500)
    f.guide.is_planet = lambda name: planet
    f.fly(1, quantum="TRAVELING", remaining=left)
    assert f.fly(10) is None


def test_a_jump_to_a_gateway_is_no_approach():
    f = Station(500)
    f.fly(1, quantum="TRAVELING", remaining=2_000.0, to="Pyro Gateway")
    assert f.fly(10, place="Pyro Gateway") is None
