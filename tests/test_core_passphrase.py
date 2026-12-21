import asyncio
from pathlib import Path

from scfm.telemetry.profile import ProfileLookup
from test_core import Env, report, run


def xml(v):
    return f'<Attributes><Attr name="GameTelemetryPassphrase" value="{v}"/></Attributes>'


class Game:
    """A tmp_path install whose profile file the test can rewrite."""

    def __init__(self, tmp_path, value=None, channel="LIVE"):
        self.exe = tmp_path / channel / "Bin64" / "StarCitizen.exe"
        self.dir = tmp_path / channel / "USER" / "Client" / "0" / "Profiles" / "default"
        self.dir.mkdir(parents=True)
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b"")
        self.file = self.dir / "attributes.xml"
        self.calls = 0
        if value is not None:
            self.write(value)

    def write(self, value, mtime_ns=None):
        self.file.write_text(xml(value))
        if mtime_ns is not None:
            import os
            os.utime(self.file, ns=(mtime_ns, mtime_ns))

    def rep(self, fp="fp1"):
        r = report(fp)
        r.exe = self.exe
        return r


def client_passphrases(env):
    """What each created fake client was told, via a recording subclass of set_passphrase."""
    return [getattr(c, "passphrase", None) for c in env.clients]


def make(tmp_path, value=None, **kw):
    env = Env(**kw)
    # record passphrases handed to clients
    orig = env.core._factory

    def factory(pool, on_frame, on_link):
        c = orig(pool, on_frame, on_link)
        c.passphrases = []
        c.set_passphrase = lambda p, c=c: c.passphrases.append(p)
        return c

    env.core._factory = factory
    return env, Game(tmp_path, value)


def test_profile_passphrase_applied_before_client_starts(tmp_path):
    env, game = make(tmp_path, "fromfile")
    run(env.core.on_report(game.rep()))
    assert env.clients[0].passphrases == ["fromfile"]
    assert env.hub.snapshot()["passphrase_source"] == "profile: LIVE"


def test_status_never_contains_the_value(tmp_path):
    env, game = make(tmp_path, "s3cretvalue")
    run(env.core.on_report(game.rep()))
    assert "s3cretvalue" not in repr(env.hub.snapshot())


def test_no_profile_means_source_none(tmp_path):
    env, game = make(tmp_path)
    run(env.core.on_report(game.rep()))
    assert env.hub.snapshot()["passphrase_source"] == "none"
    assert env.clients[0].passphrases == []


def test_env_beats_profile(tmp_path):
    env, game = make(tmp_path, "fromfile", passphrase="fromenv")
    run(env.core.on_report(game.rep()))
    assert env.clients[0].passphrases == ["fromenv"]
    assert env.hub.snapshot()["passphrase_source"] == "env"


def test_manual_beats_env_and_profile(tmp_path):
    env, game = make(tmp_path, "fromfile", passphrase="fromenv")
    env.core.set_passphrase("typed")
    run(env.core.on_report(game.rep()))
    assert env.clients[0].passphrases == ["typed"]
    assert env.hub.snapshot()["passphrase_source"] == "manual"


def _auth_required_with_tick(env, game, new_value, mtime_ns):
    run(env.core.on_report(game.rep()))
    env.core.on_link("auth_required")
    game.write(new_value, mtime_ns)
    env.clock.t += 10

    async def tick():
        await env.core._recheck_profile()
    run(tick())


def test_auth_required_rereads_changed_profile(tmp_path):
    env, game = make(tmp_path, "old", )
    game.write("old", 1_000_000_000)
    _auth_required_with_tick(env, game, "new", 2_000_000_000)
    assert env.clients[0].passphrases == ["old", "new"]
    assert env.hub.snapshot()["passphrase_source"] == "profile: LIVE"


def test_unchanged_file_is_not_reread(tmp_path):
    calls = []

    def finder(exe):
        calls.append(exe)
        from scfm.telemetry.profile import find_profile
        return find_profile(exe)

    env, game = make(tmp_path, "old", profile_finder=finder)
    run(env.core.on_report(game.rep()))
    env.core.on_link("auth_required")
    env.clock.t += 10
    run(env.core._recheck_profile())
    assert len(calls) == 1                      # only the initial lookup


