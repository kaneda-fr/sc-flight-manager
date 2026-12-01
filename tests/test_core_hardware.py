"""Per-device writers, the identify overlay, the LED id map and the hardware payload."""
import asyncio
import threading
import time

import pytest

from test_core import Env, gear_frame, report, run, scanned
from scfm.policy import POSITIONS, Led, evaluate, to_configs
from scfm.vkb.ledmap import LedMap
from scfm.vkb.protocol import Bicolor, ColorMode, LedConfig, Pattern, bicolor

SEM_PID, EVO_PID = 0xBEEF, 0x0200
SEM_IDS = {"A1": 12, "A2": 13, "B1": 14, "B2": 15, "B3": 16, "GEAR_L": 17, "GEAR_C": 18, "GEAR_R": 19}
BLINK = lambda i: LedConfig(i, (7, 7, 7), (0, 0, 0), Pattern.FAST, ColorMode.COLOR1)
DARK = lambda i: bicolor(i, Bicolor.OFF)


def two_devices():
    return [scanned(EVO_PID, b"evo"), scanned(SEM_PID, b"sem")]


def writer(env, path):
    return env.writers[env.opened.index(path)]


async def setup(env=None, devices=None):
    env = env or Env()
    await env.core.on_report(report())
    await env.core.on_devices(devices or two_devices())
    env.core.on_link("live")
    env.core.on_frame(gear_frame())
    await env.core.drain()
    return env


def policy_configs(env):
    return to_configs(evaluate(env.core.store.snapshot(env.clock()), "combat"), led_ids=SEM_IDS)


def last_for(w, led_id):
    for batch in reversed(w.applied):
        for c in batch:
            if c.led_id == led_id:
                return c
    return None


def hw(env):
    return {d["key"]: d for d in env.hub.snapshot()["hardware"]}


def led(env, key, slot):
    return next(l for l in hw(env)[key]["leds"] if l["slot"] == slot)


# ---- per-device writers ----

def test_every_led_capable_device_gets_a_writer_but_policy_goes_only_to_the_sem():
    async def go():
        env = await setup()
        return env
    env = run(go())
    assert env.opened == [b"evo", b"sem"]
    assert writer(env, b"evo").applied == []              # the policy never touches an EVO-only device
    assert writer(env, b"sem").applied[-1] == policy_configs(env)
    assert last_for(writer(env, b"sem"), 17).color1 == (0, 3, 0)      # GEAR_L green on the shifted id


def test_devices_without_led_interface_are_not_opened():
    async def go():
        env = Env()
        await env.core.on_devices([scanned(EVO_PID, b"a", led=False), scanned(SEM_PID, b"b")])
        return env
    assert run(go()).opened == [b"b"]


def test_keys_are_the_pid_and_get_an_index_when_two_devices_share_one():
    async def go():
        env = Env()
        await env.core.on_devices([scanned(EVO_PID, b"l"), scanned(EVO_PID, b"r"), scanned(0x0201, b"x")])
        return env
    assert [d["key"] for d in run(go()).hub.snapshot()["hardware"]] == ["0x0200#0", "0x0200#1", "0x0201"]


def test_writes_to_one_device_are_never_concurrent_and_devices_are_independent():
    async def go():
        env = Env()
        await env.core.on_devices(two_devices())
        state = {}
        for path in (b"evo", b"sem"):
            w, real = writer(env, path), writer(env, path).apply
            st = state[path] = {"active": 0, "peak": 0}

            def apply(configs, w=w, real=real, st=st):
                st["active"] += 1
                st["peak"] = max(st["peak"], st["active"])
                try:
                    time.sleep(0.02)
                    return real(configs)
                finally:
                    st["active"] -= 1
            w.apply = apply
        env.core.on_link("live")
        for i, name in enumerate(("DEPLOYED", "RETRACTED", "DEPLOYING", "DEPLOYED")):
            env.core.on_frame(gear_frame(name))
            env.core.identify("0x0200", 10 + i)
            env.core.identify("0xBEEF", 20 + i)
            await asyncio.sleep(0.005)
        await env.core.drain()
        return state
    state = run(go())
    assert state[b"evo"]["peak"] == 1 and state[b"sem"]["peak"] == 1


