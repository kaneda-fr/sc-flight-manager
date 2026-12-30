"""The commodity terminal's rows from the texts of a picture, with a fake engine and made-up amounts."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("onnxruntime")
from PIL import Image  # noqa: E402

from scfm.ocr import terminal  # noqa: E402
from scfm.ocr.engine import Text  # noqa: E402

COMMODITIES = [
    "Aluminum", "Beryl", "Carbon", "Carbon-Silk", "Hydrogen", "Hydrogen Fuel", "Re-Authorizer Cryptokey (Recalled)",
    "Ship Ammunition", "Ship Ammunition - Size 1", "Ship Ammunition - Size 4", "Ship Decoy Countermeasures",
    "Tin", "Waste", "Xa'Pyen",
]
WIDTH, HEIGHT = 1600, 900
H = 24


def text(value, x, y, width=None, height=H):
    x1 = x + (width or len(value) * 12)
    top, bottom = y - height / 2, y + height / 2
    return Text(value, 0.99, np.array([[x, top], [x1, top], [x1, bottom], [x, bottom]], float))


def row(y, names, amount="7 SCU", price="¤ 1,234/SCU"):
    """A row as the terminal draws it: the name's lines on the left around the amount, the price under it."""
    out = [text(name, 100, y + 24 * i - 12 * (len(names) - 1)) for i, name in enumerate(names)]
    if amount:
        out.append(text(amount, 600 - len(amount) * 12, y, len(amount) * 12))
    if price:
        out.append(text(price, 470, y + 28, 130))
    return out


class Fake:
    def __init__(self, texts, lines):
        self.texts, self.lines, self.seen = texts, list(lines), []

    def read(self, picture):
        self.seen.append(picture.shape)
        return self.texts

    def line(self, picture):
        return self.lines.pop(0)


def read(tmp_path, texts, lines, commodities=COMMODITIES):
    """lines: what the second reading of each price line says, top to bottom."""
    picture = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    for found in texts:
        if "/" in found.text:  # the currency symbol and two groups of digits, as separate blobs
            y, x = int(found.y), WIDTH // 2 + int(found.x0)
            for start in (4, 30, 50, 70):
                picture[y - 8:y + 8, x + start:x + start + 12] = 255
    path = tmp_path / "picture.png"
    Image.fromarray(picture).save(path)
    return terminal.read_picture(path, Fake(texts, lines), commodities)


def one(tmp_path, names, second="1,234/SCU", **kw):
    reading = read(tmp_path, row(200, names, **kw), [second])
    (only,) = reading.rows
    return only


def test_a_row_of_the_buy_page(tmp_path):
    texts = [text("SHOP QUANTITY", 490, 178), *row(200, ["ALUMINUM", "VERY LOW INVENTORY"])]
    reading = read(tmp_path, texts, ["1,234/SCU"])
    assert reading == terminal.Reading("buy", (terminal.Row("buy", "ALUMINUM", "Aluminum", 7, 1234, True),), 0)


def test_the_sell_page_is_told_by_the_cargo_size_under_each_row(tmp_path):
    texts = [*row(200, ["WASTE"], "OSCU", "240/SCU"), text("AVAILABLE CARGO SIZE (SCU)", 350, 262)]
    reading = read(tmp_path, texts, ["240/SCU"])
    assert reading.side == "sell"
    assert reading.rows == (terminal.Row("sell", "WASTE", "Waste", 0, 240, True),)


@pytest.mark.parametrize("labels", [[], ["SHOP QUANTITY", "AVAILABLE CARGO SIZE (SCU)"]])
def test_no_label_or_both_give_no_side(tmp_path, labels):
    texts = [text(label, 420, 178 + 84 * i) for i, label in enumerate(labels)]
    reading = read(tmp_path, texts + row(200, ["TIN"]), ["1,234/SCU"])
    assert reading.side is None and reading.rows[0].side is None


def test_a_label_far_from_the_rows_does_not_count(tmp_path):
    reading = read(tmp_path, [text("SHOP QUANTITY", 490, 700), *row(200, ["TIN"])], ["1,234/SCU"])
    assert reading.side is None


