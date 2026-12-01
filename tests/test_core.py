import asyncio
import threading
from types import SimpleNamespace

import pytest

from phase_a_schema import ann, dep, frame, make_pool, vehicle
from scfm.core import Core, select_sem
from scfm.policy import POSITIONS, Led, evaluate, to_configs
from scfm.ui.server import StatusHub
from scfm.vkb.device import HidInfo, ScannedDevice
from scfm.vkb.protocol import REPORT_ID

POOL = make_pool()
GEAR_L, B3 = 15, 14


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class FakeClient:
    def __init__(self, pool, on_frame, on_link):
        self.on_frame, self.on_link, self.stopped = on_frame, on_link, False
        self.running = asyncio.Event()

    async def run(self):
        self.running.set()
        await asyncio.Event().wait()

    async def stop(self):
        self.stopped = True


class FakeWriter:
    def __init__(self, dev):
        self.dev, self.applied, self.resets = dev, [], 0
        self.gate = None          # threading.Event: block apply until set
        self.ok = True

    def apply(self, configs):
        self.applied.append(list(configs))
        if self.gate is not None:
            self.gate.wait(5)
        return self.ok

    def reset(self):
        self.resets += 1


class Env:
    """A Core wired to fakes."""

    def __init__(self, **kw):
        self.hub, self.clock = StatusHub(), Clock()
        self.clients, self.writers, self.opened = [], [], []

        def factory(pool, on_frame, on_link):
            c = FakeClient(pool, on_frame, on_link)
            self.clients.append(c)
            return c

        def writer(dev):
            w = FakeWriter(dev)
            self.writers.append(w)
            return w

        def opener(path):
            self.opened.append(path)
            return SimpleNamespace(close=lambda: None)

        self.core = Core(self.hub, clock=self.clock, client_factory=factory,
                         writer_factory=writer, open_device=opener, tick=0.01, **kw)

    @property
    def leds(self):
        return self.hub.snapshot()["leds"]


def report(fp="fp1", ok=True, unsupported=()):
    return SimpleNamespace(telemetry_ok=ok, fingerprint=fp, pool=POOL,
                           unsupported=set(unsupported))


def scanned(pid=0x2204, path=b"p1", led=True):
    info = HidInfo(path, pid, "x", "", 1, 4, 0, 0, None)
    return ScannedDevice(info, [REPORT_ID] if led else [])


def run(coro):
    return asyncio.run(coro)


def gear_frame(name="DEPLOYED", **ann_):
    return frame(POOL, vehicle(flight_state={"gear": dep(name)},
                               annunciators={k: ann(v) for k, v in ann_.items()} or None))


NO_LINK = ("amber", "slow")


def sig(led):
    return led["color"], led["pattern"]


# ---- publishing ----

def test_starts_with_the_no_link_signature_and_default_page():
    env = Env()
    snap = env.hub.snapshot()
    assert snap["page"] == "combat" and snap["link"] == "down"
    assert len(env.leds) == 8 and all(sig(v) == NO_LINK for v in env.leds.values())


def test_led_entries_carry_position_and_reason():
    env = Env()
    assert env.leds[GEAR_L]["position"] == "G1"
    assert env.leds[GEAR_L]["reason"] == "no game link"


def test_frame_publishes_leds_and_writes_configs():
    async def go():
        env = Env()
        await env.core.on_report(report())
        await env.core.set_device(scanned())
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        await env.core.drain()
        return env
    env = run(go())
    assert sig(env.leds[GEAR_L]) == ("green", "solid")
    last = env.writers[0].applied[-1]
    assert last == to_configs(evaluate(env.core.store.snapshot(env.clock()), "combat"))


def test_page_change_reevaluates():
    async def go():
        env = Env()
        await env.core.on_report(report())
        env.core.on_link("live")
        env.core.on_frame(frame(POOL, vehicle(power={"engines": False})))
        before = dict(env.leds)
        env.core.set_page("hauling")
        return env, before
    env, before = run(go())
    assert env.hub.snapshot()["page"] == "hauling"
    assert env.leds != before and env.leds[12]["position"] == "B1"
    assert "engines" in env.leds[12]["reason"]