def test_a_failing_device_does_not_take_the_others_down():
    async def go():
        env = await setup()
        writer(env, b"evo").ok = False
        env.core.identify("0x0200", 10)
        await env.core.drain()
        assert hw(env)["0x0200"]["driving"] is False and hw(env)["0x0200"]["error"]
        assert hw(env)["0xBEEF"]["driving"] is True and hw(env)["0xBEEF"]["error"] is None
        env.core.on_frame(gear_frame("RETRACTED"))
        await env.core.drain()
        n_sem = len(writer(env, b"sem").applied)
        await env.core.on_devices(two_devices())        # next scan reopens only the failed one
        await env.core.drain()
        return env, n_sem
    env, n_sem = run(go())
    assert env.opened == [b"evo", b"sem", b"evo"] and hw(env)["0x0200"]["driving"] is True
    assert env.writers[2].resets == 1 and len(writer(env, b"sem").applied) == n_sem


def test_a_device_that_vanishes_from_the_scan_is_closed_and_unlisted():
    async def go():
        env = await setup()
        await env.core.on_devices([scanned(SEM_PID, b"sem")])
        return env
    env = run(go())
    assert list(hw(env)) == ["0xBEEF"] and env.opened == [b"evo", b"sem"]


# ---- identify ----

def test_identify_blinks_a_sem_led_then_restores_the_policy_state():
    async def go():
        env = await setup()
        sem = writer(env, b"sem")
        env.core.identify("0xBEEF", 17)
        await env.core.drain()
        assert last_for(sem, 17) == BLINK(17)
        assert led(env, "0xBEEF", "GEAR_L")["identifying"] is True
        env.clock.t += 3.1
        env.core.refresh()
        await env.core.drain()
        return env
    env = run(go())
    assert last_for(writer(env, b"sem"), 17) == next(c for c in policy_configs(env) if c.led_id == 17)
    assert led(env, "0xBEEF", "GEAR_L")["identifying"] is False


def test_identify_blinks_an_evo_led_then_darkens_it():
    async def go():
        env = await setup()
        evo = writer(env, b"evo")
        env.core.identify("0x0200", 10)
        await env.core.drain()
        assert evo.applied[-1] == [BLINK(10)]
        env.clock.t += 3.1
        env.core.refresh()
        await env.core.drain()
        return env
    env = run(go())
    assert writer(env, b"evo").applied[-1] == [DARK(10)]


def test_the_blink_lights_whatever_channels_the_led_has():
    c = BLINK(5)
    assert c.color1 == (7, 7, 7) and c.pattern is Pattern.FAST and c.color_mode is ColorMode.COLOR1


def test_expiry_is_driven_by_the_tick():
    async def go():
        env = await setup()
        env.core.identify("0x0200", 11, seconds=1.0)
        env.clock.t += 1.5
        tick = asyncio.get_running_loop().create_task(env.core.run_tick())
        await asyncio.sleep(0.05)
        tick.cancel()
        await env.core.drain()
        return env
    assert run(go()).writers[0].applied[-1] == [DARK(11)]


def test_a_newer_identify_restarts_the_timer():
    async def go():
        env = await setup()
        env.core.identify("0x0200", 10)
        env.clock.t += 2.0
        env.core.identify("0x0200", 10)
        env.clock.t += 2.0                      # 4 s after the first, 2 s after the second
        env.core.refresh()
        assert led(env, "0x0200", "GRIP_OVAL")["identifying"] is True
        env.clock.t += 1.1
        env.core.refresh()
        assert led(env, "0x0200", "GRIP_OVAL")["identifying"] is False
        await env.core.drain()
        return env
    assert run(go()).writers[0].applied[-1] == [DARK(10)]