@pytest.mark.parametrize("names, commodity", [
    (["4 8 16 24 ALUMINUM"], "Aluminum"),
    (["BUY", "Byt BERYL"], "Beryl"),
    (["IN DEMAND", "WASTE Y"], "Waste"),
    (["HYDROGEN"], "Hydrogen"),
    (["HYDROGEN FUEL"], "Hydrogen Fuel"),
    (["HYDROGEN FUFL"], "Hydrogen Fuel"),
    (["CARBON"], "Carbon"),
    (["CARBON-SILK"], "Carbon-Silk"),
    (["SHIP AMMUNITION"], "Ship Ammunition"),
    (["SHIP", "AMMUNITION-", "SIZE 4"], "Ship Ammunition - Size 4"),
    (["SHIP Y AMMUNITION- SIZE1"], "Ship Ammunition - Size 1"),
    (["SHIP DECOY", "COUNTERMEASU", "RES"], "Ship Decoy Countermeasures"),
    (["RE-AUTHORIZER", "CRYPTOKEY", "[RECALLEDI"], "Re-Authorizer Cryptokey (Recalled)"),
    (["8 16 24 XA'PYEN"], "Xa'Pyen"),
    (["C4RBON"], None),
    (["SHIP AMMUNITION SIZE 7"], None),
    (["SHIP AMMUNITION SIZE"], None),
    (["SHIP AMMUNITION 7"], None),
    (["CARBON SULK ROPE"], None),
    (["UNOBTAINIUM"], None),
])
def test_names_are_matched_with_the_commodities(tmp_path, names, commodity):
    assert one(tmp_path, names).commodity == commodity


def test_two_equally_close_commodities_match_none(tmp_path):
    reading = read(tmp_path, row(200, ["BORAL"]), ["1,234/SCU"], ["Borax", "Boran"])
    assert reading.rows[0].commodity is None and reading.missed == 1


def test_a_name_touching_the_amount_is_split(tmp_path):
    texts = [text("SHIP DECOY 12,000 SCU", 100, 200, 500), text("¤ 1,234/SCU", 470, 228, 130)]
    (only,) = read(tmp_path, texts + [text("COUNTERMEASURES", 100, 224)], ["1,234/SCU"]).rows
    assert (only.commodity, only.scu, only.price) == ("Ship Decoy Countermeasures", 12000, 1234)


def test_a_symbol_read_as_8_gives_the_second_reading_not_sure(tmp_path):
    only = one(tmp_path, ["TIN"], "1,234/SCU", price="81,234/SCU")
    assert (only.price, only.sure) == (1234, False)


@pytest.mark.parametrize("first, second, kept", [
    ("71,234/SCU", "1,234/SCU", 71234),   # not an 8: the first reading stays
    ("77,000/SCU", "7,700/SCU", 77000),
    ("1,234/SCU", "", 1234),
])
def test_readings_that_differ_are_not_sure(tmp_path, first, second, kept):
    only = one(tmp_path, ["TIN"], second, price=first)
    assert (only.price, only.sure) == (kept, False)


def test_letters_in_amounts_are_zeros(tmp_path):
    only = one(tmp_path, ["TIN"], "1,OOO/SCU", amount="1,OQO SCU", price="1,0OO/SCU")
    assert (only.scu, only.price, only.sure) == (1000, 1000, True)


def test_out_of_stock_without_an_amount_is_zero(tmp_path):
    only = one(tmp_path, ["TIN", "OUT OF STOCK"], amount=" SCU")
    assert only.scu == 0


def test_an_unreadable_amount_is_unknown(tmp_path):
    assert one(tmp_path, ["TIN"], amount=" SCU").scu is None


def test_rows_without_a_price_or_a_name_are_counted_as_missed(tmp_path):
    texts = row(100, ["TIN"]) + row(300, ["WASTE"], price=None) + row(500, ["UNOBTAINIUM"])
    reading = read(tmp_path, texts, ["1,234/SCU", "1,234/SCU"])
    assert reading.missed == 2
    assert [(r.commodity, r.price, r.sure) for r in reading.rows] == [
        ("Tin", 1234, True), ("Waste", None, False), (None, 1234, True)]


def test_a_lone_amount_is_not_a_row(tmp_path):
    reading = read(tmp_path, [text("696 SCU", 500, 200)], [])
    assert reading == terminal.Reading(None, (), 0)


def test_the_right_half_is_read_no_taller_than_1500(tmp_path):
    path = tmp_path / "big.png"
    Image.new("RGB", (4000, 2000)).save(path)
    fake = Fake([], [])
    terminal.read_picture(path, fake, COMMODITIES)
    assert fake.seen == [(1500, 1500, 3)]
