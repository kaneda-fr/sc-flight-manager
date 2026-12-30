"""Dev mode D1: every frame and every log line, segments, the total limit, redaction."""
import asyncio
import datetime as dt
import gzip
import json
import os
import queue
from types import SimpleNamespace

from gamelog_fixtures import M1, O1, accepted, leg_note, marker
from scfm.core import Core
from scfm.schema.pool import message_class
from scfm.telemetry import session
from scfm.telemetry.recording import replay_events
from scfm.telemetry.session import RecordingManager, decode_schema, read_header
from scfm.ui.server import StatusHub
from phase_a_schema import make_pool

POOL = make_pool()
Resp = message_class(POOL, "sc.game.telemetry.v1.TelemetryStreamResponse")
T0 = dt.datetime(2026, 12, 23, 9, 0, 0, tzinfo=dt.timezone.utc)
H = "Zed_Quillfeather"


def lines(path):
    with gzip.open(path, "rt") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def manager(tmp_path, **kw):
    ticks = iter(range(10_000_000))
    kw.setdefault("now", lambda: T0)
    m = RecordingManager(tmp_path / "recordings", clock=lambda: float(next(ticks)), **kw)
    m.set_pool(POOL)
    return m


def finish(m):
    """Close, and wait until the file is written: the app itself gives up after 3 s, too short for a slow test machine."""
    writing = m._writer._thread
    m.close()
    writing.join(60)
    assert not writing.is_alive()


def files(tmp_path):
    def key(p):
        parts = p.name.removesuffix(".jsonl.gz").split("-")
        return parts[0], parts[1], int(parts[2]) if len(parts) > 2 else 1
    return sorted((tmp_path / "recordings").glob("*.jsonl.gz"), key=key)


def numbered(i, revision=None, title=None):
    m = Resp()
    m.header.sequence = i
    if revision is not None:
        m.actor.state.tracked_contract.revision = revision
        if title is not None:
            m.actor.state.tracked_contract.details.title = title
    return m


def noise():
    return os.urandom(60).hex()


def test_segment_switch_loses_nothing_and_each_segment_replays_alone(tmp_path):
    m = manager(tmp_path, segment_bytes=4000, flush_every=10, queue_size=100_000)
    m.on_link("live")
    m.gamelog("MATCHED accepted", matched=True)
    m.frame(numbered(1, revision=1, title="Haul A"))
    for i in range(2, 601):
        m.frame(numbered(i, revision=1))
        m.gamelog(noise(), matched=False)
    finish(m)
    paths = files(tmp_path)
    assert len(paths) >= 3
    seqs = []
    for n, path in enumerate(paths):
        header = read_header(path)
        events = list(replay_events(path, decode_schema(header["schema"])))
        frames = [msg for _, kind, msg in events if kind == "frame"]
        assert frames[0].actor.state.tracked_contract.details.title == "Haul A"
        assert "MATCHED accepted" in [p for _, k, p in events if k == "gamelog"]
        if n:                                       # times restart in each segment
            assert events[0][0] == 0.0 and all(t < 1000 for t, _, _ in events)
        seqs += [f.header.sequence for f in (frames if n == 0 else frames[1:])]
    assert seqs == list(range(1, 601))
    assert m.dropped == 0


def test_unmatched_lines_are_recorded_and_do_not_evict_the_backlog(tmp_path, monkeypatch):
    monkeypatch.setattr("scfm.telemetry.session.BACKLOG_LINES", 3)
    m = manager(tmp_path)
    m.gamelog("accepted one", matched=True)
    for i in range(50):
        m.gamelog(f"noise {i}", matched=False)
    m.on_link("live")
    m.gamelog("noise live", matched=False)
    finish(m)
    got = [r["gamelog"] for r in lines(files(tmp_path)[0])[1:]]
    assert got == ["accepted one", "noise live"]


def test_total_limit_deletes_oldest_and_never_the_current_file(tmp_path):
    d = tmp_path / "recordings"
    d.mkdir()
    for i in range(1, 6):
        (d / f"2026010{i}-000000.jsonl.gz").write_bytes(b"x" * 3000)
    (d / "notes.txt").write_bytes(b"x" * 50_000)
    m = manager(tmp_path, total_limit=10_000, segment_bytes=1_000_000, flush_every=5)
    m.on_link("live")
    current = m.status()["file"]
    for i in range(400):
        m.gamelog(noise(), matched=False)
    finish(m)
    names = [p.name for p in files(tmp_path)]
    assert "20260101-000000.jsonl.gz" not in names and (d / "notes.txt").exists()
    assert names[-1].startswith("20261223-0900")
    assert sum(p.stat().st_size for p in files(tmp_path)) <= 10_000 + 1500
    assert current.startswith("20261223")


def test_current_file_survives_a_limit_smaller_than_itself(tmp_path):
    path_dir = tmp_path / "recordings"
    m = manager(tmp_path, total_limit=100, flush_every=1)
    m.on_link("live")
    m.gamelog(noise(), matched=False)
    finish(m)
    assert len(list(path_dir.glob("*.jsonl.gz"))) >= 1


