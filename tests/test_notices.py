"""What Game.log announces and telemetry does not: ship delivery, restricted area, impound."""
import pytest

from scfm.gamelog.notices import Notices

QUIET = {"queue": None, "monitored": False, "destroyed": None, "claim": None}
SMALL, XL = "ShipElevator_HangarSmallFront_Nyx", "ShipElevator_HangarXLTop_Nyx"


class Log:
    def __init__(self):
        self.n = Notices()

    def __call__(self, second, text):
        self.n.line(f"<2026-12-27T14:{27 + second // 60:02d}:{second % 60:06.3f}Z> [Notice] {text}", second)
        return self.n.status(second)

    def request(self, second):
        return self(second, "<CEntityComponentShipListProvider::SetVehicleSpawningInformations> "
                            "SetVehicleSpawningInformations - VehicleEntityId: [1], LandingArea: -'s")

    def platform(self, second, state, name=SMALL):
        return self(second, "<CSCLoadingPlatformManager::OnLoadingPlatformStateChanged> [Loading Platform] Loading "
                            f"Platform Manager [LoadingPlatformManager_{name}] Platform state changed to {state} [Cargo]")

    def note(self, second, text):
        return self(second, f'<SHUDEvent_OnNotification> Added notification "{text}: " [44] to queue. New queue size: 1, '
                            "MissionId: [00000000-0000-0000-0000-000000000000], ObjectiveId: [] [Missions]")


STAGES = ("LoweringPlatform", "ClosingLoadingGate", "ClosedIdle", "OpeningLoadingGate", "RaisingPlatform")


def test_a_ship_delivery_is_followed_on_its_own_elevator():
    log = Log()
    assert log.request(1)["ship"] is None                       # nothing seen moving yet
    for i, state in enumerate(STAGES):
        assert log.platform(2 + 10 * i, state)["ship"] == {"state": "arriving", "stage": i + 1, "stages": 6}
        assert log.platform(3 + 10 * i, "OpenIdle", XL)["ship"]["state"] == "arriving"      # someone else's
    assert log.platform(56, "OpenIdle")["ship"] == {"state": "ready", "stage": 6, "stages": 6}
    assert log.n.status(56 + 89)["ship"]["state"] == "ready"
    assert log.n.status(56 + 91)["ship"] is None


def test_an_elevator_open_before_it_came_up_is_not_a_ready_ship():
    log = Log()
    log.request(1)
    log.platform(1, "LoweringPlatform")
    assert log.platform(40, "OpenIdle")["ship"]["state"] == "arriving"


def test_an_elevator_nobody_asked_for_or_that_stalls_says_nothing():
    log = Log()
    assert log.platform(2, "LoweringPlatform")["ship"] is None
    log.request(10)
    assert log.platform(14, "LoweringPlatform")["ship"] is None             # too late to be ours
    log.request(20)
    assert log.platform(20, "LoweringPlatform")["ship"]
    assert log.n.status(20 + 121)["ship"] is None


def test_a_new_request_starts_over():
    log = Log()
    log.request(1), log.platform(1, "LoweringPlatform"), log.platform(5, "RaisingPlatform")
    assert log.request(30)["ship"] is None
    assert log.platform(30, "LoweringPlatform", XL)["ship"]["stage"] == 1


def test_the_restricted_area_then_the_impound_with_its_reason():
    log = Log()
    assert log.note(1, "Entering Armistice Zone")["restricted"] is False
    assert log.note(2, "Restricted Area - Vehicles Will Be Impounded")["restricted"] is True
    assert log.n.status(200)["restricted"] is True
    log = Log()
    log.note(2, "Restricted Area - Vehicles Will Be Impounded")
    assert log.note(32, "Vehicle Impounded: Trespassing (Second Degree)") == {
        "ship": None, "restricted": False, "impounded": "Trespassing (Second Degree)", **QUIET}
    assert log.n.status(32 + 61)["impounded"] is None


