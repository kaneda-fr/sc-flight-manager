"""The Xeneon's backlight, and iCUE's own switch between its widgets and the desktop."""
import asyncio
import json
import sys

import pytest
from aiohttp.test_utils import TestClient, TestServer

from scfm.display import control
from scfm.display.control import XeneonControl
from scfm.ui.server import StatusHub, make_app


class Panel:
    """A fake screen: iCUE's switch key turns its widgets on and off."""

    def __init__(self, light=60, front="icue", obeys=True, present=True):
        self.light, self.shown, self.obeys, self.present = light, front, obeys, present
        self.pressed, self.game, self.taskbar, self.taskbar_calls = 0, False, True, 0

    def backlight(self):
        if self.light is None:
            raise OSError("no DDC/CI")
        return self.light

    def set_backlight(self, percent):
        self.backlight()
        self.light = percent

    def front(self):
        return (self.shown, f"{self.shown}.exe") if self.present else (None, None)

    def game_in_front(self):
        return self.game

    def show_taskbar(self, shown):
        self.taskbar, self.taskbar_calls = shown, self.taskbar_calls + 1

    def press(self):
        self.pressed += 1
        if self.obeys:
            self.shown = "scfm" if self.shown == "icue" else "icue"


def run(panel, go, path=None, icue=True):
    async def main():
        hub = StatusHub()
        c = XeneonControl(hub, path, panel=panel, pause=0)
        await c.load()
        if icue:
            await c.set_icue(True)
        await c.look()
        return await go(c, hub)
    return asyncio.run(main())


def test_the_backlight_is_read_once_and_set():
    async def go(c, hub):
        assert hub.snapshot()["xeneon_control"]["backlight"] == 60
        assert await c.set_backlight(35) == {"backlight": 35}
        assert hub.snapshot()["xeneon_control"]["backlight"] == 35
    panel = Panel()
    run(panel, go)
    assert panel.light == 35


@pytest.mark.parametrize("value", [-1, 101, 1.5, "50", None, True])
def test_a_backlight_out_of_range_is_refused(value):
    async def go(c, _hub):
        with pytest.raises(ValueError):
            await c.set_backlight(value)
    panel = Panel()
    run(panel, go)
    assert panel.light == 60


def test_a_screen_without_ddc_says_so_and_the_rest_works():
    async def go(c, hub):
        assert hub.snapshot()["xeneon_control"]["backlight"] is None
        with pytest.raises(control.ControlUnavailable):
            await c.set_backlight(50)
        await c.cockpit(True)
        assert hub.snapshot()["xeneon_control"]["front"] == "scfm"
    run(Panel(light=None), go)


def test_opening_the_cockpit_leaves_the_widgets_and_closing_it_brings_them_back():
    async def go(c, _hub):
        await c.cockpit(True)
        await c.cockpit(False)
        await c.cockpit(False)              # quitting says it again
    panel = Panel()
    run(panel, go)
    assert panel.pressed == 2 and panel.shown == "icue"


def test_a_screen_that_shows_the_desktop_is_never_switched():
    async def go(c, _hub):
        await c.cockpit(True)
        await c.cockpit(False)
    panel = Panel(front="scfm")
    run(panel, go)
    assert panel.pressed == 0


def test_widgets_the_player_brought_back_stay():
    async def go(c, _hub):
        await c.cockpit(True)
        panel.shown = "icue"
        await c.cockpit(False)
    panel = Panel()
    run(panel, go)
    assert panel.pressed == 1 and panel.shown == "icue"


def test_a_key_icue_does_not_answer_is_pressed_once_and_reported():
    async def go(c, hub):
        await c.cockpit(True)
        assert "iCUE did not switch" in hub.snapshot()["xeneon_control"]["message"]
        await c.cockpit(False)
    panel = Panel(obeys=False)
    run(panel, go)
    assert panel.pressed == 1


def test_turned_off_nothing_is_ever_pressed():
    async def go(c, _hub):
        await c.cockpit(True)
        await c.cockpit(False)
        with pytest.raises(control.ControlUnavailable):
            await c.switch()
    panel = Panel()
    run(panel, go, icue=False)
    assert panel.pressed == 0


