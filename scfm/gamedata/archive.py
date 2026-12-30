"""One entry of the game's archive (Data.p4k), found without reading the rest of it.

The archive is a very large ZIP64 file with Zstandard as an extra compression ("v1"), or the same idea with its own
directory and footer ("v2"). Layouts as documented by StarBreaker (github.com/diogotr7/StarBreaker) and unp4k (both
MIT); this code is SCFM's own. Some entries are encrypted: they are refused, and SCFM holds no key for them.

The directory lists over a million names: it is searched as bytes, piece by piece, so that the other threads run
between two pieces and the memory stays small.
"""
from __future__ import annotations

import io
import os
import struct
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, NamedTuple

import zstandard

PIECE = 4 << 20
_FOOTER, _ROW = 175, 204        # v2
_V2_END = bytes([2, 0, 0x4A, 0x69, 0x6A, 0x69])
_V2_NAME, _V2_CRYPTED = 34, 170     # in a row: where the name is, the encryption mark
_BIG = 0xFFFFFFFF
_LONGEST = 1024                 # bytes of a name


class ArchiveError(Exception):
    pass


class Missing(ArchiveError):
    """The archive holds no such entry."""


class Encrypted(ArchiveError):
    """The entry is encrypted; it is left alone."""


class Unreadable(ArchiveError):
    """Not laid out as expected."""


class _Entry(NamedTuple):
    method: int
    crypted: bool
    packed: int
    size: int
    offset: int
    header: bool                # a local header stands before the data


def stream(path: Path, name: str) -> Iterator:
    """Entry `name` (any case, either slash), whatever its size: first how many bytes it has, then the bytes
    themselves, in pieces. Blocking: take each piece in a thread."""
    with _opened(path) as (f, tail, tail_at, end):
        wanted = _plain(name.encode())
        entry = _find_v2(f, tail, end, wanted) if tail.endswith(_V2_END) else _find_v1(f, tail, tail_at, end, wanted)
        if entry.crypted:
            raise Encrypted(name)
        yield entry.size
        yield from unpacked(_Part(f, *_place(f, entry, end)), entry.method, entry.size)


def read(path: Path, name: str) -> bytes:
    """The same in one piece, for an entry known to be small."""
    _, *pieces = stream(path, name)
    return b"".join(pieces)


def search(path: Path, text: str, limit: int) -> list[dict]:
    """The entries whose name holds `text`, `limit` at most, in the archive's order: {"name", "size", "encrypted"}."""
    with _opened(path) as (f, tail, tail_at, end):
        wanted = _plain(text.encode())
        found = _search_v2(f, tail, end, wanted, limit) if tail.endswith(_V2_END) else _search_v1(f, tail, tail_at, end, wanted, limit)
        return [{"name": name.decode("utf-8", "replace").replace("/", "\\"), "size": e.size, "encrypted": e.crypted} for name, e in found]


@contextmanager
def _opened(path: Path) -> Iterator[tuple[BinaryIO, bytes, int, int]]:
    try:
        with open(path, "rb") as f:
            end = os.fstat(f.fileno()).st_size
            tail_at = max(0, end - (22 + 65535 + 20))
            yield f, _bytes(f, tail_at, end - tail_at, end), tail_at, end
    except (OSError, struct.error) as e:
        raise Unreadable(f"{type(e).__name__}: {e}") from e


def unpack(data: bytes, method: int, size: int) -> bytes:
    return b"".join(unpacked(io.BytesIO(data), method, size))


def _plain(name: bytes) -> bytes:
    return name.lower().replace(b"/", b"\\")


def _bytes(f: BinaryIO, at: int, size: int, end: int) -> bytes:
    if at < 0 or size < 0 or at + size > end:
        raise Unreadable("a part lies outside the file")
    f.seek(at)
    data = f.read(size)
    if len(data) != size:
        raise Unreadable("the file is cut")
    return data


def _search(f: BinaryIO, at: int, size: int, end: int, needle: bytes, fold: bool) -> Iterator[int]:
    """Where `needle` stands in a part of the file, counted from the part's start."""
    done, keep = 0, b""
    while done < size:
        piece = _bytes(f, at + done, min(PIECE, size - done), end)
        text = keep + (_plain(piece) if fold else piece)
        start, i = done - len(keep), text.find(needle)
        while i >= 0:
            yield start + i
            i = text.find(needle, i + 1)
        done += len(piece)
        keep = text[max(0, len(text) - len(needle) + 1):]


