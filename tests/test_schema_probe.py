import pytest

from scfm.schema.pool import SchemaError, load_pool, message_class
from scfm.schema.probe import fingerprint, probe, scan, file_version

from schema_fixtures import API, PKG, TYPES, fake_exe, make_files


def test_scan_finds_both_files_and_skips_the_decoy():
    files = scan(fake_exe(make_files()))
    assert sorted(files) == [API, TYPES]


def test_scan_of_an_exe_without_telemetry_is_empty():
    assert scan(b"\x00" * 64 + b"nothing here") == {}


def test_file_version_from_the_version_resource():
    assert file_version(fake_exe(make_files(), version=(4, 10, 3, 12345))) == "4.10.3.12345"
    assert file_version(fake_exe(make_files(), version=None)) is None


def test_fingerprint_ignores_order_in_the_exe():
    files = make_files()
    assert fingerprint(files) == fingerprint(dict(reversed(list(files.items()))))


def test_fingerprint_changes_when_the_schema_changes():
    assert fingerprint(make_files()) != fingerprint(make_files(extra_field=True))


def test_fingerprint_is_the_same_across_a_rescan():
    files = make_files()
    assert fingerprint(scan(fake_exe(files))) == fingerprint(files)


def test_probe_reads_a_file_from_disk(tmp_path):
    exe = tmp_path / "StarCitizen.exe"
    exe.write_bytes(fake_exe(make_files()))
    schema = probe(exe)
    assert schema.version == "4.10.3.12345"
    assert sorted(schema.files) == [API, TYPES]
    assert schema.fingerprint == fingerprint(make_files())


def test_pool_loads_files_in_dependency_order():
    # scan returns api before types; the pool must still resolve the import
    pool = load_pool(scan(fake_exe(make_files())))
    assert pool.FindMessageTypeByName(f"{PKG}.TelemetryStreamResponse")


def test_pool_rejects_an_unresolvable_import():
    files = make_files()
    del files[TYPES]
    with pytest.raises(SchemaError, match="types.proto"):
        load_pool(files)


def test_dynamic_messages_keep_optional_presence():
    Flight = message_class(load_pool(make_files()), f"{PKG}.VehicleFlightState")
    explicit_zero = Flight.FromString(Flight(gear=0).SerializeToString())
    absent = Flight.FromString(Flight().SerializeToString())
    assert explicit_zero.HasField("gear") and not absent.HasField("gear")
