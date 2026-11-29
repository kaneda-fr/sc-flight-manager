"""What changed between two probed schemas — shown on every fingerprint change.
Renumbering is harmless (§10.2) but a human should still see it."""
from __future__ import annotations

from dataclasses import dataclass

from google.protobuf import descriptor_pb2

from scfm.schema.probe import Files

_F = descriptor_pb2.FieldDescriptorProto


@dataclass(frozen=True)
class Change:
    kind: str     # "+", "-" or "~"
    path: str
    detail: str = ""

    def __str__(self) -> str:
        return f"{self.kind} {self.path}" + (f": {self.detail}" if self.detail else "")


def diff(old: Files, new: Files) -> list[Change]:
    a, b = _index(old), _index(new)
    out: list[Change] = []
    for path in sorted(a.keys() - b.keys()):
        out.append(Change("-", path))
    for path in sorted(b.keys() - a.keys()):
        out.append(Change("+", path, b[path].get("summary", "")))
    for path in sorted(a.keys() & b.keys()):
        x, y = a[path], b[path]
        for key in ("number", "type", "presence", "signature"):
            if key in x and x[key] != y.get(key):
                verb = "renumbered" if key == "number" else key
                out.append(Change("~", path, f"{verb} {x[key]} -> {y.get(key)}"))
    return out


def _index(files: Files) -> dict[str, dict]:
    idx: dict[str, dict] = {}
    for f in files.values():
        pkg = f.package
        for m in f.message_type:
            _message(idx, f"{pkg}.{m.name}", m)
        for e in f.enum_type:
            _enum(idx, f"{pkg}.{e.name}", e)
        for s in f.service:
            for m in s.method:
                sig = f"{m.input_type.lstrip('.')} -> {m.output_type.lstrip('.')}" + (
                    " (stream)" if m.server_streaming else "")
                idx[f"{pkg}.{s.name}.{m.name}"] = {"signature": sig, "summary": sig}
    return idx


def _message(idx, path, m) -> None:
    idx[path] = {}
    for fd in m.field:
        presence = "explicit" if (fd.proto3_optional or fd.type == _F.TYPE_MESSAGE
                                  or fd.HasField("oneof_index")) else "implicit"
        typ = fd.type_name.lstrip(".") or _F.Type.Name(fd.type).removeprefix("TYPE_").lower()
        idx[f"{path}.{fd.name}"] = {"number": fd.number, "type": typ, "presence": presence,
                                    "optional": fd.proto3_optional,
                                    "summary": f"{typ} ({fd.number})"}
    for nested in m.nested_type:
        _message(idx, f"{path}.{nested.name}", nested)
    for e in m.enum_type:
        _enum(idx, f"{path}.{e.name}", e)


def _enum(idx, path, e) -> None:
    idx[path] = {}
    for v in e.value:
        idx[f"{path}.{v.name}"] = {"number": v.number, "summary": str(v.number)}



def listing(files: Files) -> list[str]:
    """One line per field: path, type (number), and 'optional' on proto3
    `optional` fields — the ones where Known vs Unknown is real (§5)."""
    return [f"{path}  {i['type']} ({i['number']})" + (" optional" if i["optional"] else "")
            for path, i in sorted(_index(files).items()) if "type" in i]
