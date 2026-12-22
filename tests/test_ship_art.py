import json
from collections import Counter
from pathlib import Path

import pytest

from scfm.cargo import CargoBook
from scfm.ship_art import ART, SLUGS, art_of

ROOT = Path(__file__).parents[1] / "scfm"
SHIPS_DIR = ROOT / "ui" / "static" / "ships"
SHIPS = json.loads((ROOT / "data" / "ships.json").read_text())["ships"]
NO_ART = {"ARGO_CSV_Cargo", "DRAK_Mule", "GRIN_UTV", "TMBL_Cyclone"}   # no drawing exists
# drawings more than one table entry names on purpose: same hull under another class name
SHARED = {"argo-mole", "crus-c1-spirit", "rsi-constellation-mk-iv-phoenix",
          "rsi-constellation-mk-iv-taurus", "rsi-galaxy"}


def test_every_mapped_drawing_exists():
    assert not [slug for slug in SLUGS if not (SHIPS_DIR / f"{slug}.svg").is_file()]
    assert SLUGS == frozenset(ART.values())


def test_a_drawing_is_shared_only_on_purpose():
    assert {slug for slug, n in Counter(ART.values()).items() if n > 1} == SHARED


def test_table_keys_are_packaged_classes():
    assert set(ART) <= set(SHIPS)


def test_every_packaged_ship_has_art_but_the_known_ones():
    assert {name for name in SHIPS if art_of(name) is None} == NO_ART


@pytest.mark.parametrize("class_name, slug", [
    ("CRUS_Starlifter_C2", "crus-c2-hercules"),
    ("AEGS_Idris_P_FW_25", "aegs-idris-p"),
    ("AEGS_Idris_P_TSG", "aegs-idris-p"),
    ("ANVL_Carrack_BIS2950", "anvl-carrack"),
    ("ANVL_Carrack_Expedition", "anvl-carrack-expedition"),
    ("ORIG_600i_BIS2951", "orig-600i-explorer"),
    ("ORIG_600i_Executive_Edition", "orig-600i-executive-edition"),
    ("AEGS_Avenger_Titan_Renegade", "aegs-avenger-titan-renegade"),
    ("AEGS_Reclaimer_Showdown", "aegs-reclaimer"),
    ("CNOU_Mustang_Alpha_CitizenCon2018", "cnou-mustang-alpha"),
    ("RSI_Constellation_Andromeda_GS_Display", "rsi-constellation-mk-iv-andromeda"),
    ("DRAK_Cutlass_Black_PU_AI_CIV", "drak-cutlass-black"),
    ("DRAK_Cutlass_Black_PU_AI_Crim_Light", "drak-cutlass-black"),
    ("MISC_Freelancer_MAX_Wikelo_War_Special", "misc-freelancer-max"),
    ("DRAK_Caterpillar_Pirate_PU_AI_NT", "drak-caterpillar"),
    ("AEGS_Idris_P_Collector_Military", "aegs-idris-p"),
])
def test_resolves_the_class_then_its_stripped_variant(class_name, slug):
    assert art_of(class_name) == slug


@pytest.mark.parametrize("class_name", [None, "", "ACME_Unknown", "DRAK_Cutlass",
                                        "DRAK_Cutlass_Black_Prototype", "_PU_AI_CIV"])
def test_unknown_ships_have_no_art(class_name):
    assert art_of(class_name) is None


def test_cargo_status_publishes_the_art():
    book = CargoBook({})
    book.follow("CRUS_Starlifter_C2")
    assert book.status()["art"] == "crus-c2-hercules"
    book.follow("ACME_Unknown")
    assert book.status()["art"] is None
