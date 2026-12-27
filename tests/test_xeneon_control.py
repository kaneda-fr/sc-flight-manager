"""The Xeneon's backlight, and iCUE's own switch between its widgets and the desktop."""
import asyncio
import json
import sys

import pytest
from aiohttp.test_utils import TestClient, TestServer

from scfm.display import control
from scfm.display.control import KEYS, XeneonControl
from scfm.ui.server import StatusHub, make_app


class Panel:
    """A fake screen: iCUE's switch key turns its widgets on and off."""

    def __init__(self, light=60, front="icue", obeys=True, present=True):
        self.light, self.shown, self.obeys, self.present = light, front, obeys, present
        self.pressed, self.game = [], False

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

    def press(self, key):
        self.pressed.append(key)
        if self.obeys:
            self.shown = "scfm" if self.shown == "icue" else "icue"


def run(panel, go, path=None, key="F13"):
    async def main():
        hub = StatusHub()
        c = XeneonControl(hub, path, panel=panel, pause=0)
        await c.load()
        if key:
            await c.set_key(key)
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
    assert panel.pressed == ["F13", "F13"] and panel.shown == "icue"


def test_a_screen_that_shows_the_desktop_is_never_switched():
    async def go(c, _hub):
        await c.cockpit(True)
        await c.cockpit(False)
    panel = Panel(front="scfm")
    run(panel, go)
    assert panel.pressed == []


def test_widgets_the_player_brought_back_stay():
    async def go(c, _hub):
        await c.cockpit(True)
        panel.shown = "icue"
        await c.cockpit(False)
    panel = Panel()
    run(panel, go)
    assert panel.pressed == ["F13"] and panel.shown == "icue"


def test_a_key_icue_does_not_answer_is_pressed_once_and_reported():
    async def go(c, hub):
        await c.cockpit(True)
        assert "iCUE did not switch" in hub.snapshot()["xeneon_control"]["message"]
        await c.cockpit(False)
    panel = Panel(obeys=False)
    run(panel, go)
    assert panel.pressed == ["F13"]


def test_without_a_key_nothing_is_ever_pressed():
    async def go(c, _hub):
        await c.cockpit(True)
        await c.cockpit(False)
        with pytest.raises(control.ControlUnavailable):
            await c.switch()
    panel = Panel()
    run(panel, go, key=None)
    assert panel.pressed == []


def test_a_key_the_game_knows_is_not_pressed_while_the_game_is_in_front():
    async def go(c, _hub):
        await c.cockpit(True)
        with pytest.raises(control.ControlUnavailable):
            await c.switch()
    panel = Panel()
    panel.game = True
    run(panel, go, key="Ctrl+Shift+D")
    assert panel.pressed == []


def test_the_key_is_kept_and_only_a_known_one_is_accepted(tmp_path):
    path = tmp_path / "xeneon.json"

    async def go(c, _hub):
        with pytest.raises(ValueError):
            await c.set_key("W")
    run(Panel(), go, path, key="F15")
    assert json.loads(path.read_text()) == {"key": "F15"}

    async def again(_c, hub):
        assert hub.snapshot()["xeneon_control"]["key"] == "F15"
    run(Panel(), again, path, key=None)
    path.write_text('{"key": "W"}')

    async def refused(_c, hub):
        assert hub.snapshot()["xeneon_control"]["key"] is None
    run(Panel(), refused, path, key=None)


def test_no_xeneon_nothing_to_control():
    async def go(c, hub):
        assert hub.snapshot()["xeneon_control"]["present"] is False
        await c.cockpit(True)
        with pytest.raises(control.ControlUnavailable):
            await c.switch()
    panel = Panel(present=False)
    run(panel, go)
    assert panel.pressed == []


def test_the_page_controls_it():
    async def go(c, hub):
        async with TestClient(TestServer(make_app(hub, xeneon=c))) as client:
            async def post(status, **body):
                r = await client.post("/api/xeneon", json=body)
                assert r.status == status, await r.text()
            await post(200, op="backlight", value=20)
            await post(400, op="backlight", value=200)
            await post(200, op="key", value="F14")
            await post(400, op="key", value="W")
            await post(200, op="switch")
            await post(200, op="teach")
            await post(400, op="fire")
            r = await client.post("/api/xeneon", json={"op": "switch"}, headers={"Origin": "http://evil.example"})
            assert r.status == 403
    panel = Panel()
    run(panel, go)
    assert panel.light == 20 and panel.pressed == ["F14", "F14"]


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
def test_windows_answers_for_a_real_screen(capsys):
    from scfm.display.xeneon import list_displays
    panel = control.WindowsPanel(find=lambda: list_displays()[0])
    front = panel.front()
    try:
        light = panel.backlight()
    except OSError as error:                # a virtual machine's screen has no DDC/CI
        light = error
    panel.press("F24")
    with capsys.disabled():
        print(f"\nscreen control: front {front}, backlight {light!r}, game in front {panel.game_in_front()}")
    assert front[0] in ("icue", "scfm", "other") and all(len(codes) for codes in KEYS.values())
