"""Find the telemetry schema embedded in StarCitizen.exe. Design doc §10.

Method follows sc_make_proto (github.com/Purzifal/sc_make_proto): each embedded
FileDescriptorProto starts with its file name (tag 0x0A, a one-byte length, the
name), and telemetry names share a prefix. The exe is read as a FILE through a
read-only mmap — never process memory — so probing needs no running game.
"""
from __future__ import annotations

import hashlib
import mmap
import struct
from dataclasses import dataclass
from pathlib import Path

from google.protobuf import descriptor_pb2

PREFIX = b"sc/game/telemetry/"

# FileDescriptorProto field number -> allowed wire types (0 varint, 2 length-
# delimited). The first field not listed ends the descriptor.
_WIRE_TYPES = {
    1: {2}, 2: {2}, 3: {2}, 4: {2}, 5: {2}, 6: {2}, 7: {2}, 8: {2},
    9: {2}, 10: {0, 2}, 11: {0, 2}, 12: {2}, 14: {0},
}

Files = dict[str, descriptor_pb2.FileDescriptorProto]


@dataclass(frozen=True)
class Schema:
    version: str | None   # PE file version: a label, not an identity
    files: Files
    fingerprint: str       # the identity


def probe(path: str | Path) -> Schema:
    with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as data:
        files = scan(data)
        version = file_version(data)
    return Schema(version, files, fingerprint(files))


def fingerprint(files: Files) -> str:
    """SHA-256 over canonical re-serializations, sorted by file name.

    Canonical rather than the raw slice, so the hash cannot pick up bytes that
    merely happened to sit after a descriptor in the exe.
    """
    h = hashlib.sha256()
    for name in sorted(files):
        blob = files[name].SerializeToString(deterministic=True)
        h.update(name.encode() + b"\x00" + len(blob).to_bytes(8, "little") + blob)
    return h.hexdigest()


def file_version(data) -> str | None:
    """'File version' from VS_FIXEDFILEINFO: signature 0xFEEF04BD follows the
    VS_VERSION_INFO key; the version is the two DWORDs 8 bytes after it."""
    key = data.rfind("VS_VERSION_INFO".encode("utf-16-le"))
    sig = data.find(b"\xbd\x04\xef\xfe", key) if key != -1 else -1
    if sig == -1 or sig + 16 > len(data):
        return None
    ms, ls = struct.unpack_from("<II", data, sig + 8)
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def scan(data) -> Files:
    files: Files = {}
    hit = data.find(PREFIX)
    while hit != -1:
        start = hit - 2
        if start >= 0 and data[start] == 0x0A:
            name = bytes(data[hit:hit + data[hit - 1]]).decode("ascii", "replace")
            if name.endswith(".proto") and name not in files:
                fdp = descriptor_pb2.FileDescriptorProto()
                try:
                    fdp.ParseFromString(bytes(data[start:_descriptor_end(data, start)]))
                except Exception:
                    fdp = None  # a matching string, not a descriptor
                # keep only real schemas, not bare file-name matches
                if fdp is not None and (fdp.message_type or fdp.enum_type or fdp.service):
                    files[name] = fdp
        hit = data.find(PREFIX, hit + 1)
    return files


def _varint(data, i: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[i]
        i += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            return value, i


def _descriptor_end(data, i: int) -> int:
    size = len(data)
    try:
        while i < size:
            tag, j = _varint(data, i)
            if tag & 7 not in _WIRE_TYPES.get(tag >> 3, ()):
                break
            value, j = _varint(data, j)
            if tag & 7 == 2:
                j += value
            if j > size:
                break
            i = j
    except IndexError:
        pass  # ran off the end: the descriptor ends here
    return i