def _directory_v1(f: BinaryIO, tail: bytes, end: int) -> tuple[int, int]:
    """Where the directory is, and its size."""
    i = tail.rfind(b"PK\x05\x06")
    if i < 0 or i + 22 > len(tail):
        raise Unreadable("no end record")
    size, at = struct.unpack_from("<II", tail, i + 12)
    if i >= 20 and tail[i - 20:i - 16] == b"PK\x06\x07":
        record = _bytes(f, struct.unpack_from("<Q", tail, i - 12)[0], 56, end)
        if record[:4] != b"PK\x06\x06":
            raise Unreadable("no ZIP64 end record")
        size, at = struct.unpack_from("<QQ", record, 40)
    return at, size


def _entry_v1(f: BinaryIO, at: int, head: bytes, end: int) -> _Entry:
    """The entry whose directory header `head` stands at `at`."""
    flags, method = struct.unpack_from("<HH", head, 8)
    packed, full, name = struct.unpack_from("<IIH", head, 20)
    offset = struct.unpack_from("<I", head, 42)[0]
    extra = _bytes(f, at + 46 + name, struct.unpack_from("<H", head, 30)[0], end)
    pos, crypted = 0, bool(flags & 1)
    if extra[:2] == b"\x01\x00":
        pos = 4                 # the sizes that did not fit the header, in this order
        if full == _BIG:
            full, pos = struct.unpack_from("<Q", extra, pos)[0], pos + 8
        if packed == _BIG:
            packed, pos = struct.unpack_from("<Q", extra, pos)[0], pos + 8
        if offset == _BIG:
            offset, pos = struct.unpack_from("<Q", extra, pos)[0], pos + 8
        if head[34:36] == b"\xff\xff":
            pos += 4
    while pos + 4 <= len(extra):            # the game's own fields; their size counts their 4-byte head
        tag, length = struct.unpack_from("<HH", extra, pos)
        if tag == 0x5002 and pos + 6 <= len(extra):
            crypted = crypted or struct.unpack_from("<H", extra, pos + 4)[0] != 0
        pos += max(4, length)
    return _Entry(method, crypted, packed, full, offset, True)


def _find_v1(f: BinaryIO, tail: bytes, tail_at: int, end: int, wanted: bytes) -> _Entry:
    at, size = _directory_v1(f, tail, end)
    for found in _search(f, at, size, end, wanted, True):
        if found < 46:
            continue
        head = _bytes(f, at + found - 46, 46, end)
        if head[:4] == b"PK\x01\x02" and struct.unpack_from("<H", head, 28)[0] == len(wanted):       # else a part of a longer name
            return _entry_v1(f, at + found - 46, head, end)
    raise Missing(wanted.decode())


def _search_v1(f: BinaryIO, tail: bytes, tail_at: int, end: int, wanted: bytes, limit: int) -> list[tuple[bytes, _Entry]]:
    at, size = _directory_v1(f, tail, end)
    out, after = [], 0              # after: the end of the last name taken
    for found in _search(f, at, size, end, wanted, True):
        if len(out) >= limit:
            break
        if found < after:
            continue
        start = max(0, found - _LONGEST - 46)
        back = _bytes(f, at + start, found - start, end)
        i = back.rfind(b"PK\x01\x02")
        if i < 0 or i + 46 > len(back):
            continue
        name = struct.unpack_from("<H", back, i + 28)[0]
        if start + i + 46 + name < found + len(wanted):
            continue                        # in the fields after a name
        after = start + i + 46 + name
        out.append((_bytes(f, at + after - name, name, end), _entry_v1(f, at + start + i, back[i:i + 46], end)))
    return out


def _tables_v2(tail: bytes) -> tuple[int, int, int, int]:
    """Where the rows are and their size, then the names."""
    if len(tail) < _FOOTER:
        raise Unreadable("no footer")
    count, _, rows_at, rows, _, names_at, names = struct.unpack_from("<7Q", tail, len(tail) - _FOOTER)
    if count * _ROW != rows:
        raise Unreadable("the directory does not match its count")
    return rows_at, rows, names_at, names


