"""Installing an update from the button: download, check, hand over to the installer, close."""
import asyncio
import hashlib
import re
import sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from scfm.ui.server import StatusHub
from scfm.update_check import UpdateCheck
from scfm.update_install import ARGUMENTS, InstallFailed, download, installer_of, is_installed, start_installer

SETUP = b"MZ" + b"setup" * 50_000
SHA = hashlib.sha256(SETUP).hexdigest()


def release(tag="v0.1.8", **asset):
    return {"tag_name": tag, "draft": False, "assets": [
        {"name": "SCFM-windows.zip", "size": 5, "digest": "sha256:" + "0" * 64, "state": "uploaded"},
        {"name": "SCFM-Setup.exe", "size": len(SETUP), "digest": f"sha256:{SHA}", "state": "uploaded", **asset}]}


# ---- what GitHub says of the installer ----

def test_the_installer_of_a_version_with_its_size_and_checksum():
    assert installer_of([release("v0.1.7", size=9), release()], "0.1.8") == (len(SETUP), SHA)


@pytest.mark.parametrize("asset", [{"digest": None}, {"digest": "md5:12"}, {"digest": "sha256:zz"}, {"size": 0},
                                   {"size": "9"}, {"size": 10**10}, {"name": "other.exe"}, {"state": "starter"}])
def test_an_installer_that_cannot_be_checked_is_not_offered(asset):
    assert installer_of([release(**asset)], "0.1.8") is None


def test_no_installer_in_odd_answers():
    assert installer_of([None, {}, {"tag_name": "v0.1.8", "assets": "x"}, {"tag_name": "v0.1.8", "assets": [None]}],
                        "0.1.8") is None


# ---- the download ----

def served(body, test, status=200):
    async def go():
        async def setup(_request):
            return web.Response(body=body, status=status)
        app = web.Application()
        app.add_routes([web.get("/setup", setup)])
        async with TestServer(app) as server:
            await test(str(server.make_url("/setup")))
    asyncio.run(go())


def test_a_good_download_is_kept_and_tells_how_far_it_is(tmp_path):
    async def go(url):
        seen = []
        file = await download(url, tmp_path / "update", "0.1.8", len(SETUP), SHA, seen.append, hosts=("127.0.0.1",))
        assert file.read_bytes() == SETUP and file.name == "SCFM-Setup-0.1.8.exe"
        assert seen == sorted(set(seen)) and seen[-1] == 100
        assert [f.name for f in file.parent.iterdir()] == [file.name]
    served(SETUP, go)


@pytest.mark.parametrize("body, status", [(SETUP[:-1] + b"x", 200), (SETUP[:-9], 200), (SETUP + b"more", 200), (b"", 404)])
def test_a_bad_download_is_refused_and_deleted(tmp_path, body, status):
    async def go(url):
        with pytest.raises(InstallFailed):
            await download(url, tmp_path, "0.1.8", len(SETUP), SHA, lambda _p: None, hosts=("127.0.0.1",))
        assert list(tmp_path.iterdir()) == []
    served(body, go, status)


def test_a_download_sent_elsewhere_is_refused(tmp_path):
    async def go(url):
        with pytest.raises(InstallFailed):
            await download(url, tmp_path, "0.1.8", len(SETUP), SHA, lambda _p: None)
        assert list(tmp_path.iterdir()) == []
    served(SETUP, go)


# ---- the button ----

def run(test, *, launch=lambda _file: None, fetch=None, folder=Path("unused"), releases=None):
    async def go():
        done, hub = [], StatusHub()

        async def releases_():
            return releases or [release()]

        async def fetched(url, folder, version, size, sha, progress, **_):
            done.append(("download", url, version, size, sha))
            progress(40)
            return folder / "SCFM-Setup-0.1.8.exe"

        def started(file):
            launch(file)
            done.append(("launch", file.name))
        update = UpdateCheck(hub, None, "0.1.7", fetch=releases_, folder=folder, download=fetch or fetched,
                             launch=None if launch is None else started, close=lambda: done.append(("close",)))
        await update.op("check")
        await test(update, hub, done)
    asyncio.run(go())


async def finished(hub):
    for _ in range(200):
        if hub.snapshot()["update"]["install"] is None:
            return
        await asyncio.sleep(.005)
    raise AssertionError("still installing")


def test_install_downloads_launches_and_only_then_closes():
    async def go(update, hub, done):
        assert hub.snapshot()["update"]["can_install"] is True
        out = await update.op("install")
        assert out["install"] == {"step": "downloading", "percent": 0}
        for _ in range(200):
            if ("close",) in done:
                break
            await asyncio.sleep(.005)
        assert done == [("download", "https://github.com/kaneda-fr/sc-flight-manager/releases/download/v0.1.8/SCFM-Setup.exe",
                         "0.1.8", len(SETUP), SHA), ("launch", "SCFM-Setup-0.1.8.exe"), ("close",)]
        assert hub.snapshot()["update"]["install"]["step"] == "closing"
    run(go)


