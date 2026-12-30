"""The rows of a commodity terminal picture: name, amount, price, and whether the shop sells or buys.

A row is an amount ("12,000 SCU") with a price under it ("¤ 7,126/SCU") and a name on its left, on one to three
lines. Each price is read twice: with the whole picture, then from its own line, enlarged, without the symbol.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image

from scfm.ocr.engine import Text

Side = Literal["buy", "sell"] | None

MAX_HEIGHT = 1500
AMOUNT = r"([\dOQ][\dOQ,.]*|) ?[S5]CU"
SIDES = {"SHOPQUANTITY": "buy", "AVAILABLECARGOSIZE": "sell"}
NOT_NAMES = re.compile(r"INVENTORY|STOCK|QUANTITY|DEMAND|MARKET|CARGO")
TABS = {"BUY", "SELL"}
BOX_SIZES = {"1", "2", "4", "8", "16", "24", "32"}  # the box icons under a name


@dataclass(frozen=True)
class Row:
    side: Side
    name: str
    commodity: str | None
    scu: int | None
    price: int | None
    sure: bool


@dataclass(frozen=True)
class Reading:
    side: Side
    rows: tuple[Row, ...]
    missed: int  # rows seen without a full price or name


def read_picture(path: Path, engine, commodities: Sequence[str]) -> Reading:
    """Read one screenshot. Blocking."""
    with Image.open(path) as opened:
        image = opened.convert("RGB")
    image = image.crop((image.width // 2, 0, image.width, image.height))
    if image.height > MAX_HEIGHT:
        image = image.resize((image.width * MAX_HEIGHT // image.height, MAX_HEIGHT), Image.Resampling.LANCZOS)
    picture = np.asarray(image)
    value = picture.max(2)  # brightness, whatever the colour of the text
    texts = sorted(engine.read(picture), key=lambda t: t.y)
    known = [(name, _words(name)) for name in commodities]

    rows, amounts = [], []
    for found in texts:
        amount = _amount(found)
        if amount is None:
            continue
        digits, x0, own = amount
        y, h = found.y, found.h
        below = [p for p in texts if .5 * h < p.y - y < 2.6 * h and p.x1 > x0 and p.x0 < found.x1 + h
                 and re.search(r"/|S.?U", p.text.upper()) and "CARGO" not in p.text.upper()]
        beside = [p for p in texts if -2.5 * h < p.y - y < 2 * h and p.x1 < x0 + h and p.x0 > x0 - 22 * h
                  and not NOT_NAMES.search(p.text.upper())]
        words = _name_words(beside + own)
        if not below and not words:
            continue
        price, sure = _price(engine, value, below[0]) if below else (None, False)
        scu = _digits(digits)
        if not scu and any(re.search("OUT ?OF ?STOCK", p.text.upper()) and abs(p.y - y) < 2.6 * h for p in texts):
            scu = "0"
        rows.append((" ".join(words), _match(words, known), int(scu) if scu else None, price, sure))
        amounts.append(found)

    side = _side(texts, amounts)
    return Reading(side, tuple(Row(side, *row) for row in rows),
                   sum(price is None or commodity is None for _, commodity, _, price, _ in rows))


def _amount(found: Text) -> tuple[str, float, list[Text]] | None:
    """(digits, left edge of the amount, name read in the same text) when found holds a row's amount."""
    line = found.text.upper().strip()
    match = re.fullmatch(AMOUNT, line)
    if match:
        return match[1], found.x0, []
    if "/" in line or "CARGO" in line:
        return None
    match = re.search(r"(?<![\d,.])" + AMOUNT + "$", line)  # a long name touching the amount: one text
    if not match or len(line[:match.start()].strip()) <= 5:
        return None
    name = Text(found.text.strip()[:match.start()], found.score, found.box)
    return match[1], found.x1 - 4 * found.h, [name]


def _side(texts: list[Text], amounts: list[Text]) -> Side:
    """From the labels beside the rows: one kind only, else unknown."""
    seen = set()
    for label in texts:
        letters = re.sub(r"[^A-Z]", "", label.text.upper())
        for words, side in SIDES.items():
            if words in letters and any(abs(label.y - a.y) < 4 * a.h and label.x1 > a.x0 - 8 * a.h for a in amounts):
                seen.add(side)
    return seen.pop() if len(seen) == 1 else None


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text.upper().replace("O", "0").replace("Q", "0"))


def _figure(text: str) -> str:
    """The number of a price line: what ends the part before "/SCU"."""
    match = re.search(r"([\dOQ][\dOQ,.]*)$", text.upper().replace(" ", "").split("/")[0])
    return _digits(match[1]) if match else ""


