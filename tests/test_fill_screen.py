"""The cockpit window covers its whole screen on Windows."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scfm.ui.fill_screen import cover

SCREEN = (1920, 0, 2560, 720)


class FakeDesktop:
    """A window that ends up at `results` in turn, then wherever it is asked to go."""
    def __init__(self, *results):
        self.results, self.placed, self.now = list(results), [], (1920, 0, 2544, 681)

    def screen(self):
        return SCREEN

    def rect(self):
        return self.now

    def place(self, bounds):
        self.placed.append(bounds)
        self.now = self.results.pop(0) if self.results else bounds


def test_a_window_that_lost_its_border_is_stretched_to_the_screen():
    desktop = FakeDesktop()
    assert cover(desktop) == ((1920, 0, 2544, 681), SCREEN)
    assert desktop.placed == [SCREEN]


def test_a_window_already_right_is_left_alone():
    desktop = FakeDesktop()
    desktop.now = SCREEN
    assert cover(desktop) == (SCREEN, SCREEN) and desktop.placed == []


def test_a_window_windows_rescaled_on_the_way_is_placed_again():
    desktop = FakeDesktop((1920, 0, 3840, 1080))        # moved between screens of different scale
    assert cover(desktop, pause=0)[1] == SCREEN and len(desktop.placed) == 2


def test_it_gives_up_when_the_window_never_fits():
    small = (1920, 0, 100, 100)
    desktop = FakeDesktop(*[small] * 50)
    assert cover(desktop, pause=0)[1] == small and len(desktop.placed) < 10


REAL_WINDOW = r"""
import functools, http.server, json, sys, tempfile, threading, time
from scfm.display.xeneon import list_displays
from scfm.ui import fill_screen, shell
from scfm.ui.placement import plan_cockpit_window

pages = functools.partial(http.server.SimpleHTTPRequestHandler, directory=tempfile.mkdtemp())
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), pages)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/"
screen = next(d for d in list_displays() if d.primary)
seen, done, real = [], threading.Event(), fill_screen.cover

def cover(desktop, **kw):
    seen.append(real(desktop, **kw))
    time.sleep(2)                       # still right once everything has settled?
    seen.append(desktop.rect())
    done.set()

fill_screen.cover = cover
app = shell.Shell(url, on_reprobe=lambda: None, cockpit_url=url, tray=False,
                  cockpit_spec=plan_cockpit_window(screen))

def finish():
    done.wait(60)
    print(json.dumps({"screen": [screen.x, screen.y, screen.width, screen.height], "seen": seen}), flush=True)
    app.quit()

threading.Thread(target=finish, daemon=True).start()
app.run()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="opens a real Windows window")
def test_a_real_cockpit_window_covers_its_screen(capsys):
    run = subprocess.run([sys.executable, "-c", REAL_WINDOW], cwd=Path(__file__).parent.parent,
                         capture_output=True, text=True, timeout=120)
    lines = [line for line in run.stdout.splitlines() if line.startswith("{")]
    assert lines, run.stderr[-2000:]
    found = json.loads(lines[-1])
    with capsys.disabled():
        print(f"\nreal cockpit window: {found}")       # the size before the correction, in the build log
    assert len(found["seen"]) == 2 and found["seen"][1] == found["screen"]
