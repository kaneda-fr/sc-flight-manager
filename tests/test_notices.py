"""What Game.log announces and telemetry does not: ship delivery, restricted area, impound."""
import pytest

from scfm.gamelog.notices import Notices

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
        "ship": None, "restricted": False, "impounded": "Trespassing (Second Degree)"}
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
    assert log.n.status(3) == {"ship": None, "restricted": False, "impounded": None}
    log.n.line("not a log line", 4)
    log(5, '<UpdateNotificationItem> Notification "Restricted Area - Vehicles Will Be Impounded: " [44], Action: Next')
    assert log.n.status(5)["restricted"] is False


def test_the_core_publishes_them_from_new_lines_only():
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    hub, now = StatusHub(), [100.0]
    core = Core(hub, cargo_table={}, clock=lambda: now[0])
    core.on_link("live")
    assert hub.snapshot()["notices"] == {"ship": None, "restricted": False, "impounded": None}
    core.replay_gamelog('<2026-12-27T14:46:39.1Z> [Notice] <SHUDEvent_OnNotification> Added notification '
                        '"Vehicle Impounded: Trespassing: " [49] to queue. New queue size: 5')
    core.refresh()
    assert hub.snapshot()["notices"]["impounded"] == "Trespassing"
    now[0] += 61
    core.refresh()
    assert hub.snapshot()["notices"]["impounded"] is None