def test_identify_rejects_unknown_devices_and_bad_ids():
    async def go():
        env = await setup()
        for dev, led_id in (("0x9999", 10), ("0x0200", 256), ("0x0200", -1), ("0x0200", "3"),
                            ("0x0200", True), (None, 10)):
            with pytest.raises(ValueError):
                env.core.identify(dev, led_id)
        await env.core.drain()
        return env
    env = run(go())
    assert writer(env, b"evo").applied == []


def test_identify_on_a_device_that_is_not_open_says_so():
    async def go():
        env = await setup()
        writer(env, b"evo").ok = False
        env.core.identify("0x0200", 10)
        await env.core.drain()
        with pytest.raises(ValueError, match="not open"):
            env.core.identify("0x0200", 10)
    run(go())


# ---- LED id map ----

def test_set_led_id_moves_a_policy_led_and_darkens_the_old_id():
    async def go():
        env = await setup()
        sem = writer(env, b"sem")
        env.core.set_led_id("0xBEEF", "GEAR_L", 30)
        await env.core.drain()
        assert last_for(sem, 17) == DARK(17)
        assert last_for(sem, 30).color1 == (0, 3, 0)            # green, as GEAR_L was
        assert 30 in env.leds and 17 not in env.leds            # the leds payload follows
        assert led(env, "0xBEEF", "GEAR_L")["id"] == 30
        return env
    env = run(go())
    assert env.core.ledmap.get(SEM_PID, True)["GEAR_L"] == 30


def test_clearing_a_sem_slot_darkens_it_and_stops_driving_it():
    async def go():
        env = await setup()
        env.core.set_led_id("0xBEEF", "GEAR_L", None)
        await env.core.drain()
        return env
    env = run(go())
    sem = writer(env, b"sem")
    assert last_for(sem, 17) == DARK(17) and len(env.leds) == 7
    assert led(env, "0xBEEF", "GEAR_L")["id"] is None


def test_set_led_id_on_an_evo_slot_only_updates_the_map():
    async def go():
        env = await setup()
        env.core.set_led_id("0x0200", "BASE_2", 1)
        env.core.identify("0x0200", 1)
        await env.core.drain()
        return env
    env = run(go())
    assert led(env, "0x0200", "BASE_2")["id"] == 1 and env.core.ledmap.get(EVO_PID, False)["BASE_2"] == 1
    assert writer(env, b"evo").applied[-1] == [BLINK(1)]


def test_set_led_id_validates():
    async def go():
        env = await setup()
        for args in (("0x9999", "BASE_1", 1), ("0x0200", "GEAR_L", 1),      # no SEM on this device
                     ("0x0200", "NOPE", 1), ("0x0200", "BASE_1", 256)):
            with pytest.raises(ValueError):
                env.core.set_led_id(*args)
    run(go())


def test_map_is_loaded_from_disk(tmp_path):
    path = tmp_path / "map.json"
    LedMap(path).set(SEM_PID, "GEAR_L", 15)

    async def go():
        env = Env(ledmap=LedMap(path))
        await env.core.on_devices(two_devices())
        env.core.on_link("live")
        env.core.on_frame(gear_frame())
        await env.core.drain()
        return env
    env = run(go())
    assert last_for(writer(env, b"sem"), 15).color1 == (0, 3, 0)


# ---- hardware payload ----

def test_hardware_payload_shape():
    async def go():
        env = await setup()
        env.core.identify("0x0200", 11)
        return env
    env = run(go())
    snap = env.hub.snapshot()["hardware"]
    assert [d["key"] for d in snap] == ["0x0200", "0xBEEF"]
    evo, sem = snap
    assert evo["name"] == "Gladiator EVO R" and evo["has_sem"] is False
    assert sem["name"] == "EVO + SEM (PID unknown)" and sem["has_sem"] is True
    assert evo["driving"] is True and evo["error"] is None
    assert [l["slot"] for l in evo["leds"]] == ["GRIP_OVAL", "GRIP_ROUND", "BASE_1", "BASE_2"]
    assert [l["label"] for l in evo["leds"]] == ["Grip oval", "Grip round", "Base right", "Base left"]
    assert [l["id"] for l in evo["leds"]] == [10, 11, 0, 0]
    oval, rnd = evo["leds"][:2]
    assert oval == {"slot": "GRIP_OVAL", "label": "Grip oval", "id": 10, "color": "off",
                    "pattern": "solid", "reason": "not driven by the app", "channel": 1, "identifying": False}
    assert rnd["identifying"] is True
    assert [l["slot"] for l in sem["leds"]] == ["GRIP_OVAL", "GRIP_ROUND", "BASE_1", "BASE_2",
                                                "A1", "A2", "B1", "B2", "B3", "GEAR_L", "GEAR_C", "GEAR_R"]
    gl = led(env, "0xBEEF", "GEAR_L")
    assert (gl["id"], gl["color"], gl["pattern"]) == (17, "green", "solid") and gl["reason"]