@pytest.mark.parametrize("line", ['Added notification "Leaving Restricted Area: " [45] to queue.',
                                  'Added notification "Restricted Area'])      # its second line: "... relocated."
def test_out_of_the_restricted_area(line):
    log = Log()
    log.note(2, "Restricted Area - Vehicles Will Be Impounded")
    assert log(9, "<SHUDEvent_OnNotification> " + line)["restricted"] is False


def test_a_restricted_area_whose_end_is_never_said_does_not_stay_for_ever():
    log = Log()
    log.note(2, "Restricted Area - Vehicles Will Be Impounded")
    assert log.n.status(2 + 301)["restricted"] is False


def test_reset_and_other_lines():
    log = Log()
    log.note(2, "Restricted Area - Vehicles Will Be Impounded")
    log.n.reset()
    assert log.n.status(3) == {"ship": None, "restricted": False, "impounded": None, **QUIET}
    log.n.line("not a log line", 4)
    log(5, '<UpdateNotificationItem> Notification "Restricted Area - Vehicles Will Be Impounded: " [44], Action: Next')
    assert log.n.status(5)["restricted"] is False


def test_the_core_publishes_them_from_new_lines_only():
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    hub, now = StatusHub(), [100.0]
    core = Core(hub, cargo_table={}, clock=lambda: now[0])
    core.on_link("live")
    assert hub.snapshot()["notices"] == {"ship": None, "restricted": False, "impounded": None, **QUIET}
    core.replay_gamelog('<2026-12-27T14:46:39.1Z> [Notice] <SHUDEvent_OnNotification> Added notification '
                        '"Vehicle Impounded: Trespassing: " [49] to queue. New queue size: 5')
    core.refresh()
    assert hub.snapshot()["notices"]["impounded"] == "Trespassing"
    now[0] += 61
    core.refresh()
    assert hub.snapshot()["notices"]["impounded"] is None


# ---- WP48: hangar queue, monitored space, our ship destroyed, insurance claim ----

def queue(log, second, rest='<2026-12-27T14:27:00.000Z> Your place: 2. Max. estimated wait: 100.000000 s.: " [32] to queue. New queue size: 1'):
    log.n.line(f'<2026-12-27T14:27:00.000Z> [Notice] <SHUDEvent_OnNotification> Added notification "Joined hangar queue.', second)
    log.n.line(rest, second)
    return log.n.status(second)["queue"]


def test_the_hangar_queue_gives_the_place_and_ends_after_the_wait():
    log = Log()
    assert queue(log, 1) == {"place": 2, "wait_s": 100}
    assert log.n.status(1 + 129)["queue"] and log.n.status(1 + 131)["queue"] is None
    # no announced wait, and no time of its own on the line
    assert queue(log, 200, 'Your place: 1.: " [3] to queue.') == {"place": 1, "wait_s": None}
    assert log.n.status(200 + 119)["queue"] and log.n.status(200 + 121)["queue"] is None


def test_the_queue_ends_with_the_request_or_on_landing():
    log = Log()
    queue(log, 1)
    assert log.note(7, "Hangar Request Completed")["queue"] is None
    queue(log, 10)
    log.n.observe(False, None, False, 11)
    assert log.n.status(11)["queue"]
    log.n.observe(True, None, False, 12)
    assert log.n.status(12)["queue"] is None


def test_only_the_added_notification_starts_a_queue():
    log = Log()
    log(1, '<UpdateNotificationItem> Notification "Joined hangar queue.')
    log.n.line('Your place: 1. Max. estimated wait: 100.000000 s.: " [32], Action: Next', 1)
    log.n.line('    "Joined hangar queue.', 2)
    log.n.line('Your place: 1. Max. estimated wait: 100.000000 s.: " [32]', 2)
    assert log.n.status(2)["queue"] is None


