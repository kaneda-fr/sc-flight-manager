"""The game's DataCore file (Game2.dcb, version 8): typed rows, read by the names of their structs and properties.

The general layout is known from community tools; version 8 was checked against a real file, to its last byte. This code is
SCFM's own. In order: a header of 30 numbers, the structs, their properties, the enums, how many rows each struct has, the records, the
values that arrays point to (type by type), the texts, the names, then the rows. Every part has a known size: a file whose
parts do not add up to its length is refused.
"""
from __future__ import annotations

import struct
from collections.abc import Collection, Iterable
from itertools import chain

VERSION = 8
BOOL, INT, TEXT, LOCALE, GUID, CLASS, STRONG, WEAK, REF = 1, 4, 10, 13, 14, 0x10, 0x110, 0x210, 0x310
_SIZE = {BOOL: 1, 2: 1, 3: 2, INT: 4, 5: 8, 6: 1, 7: 2, 8: 4, 9: 8, TEXT: 4, 11: 4, 12: 8, LOCALE: 4, GUID: 16, 15: 4,
         STRONG: 8, WEAK: 8, REF: 20, "options": 4}
_COUNTED = [BOOL, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, GUID, TEXT, LOCALE, 15, STRONG, WEAK, REF, "options"]
_STORED = [2, 3, 4, 5, 6, 7, 8, 9, BOOL, 11, 12, GUID, TEXT, LOCALE, 15, STRONG, WEAK, REF, "options"]
_HEAD, _STRUCT, _PROP, _ENUM, _MAP, _RECORD = 120, 16, 12, 8, 8, 36
_NONE = 0xFFFFFFFF
_MOST = 256 << 20       # bytes before the rows: 65 MB in the game's file


class DataCore:
    """`pieces`: the file's bytes, in pieces, taken once: it is never held whole. Kept are the tables before the rows (65 MB of
    357) and the rows of the structs named in `keep`; the others only have a kind. ValueError when it is not laid out as expected."""

    def __init__(self, pieces: Iterable[bytes], keep: Collection[str]) -> None:
        pieces = iter(pieces)
        self._data = data = bytearray()

        def read_to(size: int) -> None:
            while len(data) < size:
                piece = next(pieces, None)
                if piece is None:
                    raise ValueError("the file is cut")
                data.extend(piece)

        read_to(_HEAD)
        head = struct.unpack_from("<30I", data)
        if head[1] != VERSION:
            raise ValueError(f"version {head[1]}")
        structs, props, enums, maps, records = head[4:9]
        counts = dict(zip(_COUNTED, head[9:28]))
        at = _HEAD + structs * _STRUCT + props * _PROP + enums * _ENUM
        maps_at, self._records_at, self._records = at, at + maps * _MAP, records
        at = self._records_at + records * _RECORD
        self._values = {}
        for kind in _STORED:
            self._values[kind] = (at, counts[kind])
            at += counts[kind] * _SIZE[kind]
        self._texts, self._names = at, at + head[28]
        rows_at = self._names + head[29]
        if rows_at > _MOST:
            raise ValueError("the tables are too large")
        read_to(rows_at)
        rest = bytes(data[rows_at:])
        del data[rows_at:]
        self._structs = list(struct.iter_unpack("<IIHHI", data[_HEAD:_HEAD + structs * _STRUCT]))
        start = _HEAD + structs * _STRUCT
        self._props = list(struct.iter_unpack("<IHHHH", data[start:start + props * _PROP]))
        # {struct: (where its rows are in what is kept, or None; how many; the size of one)}
        self._rows: dict[int, tuple[int | None, int, int]] = {}
        parts, at = [], rows_at
        kept_at = rows_at
        for count, of in struct.iter_unpack("<II", data[maps_at:self._records_at]):
            size = self._of(of)[4]
            kept = self._text(self._names, self._of(of)[0]) in keep
            self._rows[of] = (kept_at if kept else None, count, size)
            if kept:
                parts.append((at, at + count * size))
                kept_at += count * size
            at += count * size
        end, at = at, rows_at
        for piece in chain((rest,), pieces):
            while parts and parts[0][0] < at + len(piece):
                first, last = parts[0]
                data.extend(piece[max(0, first - at):last - at])
                if last > at + len(piece):
                    break                       # goes on in the next piece
                parts.pop(0)
            at += len(piece)
        if at != end:
            raise ValueError("the parts do not add up to the file")
        self._index = {self._text(self._names, s[0]): i for i, s in enumerate(self._structs)}
        self._layouts: dict[int, dict] = {}

    def _of(self, of: int) -> tuple:
        if of >= len(self._structs):
            raise ValueError("no such struct")
        return self._structs[of]

    def _text(self, start: int, at: int) -> str:
        end = self._data.find(b"\0", start + at)
        if end < 0:
            raise ValueError("a text without an end")
        return self._data[start + at:end].decode("utf-8", "replace")

    def _layout(self, of: int, depth: int = 0) -> dict:
        """{property: (where in the row, type, its struct, array)}, the parent's first."""
        if of not in self._layouts:
            _, parent, count, first, _ = self._of(of)
            if depth > 30:
                raise ValueError("a struct within itself")
            out = dict(self._layout(parent, depth + 1)) if parent != _NONE else {}
            at = self._of(parent)[4] if parent != _NONE else 0
            for name, inner, kind, array, _ in self._props[first:first + count]:
                if kind != CLASS and kind not in _SIZE:
                    raise ValueError(f"unknown type {kind:#x}")
                out[self._text(self._names, name)] = (at, kind, inner, bool(array))
                at += 8 if array else self._of(inner)[4] if kind == CLASS else _SIZE[kind]
            self._layouts[of] = out
        return self._layouts[of]

    def rows(self, name: str) -> list["Row"]:
        of = self._index.get(name)
        if of is None:
            raise ValueError(f"no struct {name}")
        return [self.row(of, i) for i in range(self._rows.get(of, (0, 0, 0))[1])]

    def row(self, of: int, i: int) -> "Row":
        at, count, size = self._rows.get(of, (0, 0, 0))
        if i >= count:
            raise ValueError("no such row")
        return Row(self, of, None if at is None else at + i * size)

    def records(self, name: str) -> dict[str, tuple[str, "Row"]]:
        """{guid: (the record's name, its row)} of one struct."""
        of, out = self._index.get(name), {}
        if of is None:
            raise ValueError(f"no struct {name}")
        table = self._data[self._records_at:self._records_at + self._records * _RECORD]
        for n, _, _, kind, a, b, i, _ in struct.iter_unpack("<4IQQHH", table):
            if kind == of:
                out[_guid(a, b)] = (self._text(self._names, n), self.row(of, i))
        return out