def test_recheck_is_throttled_and_only_while_auth_required(tmp_path):
    stamps = []

    def stamper(exe):
        stamps.append(1)
        return ()

    env, game = make(tmp_path, "old", profile_stamper=stamper)
    run(env.core.on_report(game.rep()))
    run(env.core._recheck_profile())            # link is not auth_required
    assert stamps == []
    env.core.on_link("auth_required")
    run(env.core._recheck_profile())
    run(env.core._recheck_profile())            # same clock: throttled
    assert len(stamps) == 1


def test_manual_entry_never_overridden_by_reread(tmp_path):
    env, game = make(tmp_path, "old")
    game.write("old", 1_000_000_000)
    run(env.core.on_report(game.rep()))
    env.core.set_passphrase("typed")
    env.core.on_link("auth_required")
    game.write("new", 2_000_000_000)
    env.clock.t += 10
    run(env.core._recheck_profile())
    assert env.clients[0].passphrases[-1] == "typed"
    assert env.hub.snapshot()["passphrase_source"] == "manual"


def test_same_passphrase_not_resent(tmp_path):
    env, game = make(tmp_path, "same")
    game.write("same", 1_000_000_000)
    run(env.core.on_report(game.rep()))
    env.core.on_link("auth_required")
    game.write("same", 2_000_000_000)           # touched, not changed
    env.clock.t += 10
    run(env.core._recheck_profile())
    assert env.clients[0].passphrases == ["same"]


def test_rejected_env_value_replaced_by_changed_profile(tmp_path):
    env, game = make(tmp_path, "fromfile", passphrase="stale")
    game.write("fromfile", 1_000_000_000)
    run(env.core.on_report(game.rep()))
    env.core.on_link("auth_required")
    env.clock.t += 10
    run(env.core._recheck_profile())
    assert env.clients[0].passphrases[-1] == "fromfile"
    assert env.hub.snapshot()["passphrase_source"] == "profile: LIVE"


def test_profile_lookup_runs_off_the_loop(tmp_path):
    import threading
    seen = []

    def finder(exe):
        seen.append(threading.current_thread())
        return ProfileLookup(None, None, ())

    env, game = make(tmp_path, "x", profile_finder=finder)
    run(env.core.on_report(game.rep()))
    assert seen and seen[0] is not threading.main_thread()


# ---- Check now ----

def test_check_now_rereads_the_profile_even_when_the_stamp_is_unchanged(tmp_path):
    env, game = make(tmp_path, "old")
    run(env.core.on_report(game.rep()))
    env.core.on_link("auth_required")
    game.write("new")                                  # same-looking stamp is not relied on
    run(env.core.check_now())
    assert env.clients[0].passphrases == ["old", "new"]


def test_check_now_never_overrides_a_manual_passphrase(tmp_path):
    env, game = make(tmp_path, "fromfile")
    env.core.set_passphrase("typed")
    run(env.core.on_report(game.rep()))
    env.core.on_link("auth_required")
    game.write("other")
    run(env.core.check_now())
    assert env.clients[0].passphrases == ["typed"]


def test_check_now_wakes_a_down_or_auth_required_client_only(tmp_path):
    env, game = make(tmp_path, "pw")
    run(env.core.on_report(game.rep()))
    c = env.clients[0]
    c.retries = 0
    c.retry_now = lambda: setattr(c, "retries", c.retries + 1)
    for link, expected in (("down", 1), ("auth_required", 2), ("live", 2), ("waiting", 2)):
        env.core.on_link(link)
        run(env.core.check_now())
        assert c.retries == expected, link


def test_check_now_without_client_or_retry_hook_is_harmless(tmp_path):
    env, game = make(tmp_path, "pw")
    run(env.core.check_now())                          # no client yet
    run(env.core.on_report(game.rep()))
    env.core.on_link("down")
    run(env.core.check_now())                          # FakeClient has no retry_now
