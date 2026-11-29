"""Static checks of the probed schema against what the code reads. §10.4.

Binding is by name, so field and enum-value renumbering is harmless. What can
break us — and is checked — is a missing name, a changed type, lost or gained
presence, a missing enum value, a singular/repeated change, or a changed stream RPC.
"""
from __future__ import annotations

from dataclasses import dataclass

from google.protobuf.descriptor import FieldDescriptor as FD

_KINDS = {
    "bool": FD.TYPE_BOOL, "float": FD.TYPE_FLOAT, "double": FD.TYPE_DOUBLE,
    "int32": FD.TYPE_INT32, "uint32": FD.TYPE_UINT32, "int64": FD.TYPE_INT64,
    "uint64": FD.TYPE_UINT64, "string": FD.TYPE_STRING, "bytes": FD.TYPE_BYTES,
    "enum": FD.TYPE_ENUM, "message": FD.TYPE_MESSAGE,
}
_KIND_NAMES = {v: k for k, v in _KINDS.items()}


@dataclass(frozen=True)
class FieldReq:
    message: str                # full name, e.g. sc.game.telemetry.v1.VehicleFlightState
    field: str
    kind: str                   # key of _KINDS
    presence: bool = False      # True: code relies on HasField (proto3 `optional`)
    repeated: bool = False      # True: code iterates a list; singular <-> repeated breaks it
    type_name: str | None = None          # enum / message full name
    enum_values: tuple[str, ...] = ()     # value names the code branches on

    def __post_init__(self) -> None:
        if self.kind not in _KINDS:
            raise ValueError(f"unknown kind {self.kind!r}")


@dataclass(frozen=True)
class RpcReq:
    service: str
    method: str
    input: str
    output: str
    server_streaming: bool = True


@dataclass(frozen=True)
class Check:
    req: FieldReq | RpcReq
    ok: bool
    reason: str = ""


def verify(pool, reqs) -> list[Check]:
    return [_check_field(pool, r) if isinstance(r, FieldReq) else _check_rpc(pool, r) for r in reqs]


def unsupported(checks: list[Check]) -> set[tuple[str, str]]:
    """(message, field) pairs that failed: these become `Unsupported` (§5)."""
    return {(c.req.message, c.req.field) for c in checks
            if not c.ok and isinstance(c.req, FieldReq)}


def _check_field(pool, r: FieldReq) -> Check:
    try:
        msg = pool.FindMessageTypeByName(r.message)
    except KeyError:
        return Check(r, False, f"no message {r.message}")
    fd = msg.fields_by_name.get(r.field)
    if fd is None:
        return Check(r, False, f"no field {r.field} in {r.message}")
    if fd.type != _KINDS[r.kind]:
        return Check(r, False, f"type is {_KIND_NAMES.get(fd.type, fd.type)}, expected {r.kind}")
    if r.type_name:
        actual = (fd.enum_type or fd.message_type).full_name
        if actual != r.type_name:
            return Check(r, False, f"type is {actual}, expected {r.type_name}")
    if _is_repeated(fd) != r.repeated:
        want = "repeated" if r.repeated else "singular"
        return Check(r, False, f"cardinality changed: expected {want}")
    if fd.has_presence != r.presence:
        want = "explicit (optional)" if r.presence else "implicit"
        return Check(r, False, f"presence changed: expected {want}")
    if r.enum_values:
        missing = [v for v in r.enum_values if v not in fd.enum_type.values_by_name]
        if missing:
            return Check(r, False, f"enum values missing: {', '.join(missing)}")
    return Check(r, True)


def _is_repeated(fd) -> bool:
    # `label` is gone in protobuf 7; `is_repeated` does not exist before 6.
    if hasattr(fd, "is_repeated"):
        return fd.is_repeated
    return fd.label == FD.LABEL_REPEATED


def _check_rpc(pool, r: RpcReq) -> Check:
    try:
        svc = pool.FindServiceByName(r.service)
    except KeyError:
        return Check(r, False, f"no service {r.service}")
    m = svc.methods_by_name.get(r.method)
    if m is None:
        return Check(r, False, f"no method {r.method}")
    if (m.input_type.full_name, m.output_type.full_name) != (r.input, r.output):
        return Check(r, False, f"signature is {m.input_type.full_name} -> {m.output_type.full_name}")
    if m.server_streaming != r.server_streaming:
        return Check(r, False, "server streaming changed")
    return Check(r, True)
