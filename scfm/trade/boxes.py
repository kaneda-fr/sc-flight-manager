"""Box sizes (UEX `container_sizes`): which a purchase can use, the largest quantity whole boxes
add up to, and the fewest boxes that make it (trading plan, "Box sizes"). Pure.

Sizes are a sorted tuple; None means unknown (no restriction), () that no size fits.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache

MAX_BOX = 128                   # larger is not a box: ignored, and the tables stay small
_NUMBER = re.compile(r"\s*(\d{1,3})\s*", re.ASCII)


@lru_cache(maxsize=256)
def _parse(text: str) -> tuple[int, ...] | None:
    found = {int(m[1]) for part in text.split(",") if (m := _NUMBER.fullmatch(part))}
    return tuple(sorted(x for x in found if 0 < x <= MAX_BOX)) or None


def parse(text) -> tuple[int, ...] | None:
    return _parse(text) if isinstance(text, str) else None


@lru_cache(maxsize=1024)
def usable(bought: tuple | None, sold: tuple | None) -> tuple | None:
    """The sizes sold at the shop that the sale place accepts; one side unknown: the other's."""
    if bought is None or sold is None:
        return bought if sold is None else sold
    return tuple(x for x in bought if x in sold)


def max_box(bought: tuple | None, sizes: tuple | None) -> int | None:
    """The largest box to take, only when the shop sells larger ones."""
    return sizes[-1] if bought and sizes and bought[-1] > sizes[-1] else None


@lru_cache(maxsize=256)
def _table(sizes: tuple) -> tuple[list, list]:
    """For each amount up to max*max + max: one box of the fewest that make it (the largest
    such, None when nothing makes it), and the largest amount reachable at or below it."""
    bound = sizes[-1] * sizes[-1] + sizes[-1]
    count, box, below = [0] * (bound + 1), [None] * (bound + 1), [0] * (bound + 1)
    for amount in range(1, bound + 1):
        for size in reversed(sizes):
            rest = amount - size
            if (rest == 0 or rest > 0 and box[rest] is not None) and (
                    box[amount] is None or count[rest] + 1 < count[amount]):
                count[amount], box[amount] = count[rest] + 1, size
        below[amount] = amount if box[amount] is not None else below[amount - 1]
    return box, below


def fit(sizes: tuple | None, limit: float) -> int:
    """The largest quantity, at most `limit`, that whole boxes add up to."""
    amount = max(math.floor(limit), 0)
    if sizes is None:
        return amount
    if not sizes:
        return 0
    below = _table(sizes)[1]
    if amount < len(below):
        return below[amount]
    step = math.gcd(*sizes)             # past max*max every multiple of it is reachable
    return amount // step * step


def boxes(sizes: tuple | None, quantity: float) -> list[dict]:
    """[{"size", "count"}], largest first; [] when the sizes are unknown or cannot make it."""
    if not sizes or quantity <= 0 or quantity != int(quantity):
        return []
    box = _table(sizes)[0]
    amount, taken = int(quantity), {}
    largest = sizes[-1]
    if amount >= len(box):              # so far up, the fewest boxes always hold a largest one
        taken[largest] = (amount - len(box)) // largest + 1
        amount -= taken[largest] * largest
    while amount:
        size = box[amount]
        if size is None:
            return []
        taken[size] = taken.get(size, 0) + 1
        amount -= size
    return [{"size": size, "count": taken[size]} for size in sorted(taken, reverse=True)]
