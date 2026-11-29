import json

from scfm.schema.pool import load_pool, message_class
from scfm.telemetry.recording import Recorder, replay
from tests.schema_fixtures import make_files

POOL = load_pool(make_files())
Resp = message_class(POOL, "sc.game.telemetry.v1.TelemetryStreamResponse")


def test_round_trip(tmp_path):
    clock = iter([100.0, 100.0, 100.5, 102.0])
    path = tmp_path / "rec.jsonl"
    msgs = []
    for landed in (True, False, True):
        m = Resp()
        m.flight.is_landed = landed
        m.flight.gear = 3
        msgs.append(m)
    with Recorder(path, clock=lambda: next(clock)) as rec:
        for m in msgs:
            rec(m)
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [line["t"] for line in lines] == [0.0, 0.5, 2.0]
    assert lines[0]["frame"]["flight"]["gear"] == "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED"
    out = list(replay(path, POOL))
    assert [t for t, _ in out] == [0.0, 0.5, 2.0]
    assert [m for _, m in out] == msgs


def test_flt_max_survives_a_round_trip(tmp_path):
    """The game sends FLT_MAX for "no reading" (§2.6). MessageToDict writes it
    as 3.4028235e+38, which ParseDict rejects as too large for a float: a
    real recording must still replay, and FLT_MAX must stay FLT_MAX."""
    from tests import phase_a_schema as pa
    pool = pa.make_pool()
    flt_max = 3.4028234663852886e38
    msg = pa.frame(pool, pa.vehicle(instruments={"radar_altitude": flt_max, "hydrogen_fuel": 0.5}))
    path = tmp_path / "rec.jsonl"
    with Recorder(path, clock=lambda: 0.0) as rec:
        rec(msg)
    assert "3.4028235e+38" in path.read_text()   # what a real recording contains
    [(_, out)] = list(replay(path, pool))
    assert out.vehicle.state.flight.instruments.radar_altitude == flt_max
    assert out == msg


def test_negative_flt_max_and_ordinary_numbers_untouched(tmp_path):
    from tests import phase_a_schema as pa
    pool = pa.make_pool()
    path = tmp_path / "rec.jsonl"
    frame = {"vehicle": {"state": {"flight": {"instruments": {
        "radar_altitude": -3.4028235e38, "hydrogen_fuel": 0.25}}}}}
    path.write_text(json.dumps({"t": 1.5, "frame": frame}) + "\n")
    [(t, out)] = list(replay(path, pool))
    ins = out.vehicle.state.flight.instruments
    assert t == 1.5 and ins.radar_altitude == -3.4028234663852886e38 and ins.hydrogen_fuel == 0.25