def _entry_v2(row: bytes) -> _Entry:
    packed, full, offset = struct.unpack_from("<QQQ", row, 10)
    return _Entry(struct.unpack_from("<H", row)[0], row[_V2_CRYPTED:_V2_CRYPTED + 2] != b"\0\0", packed, full, offset, False)


def _find_v2(f: BinaryIO, tail: bytes, end: int, wanted: bytes) -> _Entry:
    rows_at, rows, names_at, names = _tables_v2(tail)
    for found in _search(f, names_at, names, end, wanted + b"\0", True):
        if found and _bytes(f, names_at + found - 1, 1, end) != b"\0":
            continue
        for at in _search(f, rows_at, rows, end, struct.pack("<Q", found), False):
            if at % _ROW == _V2_NAME:
                return _entry_v2(_bytes(f, rows_at + at - _V2_NAME, _ROW, end))
    raise Missing(wanted.decode())


def _search_v2(f: BinaryIO, tail: bytes, end: int, wanted: bytes, limit: int) -> list[tuple[bytes, _Entry]]:
    rows_at, rows, names_at, names = _tables_v2(tail)
    wants: dict[int, bytes] = {}
    after = 0
    for found in _search(f, names_at, names, end, wanted, True):
        if len(wants) >= limit:
            break
        if found < after:
            continue
        start = max(0, found - _LONGEST)
        around = _bytes(f, names_at + start, min(names - start, found - start + _LONGEST), end)
        first = around.rfind(b"\0", 0, found - start) + 1
        last = around.find(b"\0", found - start)
        if last < 0 or (not first and start):
            continue
        wants[start + first], after = around[first:last], start + last
    out, step = [], max(1, PIECE // _ROW) * _ROW
    for at in range(0, rows, step):             # one pass, whatever the number of names
        if len(out) == len(wants):
            break
        piece = _bytes(f, rows_at + at, min(step, rows - at), end)
        for i, (name,) in enumerate(struct.iter_unpack(f"<{_V2_NAME}xQ{_ROW - _V2_NAME - 8}x", piece)):
            if name in wants:
                out.append((wants[name], _entry_v2(piece[i * _ROW:(i + 1) * _ROW])))
    return out


def _place(f: BinaryIO, e: _Entry, end: int) -> tuple[int, int]:
    """Where the packed bytes are, and how many."""
    at = e.offset
    if e.header:
        head = _bytes(f, at, 30, end)
        if head[:4] not in (b"PK\x03\x04", b"PK\x03\x14"):
            raise Unreadable("no local header")
        at += 30 + sum(struct.unpack_from("<HH", head, 26))
    if at + e.packed > end:
        raise Unreadable("past the end of the file")
    return at, e.packed


class _Part:
    """A part of a file, read as if it were one."""

    def __init__(self, f: BinaryIO, at: int, left: int) -> None:
        self._f, self._left = f, left
        f.seek(at)

    def read(self, n: int = -1) -> bytes:
        data = self._f.read(self._left if n < 0 else min(n, self._left))
        self._left -= len(data)
        return data


def unpacked(source, method: int, size: int) -> Iterator[bytes]:
    """The unpacked bytes, `PIECE` at most at a time; an error when they are not exactly `size`."""
    left = size
    try:
        for piece in _pieces(source, method):
            left -= len(piece)
            if left < 0:
                break
            yield piece
    except (zlib.error, zstandard.ZstdError) as e:
        raise Unreadable(str(e)) from e
    if left:
        raise Unreadable("the size does not match")


def _pieces(source, method: int) -> Iterator[bytes]:
    if method == 0:
        while piece := source.read(PIECE):
            yield piece
    elif method == 8:
        packer = zlib.decompressobj(-15)
        while not packer.eof and (packed := packer.unconsumed_tail or source.read(PIECE)):
            if piece := packer.decompress(packed, PIECE):
                yield piece
        while piece := packer.decompress(packer.unconsumed_tail, PIECE):
            yield piece
    elif method == 100:
        with zstandard.ZstdDecompressor().stream_reader(source) as reader:
            while piece := reader.read(PIECE):
                yield piece
    else:
        raise Unreadable(f"compression {method}")
