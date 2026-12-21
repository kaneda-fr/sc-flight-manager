"""WP5: Core follows the last ship, runs cargo and mission-type operations, and saves them."""
import asyncio
import json

import pytest

from phase_a_schema import frame, make_pool
from scfm.cargo import CargoUnavailable
from scfm.core import Core
from scfm.mission import MissionUnavailable
from scfm.ui.server import StatusHub

POOL = make_pool()
TABLE = {"DRAK_Cutlass_Black": 46}


def ship_frame(class_name="DRAK_Cutlass_Black", name="Drake Cutlass Black", **extra):
    return frame(POOL, {"vehicle": {"state": {"class_name": class_name, "name": name}}, **extra})


def contract_frame(title="Haul cargo", contract_id="c1"):
    return {"actor": {"state": {"tracked_contract": {"revision": 1, "details": {
        "title": title, "contract_id": contract_id}}}}}


def make(tmp_path=None, **kw):
    hub = StatusHub()
    core = Core(hub, cargo_table=TABLE, clock=lambda: 0.0,
                cargo_path=tmp_path / "cargo.json" if tmp_path else None,
                mission_path=tmp_path / "missions.json" if tmp_path else None, **kw)
    core.on_link("live")
    return hub, core


def test_cargo_is_published_as_none_until_a_ship_is_known():
    hub, core = make()
    assert hub.snapshot()["cargo"] is None
    with pytest.raises(CargoUnavailable):
        asyncio.run(core.cargo_op("load", 5))


def test_cargo_follows_the_ship_in_the_frames():
    hub, core = make()
    core.on_frame(ship_frame())
    cargo = hub.snapshot()["cargo"]
    assert cargo["class_name"] == "DRAK_Cutlass_Black" and cargo["capacity_scu"] == 46
    assert cargo["capacity_source"] == "table" and cargo["loaded_scu"] == 0
    core.on_frame(ship_frame("MISC_Freelancer", "Freelancer"))
    assert hub.snapshot()["cargo"]["class_name"] == "MISC_Freelancer"
    assert hub.snapshot()["cargo"]["capacity_scu"] is None


def test_the_hold_survives_getting_out_of_the_ship():
    hub, core = make()
    core.on_frame(ship_frame())
    asyncio.run(core.cargo_op("load", 10))
    core.on_frame(frame(POOL, {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT"}}}))
    assert hub.snapshot()["cargo"]["loaded_scu"] == 10


def test_ops_publish_and_log_the_location(tmp_path):
    hub, core = make(tmp_path)
    core.on_frame(ship_frame(actor={"state": {"location": {"hierarchy": [
        {"display_name": "Stanton"}, {"display_name": "Lorville"}]}}}))
    result = asyncio.run(core.cargo_op("load", 12))
    assert result["loaded_scu"] == 12 and hub.snapshot()["cargo"] == result
    assert result["log"][-1]["where"] == "Lorville" and result["log"][-1]["delta"] == 12
    assert asyncio.run(core.cargo_op("unload", 2))["loaded_scu"] == 10
    assert asyncio.run(core.cargo_op("set_loaded", 40))["loaded_scu"] == 40
    assert asyncio.run(core.cargo_op("set_capacity", 30))["over_capacity"] is True
    assert asyncio.run(core.cargo_op("clear_capacity", None))["capacity_source"] == "table"


def test_bad_input_is_a_value_error():
    _, core = make()
    core.on_frame(ship_frame())
    for op, scu in (("explode", 1), ("load", -1), ("load", "x"), ("load", None), ("load", True)):
        with pytest.raises(ValueError):
            asyncio.run(core.cargo_op(op, scu))


def test_cargo_is_saved_and_restored(tmp_path):
    hub, core = make(tmp_path)
    core.on_frame(ship_frame())
    asyncio.run(core.cargo_op("load", 7))
    assert json.loads((tmp_path / "cargo.json").read_text())["ships"]["DRAK_Cutlass_Black"]["loaded_scu"] == 7
    hub2, core2 = make(tmp_path)
    asyncio.run(core2.load_state())
    assert hub2.snapshot()["cargo"]["loaded_scu"] == 7          # last ship, before any frame
    core2.on_frame(ship_frame())
    assert hub2.snapshot()["cargo"]["loaded_scu"] == 7


def test_load_state_with_no_files_keeps_things_empty(tmp_path):
    hub, core = make(tmp_path)
    asyncio.run(core.load_state())
    assert hub.snapshot()["cargo"] is None


def test_load_state_keeps_the_ship_already_seen(tmp_path):
    hub, core = make(tmp_path)
    core.on_frame(ship_frame())
    asyncio.run(core.load_state())
    assert hub.snapshot()["cargo"]["class_name"] == "DRAK_Cutlass_Black"


def contract_type(hub):
    return hub.snapshot()["cockpit"]["values"]["tracked_contract"]


def test_mission_type_override_is_applied_published_and_saved(tmp_path):
    hub, core = make(tmp_path)
    core.on_frame(frame(POOL, contract_frame("Mission X")))
    assert contract_type(hub)["type"] == "other"
    out = asyncio.run(core.set_mission_type("mining"))
    assert out == {"type": "mining", "type_source": "override"}
    assert contract_type(hub)["type"] == "mining" and contract_type(hub)["type_source"] == "override"
    assert json.loads((tmp_path / "missions.json").read_text())["overrides"] == {"c1": "mining"}
    hub2, core2 = make(tmp_path)
    asyncio.run(core2.load_state())
    core2.on_frame(frame(POOL, contract_frame("Mission X")))
    assert contract_type(hub2)["type"] == "mining"
    out = asyncio.run(core2.set_mission_type(None))
    assert out == {"type": "other", "type_source": "default"}


def test_mission_type_errors():
    hub, core = make()
    with pytest.raises(MissionUnavailable):
        asyncio.run(core.set_mission_type("cargo"))
    core.on_frame(frame(POOL, contract_frame()))
    with pytest.raises(ValueError):
        asyncio.run(core.set_mission_type("bogus"))