def test_forced_path_is_limited_to_the_total_and_prunes_nothing(tmp_path):
    d = tmp_path / "recordings"
    d.mkdir()
    (d / "20260101-000000.jsonl.gz").write_bytes(b"x" * 9000)
    path = tmp_path / "forced.jsonl.gz"
    m = manager(tmp_path, forced_path=path, total_limit=4000, flush_every=5)
    m.on_link("live")
    for _ in range(2000):
        m.gamelog(noise(), matched=False)
    finish(m)
    assert 4000 <= path.stat().st_size < 20_000
    assert (d / "20260101-000000.jsonl.gz").exists()


def test_player_name_and_learned_handle_never_reach_the_file(tmp_path):
    m = manager(tmp_path)
    m.gamelog(f"early line about {H}", matched=True)     # seeds the file
    m.on_link("live")
    msg = numbered(1, revision=1, title=f"Deliver for {H}")
    msg.actor.state.player_name = H
    before = msg.SerializeToString()
    m.frame(msg)
    m.gamelog(f"<kill> {H} died at 10.20.30.40", matched=False)
    finish(m)
    assert msg.SerializeToString() == before             # the live message is untouched
    raw = gzip.decompress(files(tmp_path)[0].read_bytes()).decode()
    assert H not in raw and "10.20.30.40" not in raw
    recs = lines(files(tmp_path)[0])
    frame = next(r["frame"] for r in recs if "frame" in r)
    assert frame["actor"]["state"]["player_name"] == "-"
    assert read_header(files(tmp_path)[0])["redacted"] is True


def test_enum_names_are_never_rewritten(tmp_path):
    m = manager(tmp_path)
    m.on_link("live")
    msg = numbered(1)
    msg.actor.state.player_name = "PILOT"
    msg.actor.state.crew_role = 1
    m.frame(msg)
    finish(m)
    path = files(tmp_path)[0]
    [(_, _, back)] = list(replay_events(path, POOL))
    assert back.actor.state.crew_role == 1


HAUL = [accepted(1, M1, "Haul A"), marker(2, M1, O1), leg_note(3, M1, O1, 0, 10, "Waste", "Port One")]


def test_first_poll_of_a_100_000_line_log_drops_no_frame_and_no_line(tmp_path):
    root = tmp_path / "LIVE"
    (root / "Bin64").mkdir(parents=True)
    body = [f"noise line {i}" for i in range(100_000)] + HAUL
    (root / "Game.log").write_text("\n".join(body) + "\n")
    m = manager(tmp_path, queue_size=500)
    core = Core(StatusHub(), recording=m, cargo_table={})
    core._exe = root / "Bin64" / "StarCitizen.exe"
    m.on_link("live")
    writing = m._writer._thread

    async def go():
        for i in range(1, 51):
            m.frame(numbered(i))
        await core.poll_missions()
        assert core._log_status == "ok"      # else the read failed, not the recording
        for i in range(51, 101):
            m.frame(numbered(i))
        await core.shutdown()

    asyncio.run(go())
    m.close()
    writing.join(60)                          # close() gives up after 3 s; a busy machine needs more
    assert not writing.is_alive()
    recs = [r for p in files(tmp_path) for r in lines(p)]
    assert m.dropped == 0
    assert [r["gamelog"] for r in recs if "gamelog" in r] == body
    assert len([r for r in recs if "frame" in r]) == 100


def test_what_arrives_as_the_writer_gives_up_waiting_is_still_written(tmp_path, monkeypatch):
    late = []

    class Queue(queue.Queue):
        def get(self, *args, **kw):
            try:
                return super().get(*args, **kw)
            except queue.Empty:
                while late:                 # the last items and the stop, just after the wait ended
                    late.pop()()
                raise

    monkeypatch.setattr(session, "queue", SimpleNamespace(Queue=Queue, Empty=queue.Empty, Full=queue.Full))
    m = manager(tmp_path)
    m.on_link("live")
    w = m._writer

    def last_words():
        m.gamelog("the last line")
        w.close(wait=False)

    late.append(last_words)
    w._thread.join(10)
    assert not w.is_alive()
    assert [r["gamelog"] for r in lines(files(tmp_path)[0]) if "gamelog" in r] == ["the last line"]


def test_contract_details_that_fill_a_segment_are_still_carried_over(tmp_path):
    m = manager(tmp_path, segment_bytes=1, flush_every=1)     # every item closes its file
    m.on_link("live")
    m.frame(numbered(1, revision=1, title="Haul A"))
    m.frame(numbered(2, revision=1))
    finish(m)
    for path in files(tmp_path)[1:]:
        titles = [r["frame"]["actor"]["state"]["tracked_contract"].get("details", {}).get("title")
                  for r in lines(path) if "frame" in r]
        assert titles[:1] == ["Haul A"], path.name
    assert len(files(tmp_path)) >= 2