def test_monitored_space_until_exit_jump_or_another_jurisdiction():
    log = Log()
    assert log.note(1, "Entered Monitored Space")["monitored"] is True
    assert log.note(2, "Exited Monitored Space")["monitored"] is False
    log.note(3, "Entered Monitored Space")
    log(4, '<UpdateNotificationItem> Notification "Exited Monitored Space: " [1], Action: Next')
    assert log.n.status(4)["monitored"]
    log.n.observe(None, "Ungoverned", True, 5)                      # the jump starts
    assert not log.n.status(5)["monitored"]
    log.note(6, "Entered Monitored Space")
    log.n.observe(None, None, False, 20)                            # unknown is not a change
    log.n.observe(None, "Ungoverned", False, 21)
    assert log.n.status(21)["monitored"]
    log.n.observe(None, "People's Alliance", False, 22)
    assert not log.n.status(22)["monitored"]


def test_the_jurisdiction_told_with_the_entry_does_not_end_it():
    log = Log()
    log.n.observe(None, "Ungoverned", False, 1)
    log.note(10, "Entered Monitored Space")
    log.n.observe(None, "People's Alliance", False, 10.5)
    assert log.n.status(11)["monitored"]


MINE, OTHER = "CRUS_Intrepid_1000000000001", "RSI_Meteor_1000000000002"


def destroyed(log, second, ship, reason="Collision"):
    name, _, number = ship.rpartition("_")
    log(second, f"<Vehicle Destroyed> Vehicle '{ship}' [{number}] class '{name}' (owner player [-], driver [0]) "
                f"destroyed: reason [{reason}] level [0] -> [2]")
    return log.n.status(second)["destroyed"]


def released(log, second, ship):
    number = ship.rpartition("_")[2]
    return log(second, "<Vehicle Control Flow> CVehicleMovementBase::ClearDriver: Local client node [-] releasing "
                       f"control token for '{ship}' [{number}]")["destroyed"]


def test_our_ship_destroyed_is_told_for_a_minute_others_never():
    log = Log()
    assert released(log, 1, MINE) is None
    assert destroyed(log, 5, OTHER) is None
    assert destroyed(log, 10, MINE) == "Collision"
    assert log.n.status(69)["destroyed"] and log.n.status(71)["destroyed"] is None


@pytest.mark.parametrize("ours", [
    f"<FatalCollision> Fatal Collision occured for vehicle {MINE} [Part: body, Pos: x: 1.0, PlayerPilot: 1] after hitting",
    f"<Vehicle Control Flow> CVehicleMovementBase::ClearDriver: Local client node [-] releasing control token for '{MINE}' [1000000000001]"])
def test_the_ship_can_be_known_as_ours_just_after(ours):
    log = Log()
    assert destroyed(log, 10, MINE) is None
    assert log(11, ours)["destroyed"] == "Collision"


def test_but_not_long_after_and_not_from_another_pilot():
    log = Log()
    destroyed(log, 10, MINE)
    assert released(log, 13, MINE) is None
    log = Log()
    log(1, f"<FatalCollision> Fatal Collision occured for vehicle {MINE} [Part: body, PlayerPilot: 0] after")
    assert destroyed(log, 2, MINE) is None
    released(log, 3, OTHER)
    log.n.reset()
    assert destroyed(log, 4, OTHER) is None                        # ids are forgotten


def test_an_insurance_claim_is_sent_then_accepted():
    log = Log()
    assert log(1, "<Claim request sent> Sending claim request [x] to server")["claim"] == "sent"
    assert log.n.status(30)["claim"] == "sent" and log.n.status(32)["claim"] is None
    log(40, "<Claim request sent> Sending claim request [x] to server")
    assert log(42, "<RmTokenResponseClaim> Received claim response [x] from server, result: Success")["claim"] == "accepted"
    assert log.n.status(101)["claim"] == "accepted" and log.n.status(103)["claim"] is None
    log(110, "<Claim request sent> Sending claim request [y] to server")
    assert log(111, "<RmTokenResponseClaim> Received claim response [y] from server, result: Failed")["claim"] is None
