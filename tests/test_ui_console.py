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
        return id(name)

    def CloseHandle(self, handle):
        self.names.remove(next(n for n in self.names if id(n) == handle))

    def SetDllDirectoryW(self, folder):
        self.folder = folder


@pytest.fixture(autouse=True)
def no_mutex_held(monkeypatch):
    monkeypatch.setattr(console, "_held", {})


def test_the_running_app_holds_the_mutex_the_installer_looks_for():
    kernel32 = FakeKernel32()
    console.mark_running("win32", kernel32)
    script = (Path(__file__).parents[1] / "packaging" / "scfm.iss").read_text(encoding="utf-8")
    assert kernel32.names == [console.MUTEX] and f"AppMutex={console.MUTEX}\n" in script


def test_an_installer_started_by_the_app_may_run_but_waits_for_its_end():
    kernel32 = FakeKernel32()
    console.mark_running("win32", kernel32)
    console.hand_over("win32", kernel32)
    assert kernel32.names == [console.CLOSING] and kernel32.folder is None
    console.take_back("win32", kernel32)
    assert kernel32.names == [console.MUTEX]


def test_no_mutex_off_windows():
    kernel32 = FakeKernel32()
    console.mark_running("darwin", kernel32)
    assert kernel32.names == []
