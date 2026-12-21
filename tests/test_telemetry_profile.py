import os
from pathlib import Path

import pytest

from scfm.telemetry import profile as prof
from scfm.telemetry.profile import (channel_root, find_passphrase, passphrase_in, profile_files,
                                    valid_passphrase)


def xml(value, name="GameTelemetryPassphrase"):
    return f'<Attributes Version="1"><Attr name="other" value="x"/><Attr name="{name}" value="{value}"/></Attributes>'


def install(tmp_path, channel="LIVE", client="0", text=None, user="USER", cl="Client",
            profiles="Profiles", default="default", mtime=None):
    root = tmp_path / channel
    (root / "Bin64").mkdir(parents=True, exist_ok=True)
    exe = root / "Bin64" / "StarCitizen.exe"
    exe.write_bytes(b"")
    d = root / user / cl / client / profiles / default
    d.mkdir(parents=True, exist_ok=True)
    f = d / "attributes.xml"
    if text is not None:
        f.write_text(text)
        if mtime is not None:
            os.utime(f, (mtime, mtime))
    return exe, f


def test_channel_root_is_parent_of_bin64(tmp_path):
    assert channel_root(tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe") == tmp_path / "LIVE"


def test_found(tmp_path):
    exe, f = install(tmp_path, text=xml("hunter2"))
    assert find_passphrase(exe) == ("hunter2", f)


def test_path_segments_match_case_insensitively(tmp_path):
    exe, f = install(tmp_path, text=xml("abc"), user="user", cl="CLIENT",
                     profiles="profiles", default="Default")
    assert find_passphrase(exe) == ("abc", f)


def test_any_client_subfolder_newest_first(tmp_path):
    exe, old = install(tmp_path, client="0", text=xml("old"), mtime=1_000_000)
    _, new = install(tmp_path, client="1", text=xml("new"), mtime=2_000_000)
    assert profile_files(channel_root(exe)) == [new, old]
    assert find_passphrase(exe) == ("new", new)


def test_falls_through_to_next_file(tmp_path):
    exe, old = install(tmp_path, client="0", text=xml("good"), mtime=1_000_000)
    install(tmp_path, client="1", text=xml(""), mtime=2_000_000)        # newer, empty
    assert find_passphrase(exe) == ("good", old)


def test_missing_install_or_files(tmp_path):
    exe = tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"
    assert find_passphrase(exe) is None
    exe, _ = install(tmp_path)          # directories but no attributes.xml
    assert find_passphrase(exe) is None


@pytest.mark.parametrize("text", [
    '<Attributes Version="1"><Attr name="Other" value="x"/></Attributes>',   # missing
    xml(""),                                                                 # empty
    "<Attributes><Attr name=",                                               # malformed
    "",
    xml("x", name="gametelemetrypassphrase"),                                # name is exact
])
def test_no_passphrase(text):
    assert passphrase_in(text) is None


def test_passphrase_in_returns_raw_value():
    assert passphrase_in(xml("ok pass")) == "ok pass"


def test_doctype_and_entities_refused():
    bomb = '<!DOCTYPE a [<!ENTITY x "yyyy">]><Attributes><Attr name="GameTelemetryPassphrase" value="&x;"/></Attributes>'
    assert passphrase_in(bomb) is None


@pytest.mark.parametrize("value", ["é", "a&#127;b", "x" * 129])
def test_invalid_value_skipped_with_next_file_tried(tmp_path, value):
    exe, good = install(tmp_path, client="0", text=xml("fine"), mtime=1_000_000)
    install(tmp_path, client="1", text=xml(value), mtime=2_000_000)
    assert find_passphrase(exe) == ("fine", good)


def test_invalid_only_gives_none_and_never_logs_value(tmp_path, caplog):
    caplog.set_level("DEBUG")
    exe, _ = install(tmp_path, text=xml("sécret"))
    assert find_passphrase(exe) is None
    assert "invalid" in caplog.text and "sécret" not in caplog.text


def test_found_logs_path_not_value(tmp_path, caplog):
    caplog.set_level("DEBUG")
    exe, f = install(tmp_path, text=xml("topsecret"))
    find_passphrase(exe)
    assert str(f) in caplog.text and "topsecret" not in caplog.text


def test_size_cap(tmp_path):
    big = xml("hunter2") + " " * (prof.MAX_BYTES + 10)
    exe, _ = install(tmp_path, text=big)
    assert find_passphrase(exe) is None


def test_valid_passphrase():
    assert valid_passphrase("a b~") and not valid_passphrase("") and not valid_passphrase("\x7f")
    assert not valid_passphrase(None) and valid_passphrase("x" * 128) and not valid_passphrase("x" * 129)