def test_the_key_is_not_pressed_while_the_game_is_in_front():
    async def go(c, _hub):
        await c.cockpit(True)
        with pytest.raises(control.ControlUnavailable):
            await c.switch()
    panel = Panel()
    panel.game = True
    run(panel, go)
    assert panel.pressed == 0


def test_the_choice_is_kept(tmp_path):
    path = tmp_path / "xeneon.json"

    async def go(c, _hub):
        with pytest.raises(ValueError):
            await c.set_icue("yes")
    run(Panel(), go, path)
    assert json.loads(path.read_text()) == {"icue": True}

    async def again(_c, hub):
        assert hub.snapshot()["xeneon_control"]["icue"] is True
    run(Panel(), again, path, icue=False)


@pytest.mark.parametrize("saved, on", [('{"key": "Ctrl+Shift+D"}', True), ('{"key": "F13"}', False),
                                       ('{"key": null}', False), ('{"icue": "yes"}', False), ("[]", False), ("{", False)])
def test_a_choice_saved_by_0_1_5_is_read(tmp_path, saved, on):
    path = tmp_path / "xeneon.json"
    path.write_text(saved)

    async def go(_c, hub):
        assert hub.snapshot()["xeneon_control"]["icue"] is on
    run(Panel(), go, path, icue=False)


@pytest.mark.parametrize("icue", [True, False])
def test_the_taskbar_leaves_the_screen_while_the_cockpit_is_open(icue):
    async def go(c, _hub):
        assert panel.taskbar and not panel.taskbar_calls    # no cockpit: not ours to touch
        await c.cockpit(True)
        assert not panel.taskbar
        panel.taskbar = True                                # Windows brought it back
        await c.look()
        assert not panel.taskbar
        await c.cockpit(False)
        assert panel.taskbar
        await c.look()
        assert panel.taskbar
    panel = Panel()
    run(panel, go, icue=icue)


def test_a_taskbar_windows_keeps_does_not_cost_the_rest():
    async def go(c, _hub):
        await c.cockpit(True)
        await c.look()
        await c.cockpit(False)
    panel = Panel()

    def refuse(_shown):
        raise OSError("no")
    panel.show_taskbar = refuse
    run(panel, go)
    assert panel.pressed == 2


def test_no_xeneon_nothing_to_control():
    async def go(c, hub):
        assert hub.snapshot()["xeneon_control"]["present"] is False
        await c.cockpit(True)
        with pytest.raises(control.ControlUnavailable):
            await c.switch()
    panel = Panel(present=False)
    run(panel, go)
    assert panel.pressed == 0


def test_the_page_controls_it():
    async def go(c, hub):
        async with TestClient(TestServer(make_app(hub, xeneon=c))) as client:
            async def post(status, **body):
                r = await client.post("/api/xeneon", json=body)
                assert r.status == status, await r.text()
            await post(200, op="backlight", value=20)
            await post(400, op="backlight", value=200)
            await post(200, op="icue", value=True)
            await post(400, op="icue", value="W")
            await post(200, op="switch")
            await post(400, op="fire")
            r = await client.post("/api/xeneon", json={"op": "switch"}, headers={"Origin": "http://evil.example"})
            assert r.status == 403
    panel = Panel()
    run(panel, go)
    assert panel.light == 20 and panel.pressed == 1


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
def test_windows_answers_for_a_real_screen(capsys):
    from scfm.display.xeneon import list_displays
    panel = control.WindowsPanel(find=lambda: list_displays()[0])
    front = panel.front()
    try:
        light = panel.backlight()
    except OSError as error:                # a virtual machine's screen has no DDC/CI
        light = error
    panel.press()
    panel.show_taskbar(False)               # the main taskbar is never touched
    main = panel._user32.FindWindowW("Shell_TrayWnd", None)
    assert not main or panel._user32.IsWindowVisible(main)
    panel.show_taskbar(True)
    with capsys.disabled():
        print(f"\nscreen control: front {front}, backlight {light!r}, game in front {panel.game_in_front()}")
    assert front[0] in ("icue", "scfm", "other")
