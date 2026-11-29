import os

import pytest

from scfm.preflight import PreflightError, run
from scfm.schema.locate import channel_of, running_exe
from scfm.schema.verify import FieldReq

from schema_fixtures import PKG, fake_exe, make_files

LANDED = FieldReq(f"{PKG}.VehicleFlightState", "is_landed", "bool")
GEAR = FieldReq(f"{PKG}.VehicleFlightState", "gear", "enum", presence=True)


@pytest.fixture
def exe(tmp_path):
    path = tmp_path / "LIVE" / "Bin64" / "StarCitizen.exe"
    path.parent.mkdir(parents=True)
    path.write_bytes(fake_exe(make_files()))
    return path


def test_first_launch_probes_and_checks(exe, tmp_path):
    r = run(exe, [LANDED, GEAR], tmp_path / "cache")
    assert r.source == "probed" and r.version == "4.10.3.12345"
    assert all(c.ok for c in r.checks) and r.unsupported == set()


def test_unchanged_exe_is_not_rescanned(exe, tmp_path):
    first = run(exe, [LANDED], tmp_path / "cache")
    # Swap the bytes for a different schema of the same size, keep the mtime:
    # a stat-cache hit must reuse the stored schema without reading the exe.
    st = exe.stat()
    blob = fake_exe(make_files(gear_number=7))
    assert len(blob) == st.st_size
    exe.write_bytes(blob)
    os.utime(exe, ns=(st.st_atime_ns, st.st_mtime_ns))
    again = run(exe, [LANDED], tmp_path / "cache")
    assert again.source == "cache" and again.fingerprint == first.fingerprint


def test_touched_exe_with_same_schema_reprobes_without_changes(exe, tmp_path):
    first = run(exe, [LANDED], tmp_path / "cache")
    st = exe.stat()
    os.utime(exe, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    again = run(exe, [LANDED], tmp_path / "cache")
    assert again.source == "probed" and again.fingerprint == first.fingerprint
    assert again.changes == []


def test_patched_schema_is_diffed_against_the_last_one(exe, tmp_path):
    first = run(exe, [LANDED], tmp_path / "cache")
    exe.write_bytes(fake_exe(make_files(extra_field=True)))
    again = run(exe, [LANDED], tmp_path / "cache")
    assert again.fingerprint != first.fingerprint
    assert any("vtol_mode" in str(c) for c in again.changes)


def test_failed_check_degrades_only_that_field(exe, tmp_path):
    exe.write_bytes(fake_exe(make_files(gear_optional=False)))
    r = run(exe, [LANDED, GEAR], tmp_path / "cache")
    assert r.unsupported == {(GEAR.message, "gear")}


def test_exe_without_telemetry_is_an_error(tmp_path):
    exe = tmp_path / "StarCitizen.exe"
    exe.write_bytes(b"\x00" * 128)
    with pytest.raises(PreflightError, match="no telemetry schema"):
        run(exe, [], tmp_path / "cache")


# ---- locate ----

def test_running_exe_found_case_insensitively():
    procs = [{"name": "explorer.exe", "exe": r"C:\Windows\explorer.exe"},
             {"name": "StarCitizen.exe", "exe": r"C:\RSI\StarCitizen\LIVE\Bin64\StarCitizen.exe"}]
    assert str(running_exe(procs)).endswith("StarCitizen.exe")


def test_running_exe_none_when_game_is_not_running():
    assert running_exe([{"name": "explorer.exe", "exe": None}]) is None


def test_channel_is_the_folder_above_bin64(exe):
    assert channel_of(exe) == "LIVE"


def test_schema_diff_persists_across_later_launches(exe, tmp_path):
    run(exe, [LANDED], tmp_path / "cache")
    exe.write_bytes(fake_exe(make_files(extra_field=True)))
    run(exe, [LANDED], tmp_path / "cache")          # detects the patch
    later = run(exe, [LANDED], tmp_path / "cache")  # plain cache hit
    assert later.source == "cache"
    assert any("vtol_mode" in str(c) for c in later.changes)
