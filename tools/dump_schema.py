"""Probe StarCitizen.exe and show its telemetry schema, for humans.

  uv run tools/dump_schema.py                    # the running game's exe
  uv run tools/dump_schema.py "C:/.../LIVE/Bin64/StarCitizen.exe"
  uv run tools/dump_schema.py <exe> --diff old.pb

Prints the version label, the fingerprint, every field (type, number,
presence) and the phase-A requirement checks. Saves the schema as a
FileDescriptorSet (.pb) — the exact bytes the app loads at runtime — for
diffing against a later patch. Reads the exe file only; the game need not run.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google.protobuf import descriptor_pb2  # noqa: E402

from scfm.schema.diff import diff, listing  # noqa: E402
from scfm.schema.locate import channel_of, running_exe  # noqa: E402
from scfm.schema.pool import load_pool  # noqa: E402
from scfm.schema.probe import probe  # noqa: E402
from scfm.schema.requirements import PHASE_A  # noqa: E402
from scfm.schema.verify import verify  # noqa: E402


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("exe", nargs="?", type=Path, help="default: the running StarCitizen.exe")
    p.add_argument("--diff", type=Path, help="a .pb saved by an earlier run")
    p.add_argument("--out", type=Path, default=Path("."), help="where to save the .pb")
    args = p.parse_args(argv)

    exe = args.exe or running_exe()
    if exe is None:
        print("StarCitizen.exe is not running; pass its path.", file=sys.stderr)
        return 2
    schema = probe(exe)
    if not schema.files:
        print(f"No telemetry schema found in {exe}", file=sys.stderr)
        return 1

    print(f"exe          {exe}\nchannel      {channel_of(Path(exe))}\n"
          f"version      {schema.version}\nfingerprint  {schema.fingerprint}\n"
          f"files        {', '.join(sorted(schema.files))}\n")
    for line in listing(schema.files):
        print("  " + line)

    checks = verify(load_pool(schema.files), PHASE_A)
    failed = [c for c in checks if not c.ok]
    print(f"\nphase A requirements: {len(checks) - len(failed)}/{len(checks)} pass")
    for c in failed:
        name = getattr(c.req, "field", None) or getattr(c.req, "method", "")
        print(f"  FAIL {getattr(c.req, 'message', getattr(c.req, 'service', ''))}.{name}: {c.reason}")

    if args.diff:
        old = descriptor_pb2.FileDescriptorSet.FromString(args.diff.read_bytes())
        changes = diff({f.name: f for f in old.file}, schema.files)
        print(f"\nchanges vs {args.diff.name}: {len(changes) or 'none'}")
        for c in changes:
            print(f"  {c}")

    out = args.out / f"schema-{schema.version or 'unknown'}-{schema.fingerprint[:12]}.pb"
    out.write_bytes(descriptor_pb2.FileDescriptorSet(file=list(schema.files.values())).SerializeToString())
    print(f"\nsaved {out}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