class Row:
    def __init__(self, core: DataCore, of: int, at: int | None) -> None:
        self._core, self._struct, self._at = core, of, at

    @property
    def kind(self) -> str:
        return self._core._text(self._core._names, self._core._of(self._struct)[0])

    def __getitem__(self, name: str):
        """The value: a list for an array, a Row for a class or a strong pointer, a record's guid for a reference; None
        for a pointer to nothing. ValueError when the struct has no such property."""
        found = self._core._layout(self._struct).get(name)
        if found is None:
            raise ValueError(f"no property {name}")
        if self._at is None:
            raise ValueError(f"the rows of {self.kind} were not kept")
        at, kind, inner, array = found
        if not array:
            return self._value(self._at + at, kind, inner)
        count, first = struct.unpack_from("<II", self._core._data, self._at + at)
        if kind == CLASS:
            return [self._core.row(inner, first + i) for i in range(count)]
        start, held = self._core._values[kind]
        if first + count > held:
            raise ValueError("an array outside its values")
        return [self._value(start + (first + i) * _SIZE[kind], kind, inner) for i in range(count)]

    def _value(self, at: int, kind: int, inner: int):
        core = self._core
        if kind == CLASS:
            return Row(core, inner, at)
        if kind == BOOL:
            return core._data[at] != 0
        if kind == INT:
            return struct.unpack_from("<i", core._data, at)[0]
        if kind in (TEXT, LOCALE):
            return core._text(core._texts, struct.unpack_from("<I", core._data, at)[0])
        if kind == GUID:
            return _guid(*struct.unpack_from("<QQ", core._data, at))
        if kind == STRONG:
            of, i = struct.unpack_from("<II", core._data, at)
            return None if of == _NONE else core.row(of, i)
        if kind == REF:
            a, b = struct.unpack_from("<QQ", core._data, at + 4)
            return _guid(a, b) if a or b else None
        raise ValueError(f"type {kind:#x} is not read")


def _guid(a: int, b: int) -> str:
    x = f"{a:016x}{b:016x}"
    return "-".join((x[:8], x[8:12], x[12:16], x[16:20], x[20:]))
