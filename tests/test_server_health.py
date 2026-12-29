"""WP48: the server's frame rate as ok / slow / bad."""
from scfm.server_health import ServerHealth


def run(health, *spans, at=0.0):
    """spans of (seconds, fps), a reading a second; the status after each span."""
    out = []
    for seconds, fps in spans:
        for _ in range(seconds):
            at += 1
            if fps is not None:
                health.observe(fps, at)
        out.append(health.status(at))
    return out


def test_a_band_counts_after_fifteen_seconds():
    assert run(ServerHealth(), (15, 10), (1, 10)) == [None, "ok"]
    assert run(ServerHealth(), (18, 10), (15, 4), (1, 4)) == ["ok", "ok", "slow"]
    assert run(ServerHealth(), (18, 10), (16, 2)) == ["ok", "bad"]
    assert run(ServerHealth(), (18, 10), (16, 2), (15, 4), (1, 4)) == ["ok", "bad", "bad", "slow"]
    assert run(ServerHealth(), (18, 4), (15, 8), (1, 8)) == ["slow", "slow", "ok"]
    assert run(ServerHealth(), (18, 6), (16, 2.9)) == ["ok", "bad"]


def test_going_back_and_forth_under_six_is_slow():
    h = ServerHealth()
    run(h, (18, 10))
    for at in range(19, 41):
        h.observe(2 if at % 2 else 4, at)
    assert h.status(40) == "slow"


def test_unknown_without_readings_for_five_seconds():
    h = ServerHealth()
    assert h.status(0) is None
    assert run(h, (18, 10), (4, None), (2, None)) == ["ok", "ok", None]
    assert run(h, (3, 2), at=30) == [None]      # it starts again
    h.reset()
    assert h.status(33) is None
