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
