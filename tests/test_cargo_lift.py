"""The freight elevator the player uses and the cargo called up, from Game.log. Times and lines from two real runs."""
import asyncio

import pytest

from scfm.gamelog.cargo_lift import CargoLift, load_calls, save_calls

M, OTHER = "cbc08000-0000-4000-8000-000000000001", "cbc08000-0000-4000-8000-000000000002"
MEDIUM, LARGE = "FreightElevator_Util_HangarMedium_Nyx", "FreightElevator_Util_HangarLarge_Nyx"


class Log:
    def __init__(self, lift=None):
        self.c = lift or CargoLift()

    def __call__(self, clock, text, live=True):
        h, m, s = clock.split(":")
        now = int(h) * 3600 + int(m) * 60 + int(s)
        self.c.line(f"<2026-12-28T{clock}.000Z> [Notice] {text} [Team_CoreGameplayFeatures][Cargo]", now, live)
        return self.c.status(now)

    def kiosk(self, clock, **kw):
        return self(clock, "<InventoryManagement> Freight Inventory Grid InventoryDataRequest Successful for Player[x] "
                           "Inventory[x:Location:1] Inventory Result Item Count:[186].", **kw)

    def call(self, clock, hangar="HangarMedium", **kw):
        return self(clock, "<CEntityComponentFreightElevatorUIProvider::FillUnstowRequest> [FreightElevatorKioskUIProvider] "
                           f"FreightElevatorKiosk_FreightElevator_Nyx_{hangar}[1] - Processed bindings into transfer request - "
                           "Entities: 0, Location: 1 - RequestId: 2, ItemBank: 0", **kw)

    def pickup(self, clock, state, mission=M, objective="pickup_1f934_0", **kw):
        return self(clock, f"<ObjectiveUpserted> Received ObjectiveUpserted push message for: mission_id {mission} - "
                           f"objective_id {objective} - state MISSION_OBJECTIVE_STATE_{state} - created 0 - flags=ShowInLog|", **kw)

    def lift(self, clock, state, name=f"LoadingPlatformManager_{MEDIUM}", **kw):
        return self(clock, "<CSCLoadingPlatformManager::OnLoadingPlatformStateChanged> [Loading Platform] Loading Platform "
                           f"Manager [{name}] Platform state changed to {state}", **kw)["lift"]


def test_the_elevator_is_followed_from_the_kiosk():
    log = Log()
    assert log.kiosk("17:34:38") == {"lift": None, "loading": False, "calls": {}}
    assert log.lift("17:34:39", "ClosingFrontGate") == "lowering"
    assert log.lift("17:34:41", "LoweringPlatform") == "lowering"
    assert log.lift("17:34:46", "ClosedIdle") == "down"
    log.call("17:35:38")
    assert log.lift("17:35:42", "RaisingPlatform") == "raising"
    assert log.lift("17:35:48", "OpeningFrontGate") == "raising"
    assert log.lift("17:35:50", "OpenIdle") == "up"


def test_a_ground_base_names_its_elevator_with_a_number_only():
    log, name = Log(), "LoadingPlatformManager-001"
    log.kiosk("17:57:38")
    assert log.lift("17:57:39", "RaisingPlatform", name) == "raising"
    log.lift("17:57:44", "OpeningFrontGate", name)
    assert log.lift("17:57:46", "OpenIdle", name) == "up"
    log.kiosk("18:00:17")
    assert log.lift("18:00:21", "ClosingFrontGate", name) == "lowering"
    log.lift("18:00:24", "LoweringPlatform", name)
    assert log.lift("18:00:31", "ClosedIdle", name) == "down"


def test_other_players_and_ship_elevators_are_ignored():
    log = Log()
    assert log.lift("17:30:22", "RaisingPlatform", f"LoadingPlatformManager_{LARGE}") is None   # no kiosk used
    log.kiosk("17:34:38")
    assert log.lift("17:34:39", "LoweringPlatform", "LoadingPlatformManager_ShipElevator_HangarXLTop_Nyx") is None
    log.lift("17:34:40", "LoweringPlatform")
    assert log.lift("17:34:41", "OpenIdle") == "lowering"                       # a namesake: ours cannot open now
    assert log.lift("17:34:42", "ClosedIdle", f"LoadingPlatformManager_{LARGE}") == "lowering"
    log.call("17:35:38")
    assert log.lift("17:35:39", "RaisingPlatform", f"LoadingPlatformManager_{LARGE}") == "lowering"  # not that kiosk's hangar
    assert log.lift("17:35:42", "RaisingPlatform") == "raising"


def test_a_move_long_after_the_kiosk_is_not_ours():
    log = Log()
    log.kiosk("17:34:38")
    assert log.lift("17:34:45", "LoweringPlatform") is None


def test_an_old_elevator_state_is_dropped():
    log = Log()
    log.kiosk("17:34:38")
    log.lift("17:34:39", "LoweringPlatform")
    at = 17 * 3600 + 34 * 60 + 39
    assert log.c.status(at + 1199)["lift"] == "lowering"
    assert log.c.status(at + 1201)["lift"] is None