def _price(engine, value: np.ndarray, line: Text) -> tuple[int | None, bool]:
    """(price, sure): sure when both readings agree."""
    first, second = _figure(line.text), _second(engine, value, line)
    if first == second:
        price, sure = first, True
    elif second and first[:1] == "8" and len(first) == len(second) + 1 and first.endswith(second):
        price, sure = second, False  # the currency symbol was read as an 8
    elif len(second) >= 3 and not first:
        price, sure = second, False
    else:
        price, sure = first, False
    return (int(price), sure) if price else (None, False)


def _second(engine, value: np.ndarray, line: Text) -> str:
    """Read the price's line alone: more contrast, enlarged, the currency symbol cut off."""
    h = line.h
    top, bottom = line.box[:, 1].min(), line.box[:, 1].max()
    piece = value[max(0, int(top - .15 * h)):int(bottom + .15 * h),
                  max(0, int(line.x0 - 1.3 * h)):int(line.x1 + .3 * h)].astype(float)
    if not piece.size:
        return ""
    low, high = np.percentile(piece, 20), piece.max()
    piece = np.clip((piece - low) / (high - low + 1e-6), 0, 1)

    lit = np.concatenate([[False], (piece > .45).any(0), [False]])
    edges = np.flatnonzero(lit[1:] != lit[:-1])
    glyphs = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= .12 * h]
    if len(glyphs) < 3:
        return ""
    # The symbol is the first glyph of the last group; what is further left is the frame.
    k = len(glyphs) - 1
    while k > 0 and glyphs[k][0] - glyphs[k - 1][1] < h:
        k -= 1
    cut = (glyphs[k][1] + glyphs[k + 1][0]) // 2 if k + 1 < len(glyphs) else 0

    image = Image.fromarray((255 * (1 - piece[:, cut:])).astype(np.uint8))
    image = image.resize((max(8, int(image.width * 64 / image.height)), 64), Image.Resampling.LANCZOS)
    page = Image.new("L", (image.width + 40, 84), 255)
    page.paste(image, (20, 10))
    return _figure(engine.line(np.asarray(page.convert("RGB"))))


def _words(name: str) -> list[str]:
    """Upper case words; inside a word with letters, 0 and 1 are taken for O and I."""
    name = re.sub(r"SIZE(?=\d)", "SIZE ", name.upper().replace("'", "").replace("’", ""))
    return [word if word.isdigit() else word.replace("0", "O").replace("1", "I")
            for word in re.split(r"[^A-Z0-9]+", name) if word]


def _name_words(texts: list[Text]) -> list[str]:
    """The words of a name in reading order, without box sizes, tabs and single stray letters."""
    lines: list[list[Text]] = []
    for found in sorted(texts, key=lambda t: t.y):
        if lines and found.y - lines[-1][-1].y < .6 * found.h:
            lines[-1].append(found)
        else:
            lines.append([found])
    words: list[str] = []
    for found in (t for line in lines for t in sorted(line, key=lambda t: t.x0)):
        for word in _words(found.text):
            if word.isdigit():
                if word in BOX_SIZES and words[-1:] != ["SIZE"]:
                    continue
            elif len(word) == 1 or word in TABS:
                continue
            words.append(word)
    return words


def _distance(a: str, b: str) -> int:
    """Edit distance."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        corner, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            corner, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, corner + (x != y))
    return row[-1]


def _match(words: list[str], known: list[tuple[str, list[str]]]) -> str | None:
    """The one commodity the words name, or None.

    A run of words must spell it, give or take a few letters (never a digit). What is left over must be short
    noise: not a number, and not a word of any commodity name, so a half-read longer name matches nothing.
    """
    vocabulary = {word for _, parts in known for word in parts}
    noise = [len(word) <= 3 and not word.isdigit() and word not in vocabulary for word in words]
    found: dict[str, tuple[int, int]] = {}
    for start in range(len(words)):
        for end in range(start + 1, len(words) + 1):
            if not all(noise[:start] + noise[end:]):
                continue
            spelled = "".join(words[start:end])
            for name, parts in known:
                key = "".join(parts)
                allowed = 0 if len(key) <= 4 else 1 if len(key) <= 8 else 2
                if abs(len(spelled) - len(key)) > allowed or re.sub(r"\D", "", spelled) != re.sub(r"\D", "", key):
                    continue
                away = _distance(spelled, key)
                if away <= allowed:
                    found[name] = max((-away, len(spelled)), found.get(name, (-away, 0)))
    best = max(found.values(), default=None)
    names = [name for name, rank in found.items() if rank == best]
    return names[0] if len(names) == 1 else None
