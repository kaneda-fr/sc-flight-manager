import os
import signal
import sys
import threading
from pathlib import Path

import pytest

from scfm.ui import console


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signal path")
def test_sigint_requests_quit_instead_of_raising():
    asked = threading.Event()
    old = signal.getsignal(signal.SIGINT)
    try:
        console.install(asked.set, threading.Event())
        os.kill(os.getpid(), signal.SIGINT)
        assert asked.wait(2)
    finally:
        signal.signal(signal.SIGINT, old)


class FakeKernel32:
    def __init__(self):
        self.names = []

    def CreateMutexW(self, _security, _owner, name):
        self.names.append(name)
        return 42


def test_the_running_app_holds_the_mutex_the_installer_looks_for():
    kernel32 = FakeKernel32()
    console.mark_running("win32", kernel32)
    script = (Path(__file__).parents[1] / "packaging" / "scfm.iss").read_text(encoding="utf-8")
    assert kernel32.names == [console.MUTEX] and f"AppMutex={console.MUTEX}\n" in script


def test_no_mutex_off_windows():
    kernel32 = FakeKernel32()
    console.mark_running("darwin", kernel32)
    assert kernel32.names == []
