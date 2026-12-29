"""Which ground base the ship stands at: the telemetry stops at the planet (scfm/base_place.py)."""
import pytest
from test_jump_eta import NAV, SHIP, q, seconds
from test_quantum_target import base, select

from scfm.base_place import HOP_S, REACH_S, BasePlace
from scfm.jump_eta import JumpEta

MOON = ["Nyx System", "Nyx", "Nyx I"]
ARRIVED = NAV.format("Quantum Drive Arrived - Arrived at Final Destination", "OnQuantumDriveArrived|Quantum Drive has arrived at final destination")


class Trip:
    def __init__(self, surface=True, named=True):
        self.eta, self.place, self.now = JumpEta(), BasePlace(), 1000.0
        select(self.eta, 22, surface=surface)
        if named:
            base(self.eta, 22, "Demo Hub")

    def fly(self, arrived=True, state_first=True):
        self.eta.observe(q(), SHIP)
        self.eta.observe(q("TRAVELING", 17.85, seconds(17.85)), SHIP)
        self.see(traveling=True)
        if state_first:
            self.eta.observe(q("COOLDOWN"), SHIP)
        if arrived:
            self.eta.line(ARRIVED)
        self.eta.observe(q("COOLDOWN"), SHIP)
        return self

    def see(self, landed=False, after=1, traveling=False, places=MOON):
        self.now += after
        self.place.observe(self.eta.take_arrival(), landed, traveling, places, self.now)
        return self.place.name(self.eta.place_name)


@pytest.mark.parametrize("state_first", [True, False])
def test_landing_after_the_jump_is_at_the_base_and_stays_so_on_foot(state_first):
    trip = Trip().fly(state_first=state_first)
    assert trip.see() is None                               # still in the air
    assert trip.see(landed=True, after=200) == "Demo Hub"
    assert trip.see(landed=None, after=5000) == "Demo Hub"  # out of the seat
    assert trip.see(landed=True) == "Demo Hub"


def test_nothing_without_a_confirmed_arrival_at_a_base():
    for trip in (Trip().fly(arrived=False), Trip(surface=False).fly()):
        trip.see()
        assert trip.see(landed=True) is None


def test_nothing_when_the_landing_comes_too_late():
    trip = Trip().fly()
    trip.see()
    assert trip.see(landed=True, after=REACH_S + 1) is None


def test_a_name_learned_after_the_landing_is_shown():
    trip = Trip(named=False).fly()
    trip.see()
    assert trip.see(landed=True) is None
    base(trip.eta, 22, "Demo Hub")
    assert trip.see(landed=True) == "Demo Hub"


def test_a_short_hop_stays_a_flight_away_does_not():
    trip = Trip().fly()
    trip.see(), trip.see(landed=True)
    assert trip.see(landed=False) is None
    assert trip.see(landed=True, after=HOP_S - 1) == "Demo Hub"
    trip.see(landed=False)
    assert trip.see(landed=True, after=HOP_S + 1) is None


@pytest.mark.parametrize("change", [{"traveling": True}, {"places": ["Nyx System", "Nyx", "Levski"]}])
def test_another_jump_or_place_ends_it(change):
    trip = Trip().fly()
    trip.see(), trip.see(landed=True)
    assert trip.see(landed=None, **change) is None
    assert trip.see(landed=True) is None


def test_an_unknown_place_ends_nothing():
    trip = Trip().fly()
    trip.see(), trip.see(landed=True)
    assert trip.see(landed=None, places=None) == "Demo Hub"


def test_an_arrival_read_from_an_old_log_does_not_count():
    trip = Trip()
    trip.eta.line(ARRIVED, live=False)
    trip.see()
    assert trip.see(landed=True) is None


def test_the_core_publishes_the_base():
    from scfm.mock.schema import frame, make_pool
    from tests.test_core_wp48 import make
    pool = make_pool()
    hub, core, now = make()

    def tick(state="IDLE", landed=False):
        now[0] += 1
        travel = {"state": "QUANTUM_TRAVEL_STATE_" + state, "calibration_ratio": 0}
        if state == "TRAVELING":
            travel.update(remaining_distance_m=17.85e9, eta_seconds=seconds(17.85))
        core.on_frame(frame(pool, {"vehicle": {"state": {
            "class_name": SHIP, "flight": {"state": {"is_landed": landed}}, "quantum_travel": travel}}}))
        return hub.snapshot()["base"]

    class Lines:                                            # select() and base() speak to a JumpEta
        line = staticmethod(lambda text, live=True: core.replay_gamelog(text))

    assert tick() is None
    select(Lines, 22, surface=True)
    base(Lines, 22, "Demo Hub")
    tick(), tick("TRAVELING")
    core.replay_gamelog(ARRIVED)
    tick("COOLDOWN")
    assert tick() is None
    assert tick(landed=True) == "Demo Hub"
    core.replay_loop()
    assert tick(landed=True) is None