def test_unknown_non_sem_devices_are_named_by_pid():
    async def go():
        env = Env()
        await env.core.on_devices([scanned(0xAAAA, b"a"), scanned(0xBBBB, b"b")])   # ambiguous: no SEM
        return env
    snap = run(go()).hub.snapshot()["hardware"]
    assert [d["name"] for d in snap] == ["VKB 0xAAAA", "VKB 0xBBBB"]
    assert not any(d["has_sem"] for d in snap)


def test_hardware_is_empty_without_devices_and_leds_still_publish():
    env = Env()
    snap = env.hub.snapshot()
    assert snap["hardware"] == [] and len(snap["leds"]) == 8


def test_known_nxt_sem_pid_uses_inventory_ids_and_its_name():
    async def go():
        env = Env()
        await env.core.on_devices([scanned(0x2204, b"n")])
        return env
    env = run(go())
    assert hw(env)["0x2204"]["name"] == "Gladiator NXT + SEM"
    assert led(env, "0x2204", "GEAR_L")["id"] == 15


# ---- shutdown ----

def test_shutdown_darkens_every_led_written_on_every_device():
    async def go():
        env = await setup()
        env.core.identify("0x0200", 11)
        await env.core.drain()
        await env.core.shutdown()
        return env
    env = run(go())
    assert writer(env, b"evo").applied[-1] == [DARK(11)]
    off = to_configs({p: Led("off", "solid", "") for p in POSITIONS}, led_ids=SEM_IDS)
    assert writer(env, b"sem").applied[-1] == off
    assert env.core.writer is None


def test_unassigned_slot_is_skipped_by_to_configs():
    ids = {**SEM_IDS, "GEAR_L": None}
    configs = to_configs({"G1": Led("green", "solid", ""), "A1": Led("red", "solid", "")}, led_ids=ids)
    assert [c.led_id for c in configs] == [12]


# ---- the base LED: one id, two channels (MobiFlight: Sys.Blue bit 0, Sys.Red bit 1) ----

def test_both_base_leds_are_id_0_on_their_own_channel():
    env = run(setup())
    right, left = led(env, "0x0200", "BASE_1"), led(env, "0x0200", "BASE_2")
    assert (right["id"], right["channel"]) == (0, 1) and (left["id"], left["channel"]) == (0, 2)


@pytest.mark.parametrize("channels,expected", [
    ((1,), LedConfig(0, (7, 7, 7), (0, 0, 0), Pattern.FAST, ColorMode.COLOR1)),
    ((2,), LedConfig(0, (0, 0, 0), (7, 7, 7), Pattern.FAST, ColorMode.COLOR2)),
    ((1, 2), LedConfig(0, (7, 7, 7), (7, 7, 7), Pattern.FAST, ColorMode.COLOR1_PLUS_2)),
])
def test_identify_blinks_only_the_requested_channel(channels, expected):
    async def go():
        env = await setup()
        for ch in channels:
            env.core.identify("0x0200", 0, channel=ch)
        await env.core.drain()
        return env
    env = run(go())
    assert writer(env, b"evo").applied[-1] == [expected]
    assert led(env, "0x0200", "BASE_2")["identifying"] is (2 in channels)


def test_identify_rejects_a_bad_channel():
    env = run(setup())
    with pytest.raises(ValueError):
        env.core.identify("0x0200", 0, channel=3)