def test_a_second_press_and_a_check_do_not_disturb_an_install():
    gate, asked = asyncio.Event(), []

    async def slow(*_args, **_kw):
        asked.append(1)
        await gate.wait()
        raise InstallFailed("stop here")

    async def go(update, hub, done):
        await update.op("install")
        await asyncio.sleep(.01)
        await update.op("install")
        out = await update.op("check")
        assert out["state"] == "available" and out["install"] and asked == [1]
        gate.set()
        await finished(hub)
    run(go, fetch=slow)


def test_a_failed_download_says_so_and_scfm_stays_open():
    async def broken(*_args, **_kw):
        raise InstallFailed("The download is damaged.")

    async def go(update, hub, done):
        await update.op("install")
        await finished(hub)
        now = hub.snapshot()["update"]
        assert (now["state"], now["message"], done) == ("available", "The download is damaged.", [])
    run(go, fetch=broken)


def test_an_installer_that_windows_blocks_leaves_scfm_open():
    def blocked(_file):
        raise OSError("blocked by policy")

    async def go(update, hub, done):
        await update.op("install")
        await finished(hub)
        assert hub.snapshot()["update"]["message"] and ("close",) not in done
    run(go, launch=blocked)


def test_only_an_installed_copy_with_a_checked_installer_offers_it():
    async def go(update, hub, done):
        assert hub.snapshot()["update"]["can_install"] is False
        with pytest.raises(ValueError):
            await update.op("install")
        assert done == []
    run(go, launch=None)
    run(go, releases=[release(digest=None)])


def test_old_installers_are_cleared_at_launch(tmp_path):
    for name in ("SCFM-Setup-0.1.7.exe", "SCFM-Setup-0.1.8.exe.part", "mine.txt"):
        (tmp_path / name).write_text("x")
    asyncio.run(UpdateCheck(StatusHub(), None, "0.1.8", folder=tmp_path).load())
    assert [f.name for f in tmp_path.iterdir()] == ["mine.txt"]


def test_installed_means_windows_and_an_uninstaller_beside_the_program(tmp_path):
    exe = tmp_path / "scfm.exe"
    assert not is_installed("win32", True, exe)
    (tmp_path / "unins000.exe").write_text("")
    assert is_installed("win32", True, exe)
    assert not is_installed("win32", False, exe) and not is_installed("darwin", True, exe)


# ---- the handover ----

class Handover:
    def __init__(self, error=None):
        self.did, self.error = [], error

    def hand_over(self):
        self.did.append("hand over")

    def take_back(self):
        self.did.append("take back")

    def popen(self, command, **options):
        self.did.append("start")
        self.command, self.options = command, options
        if self.error:
            raise self.error


def test_the_lock_is_handed_over_before_the_installer_starts(tmp_path):
    h = Handover()
    start_installer(tmp_path / "setup.exe", popen=h.popen, lock=h)
    assert h.did == ["hand over", "start"]
    assert h.command == [str(tmp_path / "setup.exe"), *ARGUMENTS] and h.options["cwd"] == str(tmp_path)
    assert h.options["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"        # it goes on to the new SCFM
    h = Handover(OSError("blocked"))
    with pytest.raises(OSError):
        start_installer(tmp_path / "setup.exe", popen=h.popen, lock=h)
    assert h.did == ["hand over", "start", "take back"]


def test_the_installer_script_knows_what_scfm_sends_it():
    from scfm.ui.console import CLOSING
    script = (Path(__file__).parents[1] / "packaging" / "scfm.iss").read_text(encoding="utf-8")
    assert f"CheckForMutexes('{CLOSING}')" in script
    assert "/SILENT" in ARGUMENTS and "/SUPPRESSMSGBOXES" not in ARGUMENTS      # a problem must be seen
    (own,) = [a for a in ARGUMENTS if "=" in a]
    name, value = re.fullmatch(r"/(\w+)=(\w+)", own).groups()
    assert f"{{param:{name}|0}}') = '{value}'" in script


@pytest.mark.skipif(sys.platform != "win32", reason="Windows mutexes")
def test_the_real_mutexes_change_hands(monkeypatch):
    import ctypes

    from scfm.ui import console
    kernel32 = ctypes.WinDLL("kernel32")

    def held(name):
        handle = kernel32.OpenMutexW(0x00100000, False, name)
        if handle:
            kernel32.CloseHandle(handle)
        return bool(handle)
    monkeypatch.setattr(console, "_held", {})
    console.mark_running()
    try:
        assert held(console.MUTEX) and not held(console.CLOSING)
        console.hand_over()
        assert not held(console.MUTEX) and held(console.CLOSING)
    finally:
        console.take_back()
    assert held(console.MUTEX) and not held(console.CLOSING)
