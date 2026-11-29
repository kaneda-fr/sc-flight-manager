"""Tri-state values: Known(v) / UNKNOWN / UNSUPPORTED. Design doc §5.

UNKNOWN means this frame does not say; UNSUPPORTED means this game build cannot
say (preflight failed the field). Collapsing UNSUPPORTED into False would let an
LED confidently report "shield emitters off" on a build that merely cannot tell,
so nothing here ever turns a marker into a value; `value_or` hands back the
caller's default, not a guess.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Known:
    value: Any


class _Marker:
    def __init__(self, name: str, text: str) -> None:
        self._name, self.text = name, text

    def __repr__(self) -> str:
        return self._name

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self


UNKNOWN = _Marker("UNKNOWN", "unknown")
UNSUPPORTED = _Marker("UNSUPPORTED", "unsupported")

Tri = Known | _Marker


def is_known(x: Tri) -> bool:
    return isinstance(x, Known)


def value_or(x: Tri, default: Any) -> Any:
    return x.value if isinstance(x, Known) else default


def describe(x: Tri) -> str:
    """For LED reasons: the value, or which kind of not-knowing it is."""
    return str(x.value) if isinstance(x, Known) else x.text
