"""The Hull's arms, told by Game.log: the telemetry never reports the Hull B's."""
import asyncio

from scfm.core import Core
from scfm.gamelog.arms import Arms
from scfm.ui.server import StatusHub
from tests.test_core_wp48 import make


def request(action, ship="MISC_Hull_B", vehicle=8004):
    return (f"<2026-12-29T16:11:58.415Z> [Notice] <Ship Transform Request> Interaction [{action}] sent by "
            f"FlightController: Controller_Flight_{ship}_{vehicle + 35}, Vehicle: {ship}_{vehicle}, Interactor: -, "
            "Locked: 0 [Team_CGP4][Ifcs]")


def spawn(vehicle):
    return ("<2026-12-29T17:00:00.000Z> [Notice] <CEntityComponentShipListProvider::SetVehicleSpawningInformations> "
            f"SetVehicleSpawningInformations - VehicleEntityId: [{vehicle}], LandingArea: -'s")


def test_the_last_request_of_a_ship_stands():
    arms = Arms()
    assert arms.status() == {}
    arms.line(request("TransformDeploy"))
    assert arms.status() == {"MISC_Hull_B": "extended"}
    arms.line(request("TransformDeploy", "MISC_Hull_C", 9001))
    arms.line(request("TransformRetract"))
    assert arms.status() == {"MISC_Hull_B": "retracted", "MISC_Hull_C": "extended"}
    arms.reset()
    assert arms.status() == {}


def test_other_lines_change_nothing():
    arms = Arms()
    arms.line(request("TransformDeploy"))
    for line in (request("SomethingElse"), "", "<Ship Transform Request>", "a line about MISC_Hull_B_8004"):
        arms.line(line)
    assert arms.status() == {"MISC_Hull_B": "extended"}


def test_a_ship_called_to_the_hangar_starts_unknown():
    arms = Arms()
    arms.line(request("TransformDeploy"))
    arms.line(spawn(7))                                     # another ship
    assert arms.status() == {"MISC_Hull_B": "extended"}
    arms.line(spawn(8004))
    assert arms.status() == {}


def test_the_core_publishes_them_without_ids_and_forgets_with_the_replay():
    hub, core, _ = make()
    core.refresh()
    assert hub.snapshot()["arms"] == {}
    core.replay_gamelog(request("TransformDeploy"))
    core.refresh()
    assert hub.snapshot()["arms"] == {"MISC_Hull_B": "extended"}
    core.replay_loop()
    core.refresh()
    assert hub.snapshot()["arms"] == {}


def test_a_request_written_before_scfm_started_counts_and_clear_keeps_it(tmp_path):
    exe = tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    log = tmp_path / "LIVE" / "Game.log"
    log.write_text(request("TransformDeploy") + "\n")
    hub = StatusHub()
    core = Core(hub, cargo_table={})
    core._exe = exe

    async def run():
        await core.poll_missions()
        core.refresh()
        assert hub.snapshot()["arms"] == {"MISC_Hull_B": "extended"}
        await core.reset_missions()
        core.refresh()
        assert hub.snapshot()["arms"] == {"MISC_Hull_B": "extended"}
        log.write_text("x\n")                               # the game was restarted
        await core.poll_missions()
        core.refresh()
        assert hub.snapshot()["arms"] == {}

    asyncio.run(run())