def test_set_page_rejects_unknown_pages():
    env = Env()
    with pytest.raises(ValueError):
        env.core.set_page("fishing")
    assert env.hub.snapshot()["page"] == "combat"


def test_latch_expires_on_refresh_with_the_fake_clock():
    async def go():
        env = Env()
        await env.core.on_report(report())
        env.core.on_link("live")
        env.core.on_frame(gear_frame(hit="MAJOR_FLASHING"))
        assert sig(env.leds[B3]) == ("red", "fast")
        env.clock.t += 0.1
        env.core.on_frame(gear_frame(hit="NOMINAL"))
        assert sig(env.leds[B3]) == ("red", "fast")      # still latched
        env.clock.t += 1.0
        env.core.refresh()
        return env
    assert run(go()).leds[B3]["color"] == "off"


def test_periodic_tick_expires_latches_and_stops_on_cancel():
    async def go():
        env = Env()
        await env.core.on_report(report())
        env.core.on_link("live")
        env.core.on_frame(gear_frame(hit="MAJOR_FLASHING"))
        env.core.on_frame(gear_frame(hit="NOMINAL"))
        task = asyncio.ensure_future(env.core.run_tick())
        env.clock.t += 5
        await asyncio.sleep(0.1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return env
    assert run(go()).leds[B3]["color"] == "off"


# ---- link / no-link signature ----

def test_link_down_clears_state_to_no_link_signature():
    env = Env()
    env.core.on_link("live")
    env.core.on_frame(gear_frame())
    assert sig(env.leds[GEAR_L]) == ("green", "solid")
    env.core.on_link("down")
    assert env.hub.snapshot()["link"] == "down"
    assert all(sig(v) == NO_LINK for v in env.leds.values())


def test_waiting_keeps_the_last_frame_but_not_forever():
    env = Env()
    env.core.on_link("live")
    env.core.on_frame(gear_frame())
    env.core.on_link("waiting")
    env.clock.t += 4
    env.core.refresh()
    assert sig(env.leds[GEAR_L]) == ("green", "solid")
    env.clock.t += 2                      # > 5 s in menus
    env.core.refresh()
    assert all(sig(v) == NO_LINK for v in env.leds.values())
    assert env.hub.snapshot()["link"] == "waiting"


def test_live_resets_the_waiting_timer():
    env = Env()
    env.core.on_link("live")
    env.core.on_frame(gear_frame())
    env.core.on_link("waiting")
    env.clock.t += 4
    env.core.on_link("live")
    env.core.on_frame(gear_frame())
    env.clock.t += 4
    env.core.refresh()
    assert sig(env.leds[GEAR_L]) == ("green", "solid")


# ---- client lifecycle ----

def test_client_restarts_only_on_fingerprint_change():
    async def go():
        env = Env()
        await env.core.on_report(report("a"))
        await env.core.on_report(report("a"))
        assert len(env.clients) == 1
        await env.core.on_report(report("b"))
        assert len(env.clients) == 2 and env.clients[0].stopped
        await env.clients[1].running.wait()
        await env.core.aclose()
        return env
    assert run(go()).clients[1].stopped


def test_report_without_telemetry_stops_client_and_clears():
    async def go():
        env = Env()
        await env.core.on_report(report("a"))
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        await env.core.on_report(report("a", ok=False))
        return env
    env = run(go())
    assert env.clients[0].stopped and len(env.clients) == 1
    assert all(sig(v) == NO_LINK for v in env.leds.values())
    assert env.hub.snapshot()["link"] == "down"


def test_unsupported_set_follows_the_latest_report():
    async def go():
        env = Env()
        await env.core.on_report(report("a", unsupported={
            ("sc.game.telemetry.v1.VehicleFlightState", "gear")}))
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        return env
    assert run(go()).leds[GEAR_L]["color"] == "off"


def test_exception_in_the_frame_path_does_not_propagate(caplog):
    async def go():
        env = Env()
        await env.core.on_report(report())
        env.core.on_link("live")
        env.core.on_frame(object())          # not a telemetry message
        env.core.on_frame(gear_frame())      # and the core carries on
        return env
    env = run(go())
    assert sig(env.leds[GEAR_L]) == ("green", "solid")
    assert "frame" in caplog.text


def test_recorder_tap_sees_frames_and_cannot_break_them():
    async def go():
        seen = []

        def tap(msg):
            seen.append(msg)
            raise OSError("disk full")
        env = Env(tap=tap)
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        return env, seen
    env, seen = run(go())
    assert len(seen) == 1 and sig(env.leds[GEAR_L]) == ("green", "solid")


# ---- LED writer ----

def test_writes_are_coalesced_to_the_latest_while_one_is_in_flight():
    async def go():
        env = Env()
        await env.core.set_device(scanned())
        w = env.writers[0]
        w.gate = threading.Event()
        env.core.on_link("live")
        env.core.on_frame(gear_frame("DEPLOYED"))        # first write starts, blocks
        await asyncio.sleep(0.05)
        env.core.on_frame(gear_frame("RETRACTING"))
        env.core.on_frame(gear_frame("RETRACTED"))
        env.core.on_frame(gear_frame("DEPLOYED", hit="MAJOR_ON"))
        w.gate.set()
        await env.core.drain()
        return env, w
    env, w = run(go())
    assert len(w.applied) == 2                           # in flight + only the latest
    assert w.applied[-1] == to_configs(evaluate(env.core.store.snapshot(env.clock()), "combat"))


def test_never_two_concurrent_writes():
    async def go():
        env = Env()
        await env.core.set_device(scanned())
        w = env.writers[0]
        active, peak = [0], [0]
        real = w.apply

        def apply(configs):
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            try:
                import time
                time.sleep(0.02)
                return real(configs)
            finally:
                active[0] -= 1
        w.apply = apply
        env.core.on_link("live")
        for name in ("DEPLOYED", "RETRACTED", "DEPLOYING", "DEPLOYED"):
            env.core.on_frame(gear_frame(name))
            await asyncio.sleep(0.005)
        await env.core.drain()
        return peak[0]
    assert run(go()) == 1


def test_failed_write_drops_the_writer_and_next_scan_reopens_it():
    async def go():
        env = Env()
        dev = scanned()
        await env.core.set_device(dev)
        env.writers[0].ok = False
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        await env.core.drain()
        assert env.core.writer is None
        assert env.hub.snapshot()["sem"]["driving"] is False
        await env.core.set_device(dev)                   # the next scan
        await env.core.drain()
        return env
    env = run(go())
    assert len(env.writers) == 2 and env.writers[1].resets == 1
    assert env.writers[1].applied                        # latest configs resent


def test_raising_write_also_drops_the_writer():
    async def go():
        env = Env()
        await env.core.set_device(scanned())
        env.writers[0].apply = lambda configs: (_ for _ in ()).throw(OSError("unplugged"))
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        await env.core.drain()
        return env
    assert run(go()).core.writer is None


def test_same_device_is_not_reopened_and_none_closes():
    async def go():
        env = Env()
        d = scanned()
        await env.core.set_device(d)
        await env.core.set_device(d)
        assert len(env.opened) == 1
        await env.core.set_device(None)
        assert env.core.writer is None
        await env.core.set_device(scanned(path=b"p2"))
        return env
    env = run(go())
    assert env.opened == [b"p1", b"p2"]


def test_open_failure_is_reported_and_retried():
    async def go():
        env = Env()
        calls = []

        def bad(path):
            calls.append(path)
            raise OSError("busy")
        env.core._open = bad
        await env.core.set_device(scanned())
        assert env.core.writer is None
        assert "busy" in env.hub.snapshot()["sem"]["error"]
        await env.core.set_device(scanned())
        return calls
    assert len(run(go())) == 2


# ---- SEM selection ----

def test_select_sem_one_candidate_after_excluding_bare_evo():
    evo, sem = scanned(0x0200, b"a"), scanned(0xBEEF, b"b")
    chosen, reason = select_sem([evo, sem])
    assert chosen is sem and "0xBEEF" in reason


def test_select_sem_ignores_devices_without_led_interface():
    chosen, _ = select_sem([scanned(0xBEEF, b"a", led=False), scanned(0xCAFE, b"b")])
    assert chosen.info.pid == 0xCAFE


@pytest.mark.parametrize("pid", [0x0200, 0x0201, 0x0210])
def test_select_sem_never_picks_a_bare_evo(pid):
    chosen, reason = select_sem([scanned(pid)])
    assert chosen is None and "no SEM found" in reason


def test_select_sem_none_found():
    assert select_sem([]) == (None, "no SEM found: no VKB device exposes the LED interface")


def test_select_sem_several_candidates_asks_for_the_pid():
    chosen, reason = select_sem([scanned(0xAAAA, b"a"), scanned(0xBBBB, b"b")])
    assert chosen is None
    assert "several candidates" in reason and "0xAAAA" in reason and "--sem-pid" in reason


def test_select_sem_override_picks_that_pid_even_if_several():
    a, b = scanned(0xAAAA, b"a"), scanned(0xBBBB, b"b")
    assert select_sem([a, b], sem_pid=0xBBBB)[0] is b


def test_select_sem_override_can_pick_a_bare_evo_pid():
    evo = scanned(0x0200)
    assert select_sem([evo], sem_pid=0x0200)[0] is evo


def test_select_sem_override_not_present():
    chosen, reason = select_sem([scanned(0xAAAA)], sem_pid=0xBBBB)
    assert chosen is None and "0xBBBB" in reason


def test_on_devices_publishes_the_reason_and_drives_the_chosen_one():
    async def go():
        env = Env()
        await env.core.on_devices([scanned(0x0200, b"a"), scanned(0xBEEF, b"b")])
        return env
    env = run(go())
    sem = env.hub.snapshot()["sem"]
    assert env.opened == [b"a", b"b"]          # every LED-capable device is opened (identify)
    assert sem["pid"] == "0xBEEF" and sem["driving"] is True
    assert env.hub.snapshot()["hardware"][1]["has_sem"] is True


def test_on_devices_with_no_sem_publishes_why_and_drives_none():
    async def go():
        env = Env()
        await env.core.on_devices([scanned(0x0200, b"a")])
        return env
    env = run(go())
    assert env.opened == [b"a"] and "no SEM found" in env.hub.snapshot()["sem"]["reason"]


# ---- shutdown ----

DARK = to_configs({pos: Led("off", "solid", "") for pos in POSITIONS})


def test_shutdown_turns_every_led_dark_then_closes_the_device():
    async def go():
        env = Env()
        closed = []
        env.core._open = lambda path: SimpleNamespace(close=lambda: closed.append(path))
        await env.core.on_report(report())
        await env.core.set_device(scanned())
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        await env.core.drain()
        client = env.clients[0]
        await env.core.shutdown()
        return env, closed, client
    env, closed, client = run(go())
    assert env.writers[0].applied[-1] == DARK          # "dark = app not running" (§6.6)
    assert closed == [b"p1"] and env.core.writer is None
    assert client.stopped


def test_after_shutdown_nothing_relights_or_reopens():
    async def go():
        env = Env()
        await env.core.set_device(scanned())
        await env.core.shutdown()
        writes = len(env.writers[0].applied)
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        env.core.refresh()
        await env.core.on_devices([scanned()])
        await env.core.drain()
        return env, writes
    env, writes = run(go())
    assert len(env.writers) == 1 and len(env.writers[0].applied) == writes
    assert env.opened == [b"p1"]


def test_shutdown_without_a_device_is_harmless():
    async def go():
        env = Env()
        await env.core.shutdown()
        await env.core.shutdown()                      # twice: Ctrl-C then window close
    run(go())
