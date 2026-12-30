"""New pictures are found without listing the folder at each look."""
import os
import sys

import pytest

from scfm.gamedata import files, shell_folder
from scfm.gamedata.files import GameFiles, PictureWatch


@pytest.fixture
def rig(tmp_path, monkeypatch):
    class Rig:
        now, lists, reads, flag, exe = 0.0, 0, 0, None, tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"

        def shoot(self, name, at=200, size=3):
            path = self.folder / name
            path.write_bytes(b"p" * size)
            os.utime(path, (at, at))

        def look(self, waiting=()):
            return [p.name for p, _ in self.watch.look(100, waiting)]
    r = Rig()
    r.folder = tmp_path / "LIVE" / "ScreenShots"
    r.folder.mkdir(parents=True)
    (tmp_path / "LIVE" / "Data.p4k").touch()
    game = GameFiles(lambda: r.exe, None)
    r.watch = PictureWatch(game, lambda: r.now, lambda folder: r.flag)
    scan, path = os.scandir, game.path

    def listed(folder):
        r.lists += 1
        return scan(folder)

    def searched():
        r.reads += 1
        return path()
    monkeypatch.setattr(files.os, "scandir", listed)
    monkeypatch.setattr(game, "path", searched)
    monkeypatch.setattr(files, "USUAL", ())
    return r


def test_the_folder_is_listed_only_when_it_changed(rig):
    rig.shoot("old.jpg", at=50)
    assert rig.look() == [] and rig.lists == 1
    for _ in range(20):
        rig.look()
    assert rig.lists == 1 and rig.reads == 1            # nor is the game searched for again
    rig.shoot("new.jpg")
    os.utime(rig.folder, (300, 300))                    # as the disk does, whatever its clock's step
    assert rig.look() == ["new.jpg"] and rig.lists == 2
    assert rig.look() == [] and rig.look(["new.jpg"]) == ["new.jpg"] and rig.lists == 2


def test_once_a_minute_it_is_listed_anyway(rig):
    rig.look()
    kept = os.stat(rig.folder).st_mtime_ns
    rig.shoot("new.jpg")
    os.utime(rig.folder, ns=(kept, kept))               # a disk that does not date its folders
    assert rig.look() == []
    rig.now = 60
    assert rig.look() == ["new.jpg"]


def test_no_folder_yet_no_game_then_another_game(rig, tmp_path):
    rig.exe = None
    assert rig.look() == [] and rig.look() == [] and rig.reads == 1
    rig.exe = tmp_path / "PTU" / "Bin64" / "StarCitizen.exe"
    (tmp_path / "PTU").mkdir()
    (tmp_path / "PTU" / "Data.p4k").touch()
    assert rig.look() == [] and rig.look() == []        # its folder comes with the first picture
    rig.folder = tmp_path / "PTU" / "ScreenShots"
    rig.folder.mkdir()
    rig.shoot("first.jpg")
    assert rig.look() == ["first.jpg"]


def test_only_pictures(rig):
    for name in ("a.txt", "b.png"):
        rig.shoot(name)
    (rig.folder / "c.jpg").symlink_to(rig.folder / "a.txt")
    assert rig.look() == ["b.png"]


class Flag:
    up = closed = lost = False

    def changed(self):
        if self.lost:
            raise OSError
        up, self.up = self.up, False
        return up

    def close(self):
        self.closed = True


def test_a_watched_folder_is_not_touched_until_its_flag_is_up(rig, monkeypatch):
    rig.flag = flag = Flag()
    assert rig.look() == [] and rig.lists == 1
    rig.shoot("a.jpg")
    assert rig.look() == [] and rig.lists == 1          # the flag alone counts
    flag.up = True
    assert rig.look() == ["a.jpg"] and rig.lists == 2
    flag.lost, rig.flag = True, None
    assert rig.look() == [] and flag.closed
    assert rig.look() == ["a.jpg"]                      # and goes on without


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_watches_and_recycles(tmp_path):
    seen = shell_folder.watch(tmp_path)
    try:
        assert not seen.changed()
        (tmp_path / "a.jpg").write_bytes(b"p")
        assert seen.changed() and not seen.changed()
        assert shell_folder.recycle(tmp_path / "a.jpg") and not (tmp_path / "a.jpg").exists()
        assert seen.changed()
    finally:
        seen.close()
    assert shell_folder.watch(tmp_path / "none") is None


@pytest.mark.skipif(sys.platform == "win32", reason="not on Windows")
def test_elsewhere_nothing_is_deleted(tmp_path):
    (tmp_path / "a.jpg").touch()
    assert shell_folder.watch(tmp_path) is None
    assert not shell_folder.recycle(tmp_path / "a.jpg") and (tmp_path / "a.jpg").exists()
