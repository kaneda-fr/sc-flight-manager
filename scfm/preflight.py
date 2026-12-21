"""Launch-time schema check. Design doc §10.3.

Two-level cache. If the exe's (size, mtime) are unchanged, the stored schema is
reused and the exe is never read. Otherwise it is probed again. Most patches
leave telemetry alone, so the fingerprint usually comes out the same. When it
changes, the difference from the previous schema is recorded.

Verification itself is cheap (milliseconds), so it runs on every launch against
the current requirements. A cached result could never go stale against code
that changed.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from google.protobuf import descriptor_pb2

from scfm.schema.diff import Change, diff
from scfm.schema.pool import load_pool
from scfm.schema.probe import Files, Schema, probe
from scfm.schema.verify import Check, RpcReq, unsupported, verify


class PreflightError(Exception):
    pass


@dataclass
class Report:
    exe: Path
    version: str | None
    fingerprint: str
    source: str                      # "cache" or "probed"
    checks: list[Check]
    unsupported: set[tuple[str, str]]
    changes: list[Change] = field(default_factory=list)  # vs the previous schema
    pool: object = None

    @property
    def telemetry_ok(self) -> bool:
        """False if the stream RPC check failed: no telemetry at all (§10.5). Other RPCs
        (game actions) failing only makes their own feature Unsupported."""
        return all(c.ok for c in self.checks
                   if isinstance(c.req, RpcReq) and c.req.method == "TelemetryStream")


def run(exe: Path, reqs, cache_dir: Path) -> Report:
    exe = Path(exe)
    cache_dir.mkdir(parents=True, exist_ok=True)
    index_path = cache_dir / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    st = exe.stat()
    key = str(exe.resolve())
    entry = index.get(key)

    if (entry and entry["size"] == st.st_size and entry["mtime_ns"] == st.st_mtime_ns
            and _schema_path(cache_dir, entry["fingerprint"]).exists()):
        files = _load(cache_dir, entry["fingerprint"])
        schema = Schema(entry["version"], files, entry["fingerprint"])
        source, changes = "cache", _changes(entry)
    else:
        schema = probe(exe)
        if not schema.files:
            raise PreflightError(f"no telemetry schema in {exe}")
        _store(cache_dir, schema)
        source = "probed"
        previous = entry["fingerprint"] if entry else None
        if previous == schema.fingerprint:
            changes = _changes(entry)   # same schema: keep the last recorded diff
        elif previous and _schema_path(cache_dir, previous).exists():
            changes = diff(_load(cache_dir, previous), schema.files)
        else:
            changes = []
        index[key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns,
                      "fingerprint": schema.fingerprint, "version": schema.version,
                      "changes": [[c.kind, c.path, c.detail] for c in changes]}
        index_path.write_text(json.dumps(index, indent=2))

    pool = load_pool(schema.files)
    checks = verify(pool, reqs)
    return Report(exe, schema.version, schema.fingerprint, source, checks,
                  unsupported(checks), changes, pool)


def _changes(entry: dict) -> list[Change]:
    return [Change(*c) for c in entry.get("changes", [])]


def _schema_path(cache_dir: Path, fp: str) -> Path:
    return cache_dir / "schemas" / f"{fp}.pb"


def _store(cache_dir: Path, schema: Schema) -> None:
    path = _schema_path(cache_dir, schema.fingerprint)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(descriptor_pb2.FileDescriptorSet(file=list(schema.files.values()))
                     .SerializeToString())


def _load(cache_dir: Path, fp: str) -> Files:
    fds = descriptor_pb2.FileDescriptorSet.FromString(_schema_path(cache_dir, fp).read_bytes())
    return {f.name: f for f in fds.file}


def report_from_pool(pool, reqs, fingerprint: str, label: str) -> Report:
    """A Report for a schema that did not come from an exe: the one embedded in a recording."""
    checks = verify(pool, reqs)
    return Report(Path("replay") / "Bin64" / label, None, fingerprint, "recording", checks,
                  unsupported(checks), [], pool)