def test_each_call_counts_until_all_the_cargo_is_called():
    log = Log()
    log.call("17:35:38")
    assert log.pickup("17:35:39", "INPROGRESS")["calls"] == {M: {"loads": 1, "all": False}}
    log.call("17:38:46")
    assert log.pickup("17:38:46", "INPROGRESS")["calls"] == {M: {"loads": 2, "all": False}}
    log.call("17:44:21")
    assert log.pickup("17:44:21", "COMPLETED")["calls"] == {M: {"loads": 3, "all": True}}


def test_one_call_can_serve_two_contracts():
    log = Log()
    log.call("17:35:38")
    log.pickup("17:35:39", "INPROGRESS")
    assert log.pickup("17:35:39", "COMPLETED", OTHER)["calls"] == {
        M: {"loads": 1, "all": False}, OTHER: {"loads": 1, "all": True}}


@pytest.mark.parametrize("clock, objective", [("17:36:30", "pickup_1f934_0"), ("17:35:39", "dropoff_1f934_0")])
def test_an_objective_the_kiosk_did_not_move_is_not_a_load(clock, objective):
    log = Log()
    log.call("17:35:38")
    assert log.pickup(clock, "COMPLETED", objective=objective)["calls"] == {}


def test_the_end_of_the_mission_forgets_its_loads():
    log = Log()
    log.call("17:35:38")
    log.pickup("17:35:39", "COMPLETED")
    assert log("18:04:29", f"<MissionEnded> Received MissionEnded push message for: mission_id {M} - "
                           "mission_state MISSION_STATE_COMPLETED")["calls"] == {}


def test_a_crash_keeps_the_loads_and_lines_read_again_do_not_count_twice(tmp_path):
    log, path = Log(), tmp_path / "loads.json"
    log.call("17:35:38")
    log.pickup("17:35:39", "INPROGRESS")
    asyncio.run(save_calls(log.c, path))
    log.c.new_log()                                             # the game started again: another Game.log
    assert log.c.status(0)["calls"] == {M: {"loads": 1, "all": False}}

    again = CargoLift()                                         # SCFM started again too, and reads the log from its start
    asyncio.run(load_calls(again, path))
    log = Log(again)
    log.call("17:35:38", live=False)
    assert log.pickup("17:35:39", "INPROGRESS", live=False)["calls"] == {M: {"loads": 1, "all": False}}
    log.call("17:44:21")
    assert log.pickup("17:44:21", "COMPLETED")["calls"] == {M: {"loads": 2, "all": True}}


def test_old_lines_do_not_move_the_elevator():
    log = Log()
    log.kiosk("17:34:38", live=False)
    assert log.lift("17:34:39", "LoweringPlatform", live=False) is None


@pytest.mark.parametrize("text", ["", "[]", "{", '{"calls": 3}', '{"calls": {"x": {"at": "no", "all": 1}, "y": 2}}'])
def test_a_damaged_file_is_ignored(tmp_path, text):
    path, lift = tmp_path / "loads.json", CargoLift()
    path.write_text(text)
    asyncio.run(load_calls(lift, path))
    assert lift.status(0) == {"lift": None, "loading": False, "calls": {}}


def test_the_core_publishes_and_saves_it(tmp_path):
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    hub, path = StatusHub(), tmp_path / "loads.json"

    async def run():
        core = Core(hub, cargo_table={}, clock=lambda: 100.0, loads_path=path)
        core.on_link("live")
        assert hub.snapshot()["cargo_lift"] == {"lift": None, "loading": False, "calls": {}}
        log = Log()
        log.c.line = lambda line, now, live: core.replay_gamelog(line)
        log.call("17:35:38")
        log.pickup("17:35:39", "INPROGRESS")
        log.lift("17:35:42", "RaisingPlatform")
        core.refresh()
        assert hub.snapshot()["cargo_lift"] == {"lift": "raising", "loading": True, "calls": {M: {"loads": 1, "all": False}}}
        for _ in range(100):
            if path.exists():
                break
            await asyncio.sleep(.01)
        await core.reset_missions()
        core.refresh()
        assert hub.snapshot()["cargo_lift"] == {"lift": None, "loading": False, "calls": {}}
    asyncio.run(run())
    assert M in path.read_text() or '"calls": {}' in path.read_text()


def test_the_elevator_stays_behind_when_the_ship_leaves_not_when_it_hops_in_the_hangar():
    from phase_a_schema import frame, make_pool, vehicle
    from scfm.core import Core
    from scfm.ui.server import StatusHub
    hub, pool, now = StatusHub(), make_pool(), [100.0]
    core = Core(hub, cargo_table={}, clock=lambda: now[0])
    core.on_link("live")
    log = Log()
    log.c.line = lambda line, clock, live: core.replay_gamelog(line)
    log.call("17:44:21")
    log.pickup("17:44:21", "COMPLETED")
    log.lift("17:44:25", "RaisingPlatform")
    # the real run: 64 s in the air to put the ship by the elevator, between two loads
    for at, landed, lift in ((100, True, "raising"), (110, False, "raising"), (174, True, "raising"),
                             (200, False, "raising"), (319, False, "raising"), (321, False, None), (400, True, None)):
        now[0] = at
        core.on_frame(frame(pool, vehicle(flight_state={"is_landed": landed})))
        assert hub.snapshot()["cargo_lift"] == {"lift": lift, "loading": bool(lift), "calls": {M: {"loads": 1, "all": True}}}, at
