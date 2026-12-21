import os

import pytest

from scfm.gamelog import LogTail


def write(path, text, mode="ab"):
    with open(path, mode) as f:
        f.write(text.encode())


def test_append_and_partial_line(tmp_path):
    p = tmp_path / "Game.log"
    write(p, "one\ntwo\npar")
    tail = LogTail(p)
    assert tail.poll() == (["one", "two"], False)
    assert tail.poll() == ([], False)
    write(p, "tial\nthree\r\n")
    assert tail.poll() == (["partial", "three"], False)


def test_truncation_signals_reset_and_rereads(tmp_path):
    p = tmp_path / "Game.log"
    write(p, "aaaa\nbbbb\n")
    tail = LogTail(p)
    tail.poll()
    write(p, "x\n", "wb")
    assert tail.poll() == (["x"], True)
    assert tail.poll() == ([], False)


def test_replaced_file_signals_reset(tmp_path):
    p = tmp_path / "Game.log"
    write(p, "a\n")
    tail = LogTail(p)
    tail.poll()
    os.replace(p, tmp_path / "old.log")
    write(p, "a\nb\nc\n", "wb")
    assert tail.poll() == (["a", "b", "c"], True)


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        LogTail(tmp_path / "Game.log").poll()


def test_invalid_utf8_does_not_crash(tmp_path):
    p = tmp_path / "Game.log"
    p.write_bytes(b"ok \xff\xfe\n")
    assert LogTail(p).poll()[0][0].startswith("ok ")


def test_skip_to_end_drops_existing_lines_only(tmp_path):
    p = tmp_path / "Game.log"
    write(p, "old1\nold2\n")
    tail = LogTail(p)
    tail.skip_to_end()
    assert tail.poll() == ([], False)
    write(p, "new\n")
    assert tail.poll() == (["new"], False)


def test_behind_is_set_while_a_long_log_is_still_being_read(tmp_path, monkeypatch):
    monkeypatch.setattr("scfm.gamelog.tail.MAX_READ", 4)
    path = tmp_path / "Game.log"
    path.write_bytes(b"abc\ndef\n")
    tail = LogTail(path)
    tail.poll()
    assert tail.behind
    tail.poll()
    assert not tail.behind
