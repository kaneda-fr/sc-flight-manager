"""WP8: always-on session recordings and replay without the game."""
import asyncio
import base64
import datetime as dt
import gzip
import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from gamelog_fixtures import *  # noqa: F403
from phase_a_schema import frame, make_pool
from scfm.core import Core, ReplayClient
from scfm.schema.pool import load_pool, message_class
from scfm.telemetry import session
from scfm.telemetry.recording import replay, replay_events
from scfm.telemetry.session import (RecordingManager, SessionWriter, decode_schema,
                                    encode_schema, read_header, redact)
from scfm.ui.server import StatusHub
from tests.schema_fixtures import make_files

POOL = load_pool(make_files())
Resp = message_class(POOL, "sc.game.telemetry.v1.TelemetryStreamResponse")
T0 = dt.datetime(2026, 12, 21, 20, 30, 0, tzinfo=dt.timezone.utc)


def resp(landed=True):
    m = Resp()
    m.flight.is_landed = landed
    m.flight.gear = 3
    return m


def lines(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def manager(tmp_path, **kw):
    ticks = iter(range(10_000))
    m = RecordingManager(tmp_path / "recordings", clock=lambda: float(next(ticks)), **kw)
    m.set_pool(POOL)
    return m


# ---- header and pool ----

def test_schema_round_trip_rebuilds_the_pool():
    rebuilt = decode_schema(encode_schema(POOL))
    cls = message_class(rebuilt, "sc.game.telemetry.v1.TelemetryStreamResponse")
    m = cls()
    m.flight.gear = 3
    m.flight.is_landed = True
    assert m.SerializeToString() == resp().SerializeToString()
    f = rebuilt.FindMessageTypeByName("sc.game.telemetry.v1.VehicleFlightState").fields_by_name["gear"]
    assert f.has_presence       # proto3 optional survives
    base64.b64decode(encode_schema(POOL))   # plain base64


def test_file_starts_with_the_v2_header_then_records(tmp_path):
    path = tmp_path / "a.jsonl.gz"
    w = SessionWriter(path, POOL, T0)
    w.put(0.5, "frame", resp())
    w.put(1.0, "gamelog", "some line")
    w.close()
    head, frame_rec, log_rec = lines(path)
    assert head["format"] == "scfm-recording" and head["version"] == 2
    assert head["started_at"].startswith("2026-12-21T20:30:00")
    assert frame_rec["t"] == 0.5 and frame_rec["frame"]["flight"]["is_landed"] is True
    assert log_rec == {"t": 1.0, "gamelog": "some line"}
    assert read_header(path)["schema"] == head["schema"]


def test_plain_jsonl_when_not_gz(tmp_path):
    path = tmp_path / "a.jsonl"
    w = SessionWriter(path, POOL, T0)
    w.put(0.0, "frame", resp())
    w.close()
    assert path.read_bytes()[:2] != b"\x1f\x8b"
    assert len(lines(path)) == 2 and read_header(path)["version"] == 2


def test_v1_file_has_no_header(tmp_path):
    path = tmp_path / "v1.jsonl"
    path.write_text(json.dumps({"t": 0.0, "frame": {"flight": {"is_landed": True}}}) + "\n")
    assert read_header(path) is None


def test_unknown_version_is_refused(tmp_path):
    path = tmp_path / "v9.jsonl"
    path.write_text(json.dumps({"format": "scfm-recording", "version": 9}) + "\n")
    with pytest.raises(session.RecordingError):
        read_header(path)


# ---- redaction ----

def test_redaction():
    line = "<x> Player[Some_Name] joined PlayerId[1234567] and Player[Other] left; Players[no]"
    assert redact(line) == "<x> Player[-] joined PlayerId[-] and Player[-] left; Players[no]"


def test_gamelog_lines_are_redacted_in_the_file(tmp_path):
    m = manager(tmp_path)
    m.on_link("live")
    m.gamelog("hello Player[Bob] PlayerId[42]")
    m.close()
    [name] = os.listdir(tmp_path / "recordings")
    assert lines(tmp_path / "recordings" / name)[-1]["gamelog"] == "hello Player[-] PlayerId[-]"


# ---- sessions, rotation, caps ----

def test_new_file_when_live_again_and_none_while_down(tmp_path):
    stamps = iter([T0, T0 + dt.timedelta(seconds=7)])
    m = manager(tmp_path, now=lambda: next(stamps))
    m.frame(resp())                         # not live: nothing is written
    m.on_link("live")
    m.frame(resp())
    assert m.status()["state"] == "on" and m.status()["file"] == "20261221-203000.jsonl.gz"
    m.on_link("down")
    assert m.status() == {"state": "off", "file": None, "bytes": None}
    m.on_link("live")
    m.on_link("live")                       # still the same session
    m.close()
    names = sorted(os.listdir(tmp_path / "recordings"))
    assert names == ["20261221-203000.jsonl.gz", "20261221-203007.jsonl.gz"]
    assert len(lines(tmp_path / "recordings" / names[0])) == 2   # header + one frame


def test_gamelog_before_live_seeds_the_session(tmp_path):
    m = manager(tmp_path)
    m.gamelog("accepted Player[A]")
    m.on_link("live")
    m.close()
    [name] = os.listdir(tmp_path / "recordings")
    assert lines(tmp_path / "recordings" / name)[1] == {"t": 0.0, "gamelog": "accepted Player[-]"}


def test_small_recordings_are_all_kept(tmp_path):
    d = tmp_path / "recordings"
    d.mkdir()
    for i in range(12):
        (d / f"202601{i:02d}-000000.jsonl.gz").write_bytes(b"x")
    m = manager(tmp_path, now=lambda: T0)
    m.on_link("live")
    m.close()
    assert len(list(d.glob("*.jsonl.gz"))) == 13     # only the total size limit prunes


def test_two_sessions_within_one_second_get_two_files(tmp_path):
    m = manager(tmp_path, now=lambda: T0)
    for _ in range(2):
        m.on_link("live")
        m.frame(resp())
        m.close()
    assert sorted(os.listdir(tmp_path / "recordings")) == [
        "20261221-203000-2.jsonl.gz", "20261221-203000.jsonl.gz"]


def test_size_cap_stops_growth(tmp_path):
    path = tmp_path / "big.jsonl.gz"
    w = SessionWriter(path, POOL, T0, max_bytes=3000, flush_every=10)
    for i in range(2000):
        w.put(float(i), "gamelog", os.urandom(40).hex())
    w.close()
    assert w.full
    size = path.stat().st_size
    assert 3000 <= size < 20_000        # stopped near the cap, far below the 2000 lines' size
    assert lines(path)[0]["version"] == 2


def test_full_queue_drops_and_never_blocks(tmp_path):
    gate = threading.Event()
    path = tmp_path / "q.jsonl.gz"

    class Slow(SessionWriter):
        def _run(self):
            gate.wait(10)
            super()._run()

    w = Slow(path, POOL, T0, queue_size=5)
    start = time.perf_counter()
    accepted = [w.put(0.0, "gamelog", "x") for _ in range(1000)]
    assert time.perf_counter() - start < 1.0
    assert accepted.count(True) == 5 and w.dropped == 995
    gate.set()
    w.close()
    assert len(lines(path)) == 1 + 5


def test_forced_path_is_one_file_across_link_flaps(tmp_path):
    path = tmp_path / "forced.jsonl"
    m = manager(tmp_path, forced_path=path)
    m.on_link("live")
    m.frame(resp())
    m.on_link("down")
    m.on_link("live")
    m.frame(resp(False))
    m.close()
    recs = lines(path)
    assert recs[0]["version"] == 2 and len(recs) == 3
    assert not (tmp_path / "recordings").exists()


# ---- replay ----

def write_recording(path, gamelog=()):
    w = SessionWriter(path, POOL, T0)
    for line in gamelog:
        w.put(0.0, "gamelog", line)
    w.put(0.0, "frame", resp(True))
    w.put(2.0, "frame", resp(False))
    w.close()


def test_replay_reads_frames_and_gamelog_from_gz(tmp_path):
    path = tmp_path / "r.jsonl.gz"
    write_recording(path, ["L1"])
    events = list(replay_events(path, POOL))
    assert [(t, k) for t, k, _ in events] == [(0.0, "gamelog"), (0.0, "frame"), (2.0, "frame")]
    assert [m for _, m in replay(path, POOL)] == [resp(True), resp(False)]


def test_truncated_gz_replays_what_is_there(tmp_path):
    path = tmp_path / "r.jsonl.gz"
    write_recording(path)
    data = path.read_bytes()
    path.write_bytes(data[:-12])
    assert len(list(replay_events(path, POOL))) <= 2     # no exception


class Sleeps:
    def __init__(self):
        self.calls = []

    async def __call__(self, dt_):
        self.calls.append(dt_)
        if len(self.calls) > 8:
            raise asyncio.CancelledError


def run_client(client):
    async def go():
        try:
            await client.run()
        except asyncio.CancelledError:
            pass
    asyncio.run(go())


def test_speed_factor_divides_the_waits(tmp_path):
    path = tmp_path / "r.jsonl.gz"
    write_recording(path)
    sleeps = Sleeps()
    run_client(ReplayClient(path, POOL, lambda m: None, lambda s: None, speed=4.0, sleep=sleeps))
    assert sleeps.calls[:2] == [0.0, 0.5]       # t=0 then a 2.0 s gap at 4x


def test_default_speed_is_real_time(tmp_path):
    path = tmp_path / "r.jsonl.gz"
    write_recording(path)
    sleeps = Sleeps()
    run_client(ReplayClient(path, POOL, lambda m: None, lambda s: None, sleep=sleeps))
    assert sleeps.calls[:2] == [0.0, 2.0]


def test_loop_callback_runs_on_each_pass(tmp_path):
    path = tmp_path / "r.jsonl.gz"
    write_recording(path)
    loops = []
    run_client(ReplayClient(path, POOL, lambda m: None, lambda s: None, on_loop=lambda: loops.append(1),
                            sleep=Sleeps()))
    assert len(loops) >= 2


# ---- through Core: missions appear from a v2 recording without an exe ----

HAUL = [accepted(1, M1, "Haul A"), marker(2, M1, O1), leg_note(3, M1, O1, 0, 10, "Waste", "Port One")]


def test_core_replays_v2_recording_with_frames_and_missions(tmp_path):
    pool = make_pool()
    path = tmp_path / "r.jsonl.gz"
    w = SessionWriter(path, pool, T0)
    for line in HAUL:
        w.put(0.0, "gamelog", line)
    w.put(0.0, "frame", frame(pool, {"vehicle": {"state": {"class_name": "DRAK_Cutlass_Black"}}}))
    w.close()
    assert read_header(path) is not None
    rebuilt = decode_schema(read_header(path)["schema"])      # what the app does: no exe

    hub = StatusHub()
    frames = []
    holder = {}

    def factory(p, on_frame, on_link):
        def seen(msg):
            frames.append(msg)
            on_frame(msg)
        c = ReplayClient(path, p, seen, on_link, on_gamelog=holder["core"].replay_gamelog,
                         on_loop=holder["core"].replay_loop)
        return c

    core = Core(hub, client_factory=factory, cargo_table={"DRAK_Cutlass_Black": 46},
                replay_file=path)
    holder["core"] = core
    report = SimpleNamespace(exe=None, unsupported=set(), telemetry_ok=True, fingerprint="f", pool=rebuilt)

    async def go():
        await core.on_report(report)
        for _ in range(100):
            await asyncio.sleep(0.01)
            if frames and hub.snapshot()["missions"]["active"]:
                break
        snap = hub.snapshot()
        await core.shutdown()
        return snap

    snap = asyncio.run(go())
    assert len(frames) >= 1
    assert snap["missions"]["status"] == "ok"
    assert snap["missions"]["totals"]["scu_remaining"] == 10
    assert snap["recording"] == {"state": "replay", "file": "r.jsonl.gz",
                                 "bytes": path.stat().st_size}


def test_replay_loop_resets_the_tracker():
    hub = StatusHub()
    core = Core(hub, replay_file=Path("x.jsonl.gz"))
    for line in HAUL:
        core.replay_gamelog(line)
    assert hub.snapshot()["missions"]["active"]
    core.replay_loop()
    assert hub.snapshot()["missions"]["active"] == []


def test_v1_recording_still_replays_with_a_pool(tmp_path):
    path = tmp_path / "v1.jsonl"
    path.write_text(json.dumps({"t": 0.0, "frame": {"flight": {"is_landed": True, "gear": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED"}}}) + "\n")
    assert read_header(path) is None
    [(t, m)] = list(replay(path, POOL))
    assert t == 0.0 and m == resp(True)


# ---- recording through Core ----

def test_core_records_frames_and_mission_lines_only_while_live(tmp_path):
    hub = StatusHub()
    rec = RecordingManager(tmp_path / "recordings", now=lambda: T0)
    rec.set_pool(POOL)
    core = Core(hub, recording=rec, cargo_table={})
    assert hub.snapshot()["recording"]["state"] == "off"
    core.on_link("live")
    assert hub.snapshot()["recording"]["state"] == "on"
    core.on_frame(resp())
    rec.gamelog("whatever Player[X]")
    asyncio.run(core.shutdown())
    [name] = os.listdir(tmp_path / "recordings")
    kinds = [list(r)[1] for r in lines(tmp_path / "recordings" / name)[1:]]
    assert kinds == ["frame", "gamelog"]
