import os
import signal
import sys
import threading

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
