import json

import pytest

from scfm.cargo import TABLE_PATH, CargoBook
from scfm.hull import HULL_TYPES, hull_of

SHIPS = json.loads(TABLE_PATH.read_text(encoding="utf-8"))["ships"]


@pytest.mark.parametrize("class_name, capacity, expected", [
    ("ARGO_MOLE", 32, "mining"),
    ("DRAK_Golem_OX", 64, "mining"),
    ("MISC_Prospector", None, "mining"),
    ("DRAK_Vulture", 12, "salvage"),
    ("AEGS_Reclaimer_Showdown", 420, "salvage"),
    ("MISC_Fortune", 16, "salvage"),
    ("RSI_Salvation", 6, "salvage"),
    ("AEGS_Idris_P_FW_25", 1374, "capital"),
    ("RSI_Polaris", 576, "capital"),
    ("RSI_Perseus", 96, "capital"),
    ("ORIG_890Jump", 388, "capital"),
    ("ANVL_Liberator", 400, "capital"),
    ("MISC_Hull_D", None, "capital"),
    ("ANVL_Carrack_Expedition", 456, "explorer"),
    ("ORIG_600i_Touring", 20, "explorer"),
    ("DRAK_Corsair", 72, "explorer"),
    ("RSI_Constellation_Aquila_GS", 96, "explorer"),
    ("ANVL_C8X_Pisces_Expedition", 4, "explorer"),
    ("AEGS_Hammerhead_GS", 64, "heavy_fighter"),
    ("AEGS_Redeemer", 2, "heavy_fighter"),
    ("ANVL_Paladin", 4, "heavy_fighter"),
    ("ANVL_Valkyrie_BIS2950", 90, "heavy_fighter"),
    ("DRAK_Cutlass_Steel", None, "heavy_fighter"),
    ("AEGS_Gladius", None, "fighter"),
    ("ANVL_Arrow", None, "fighter"),
    ("RSI_Aurora_MR", 3, "fighter"),
    ("ANVL_Hornet_F7C_Mk2", 2, "fighter"),
    ("ANVL_C8_Pisces", 4, "fighter"),
    ("CNOU_Mustang_Alpha", 4, "fighter"),
    ("DRAK_Cutlass_Black_BIS2950", 46, "hauler_small"),
    ("CRUS_Spirit_C1", 64, "hauler_small"),
    ("MISC_Freelancer", 66, "hauler_small"),
    ("MISC_Hull_A", 64, "hauler_small"),
    ("MISC_Freelancer_MAX", 120, "hauler_medium"),
    ("CRUS_Starlifter_A2", 216, "hauler_medium"),
    ("RSI_Constellation_Taurus", 174, "hauler_medium"),
    ("DRAK_Caterpillar", 576, "hauler_large"),
    ("CRUS_Starlifter_C2", 696, "hauler_large"),
    ("MISC_Hull_C", None, "hauler_large"),
])
def test_type_by_class_name(class_name, capacity, expected):
    assert hull_of(class_name, capacity) == expected


@pytest.mark.parametrize("capacity, expected", [
    (400, "hauler_large"), (399, "hauler_medium"), (96, "hauler_medium"),
    (95, "hauler_small"), (1, "hauler_small"), (0.5, "generic"), (0, "generic"), (None, "generic"),
])
def test_capacity_decides_when_no_name_matches(capacity, expected):
    assert hull_of("ACME_Unknown", capacity) == expected


def test_names_match_whole_tokens_case_insensitively():
    assert hull_of("argo_mole", None) == "mining"
    assert hull_of("GRIN_ROC_DS", None) == "mining"
    # ROC, ARES, HAWK inside a longer token are not those ships
    for name in ("ACME_Rocket", "ACME_Antares", "ACME_Seahawk", "ACME_Hull_Cx"):
        assert hull_of(name, None) == "generic"


@pytest.mark.parametrize("class_name", [None, ""])
def test_no_ship_is_generic(class_name):
    assert hull_of(class_name, 500) == "generic"


def test_every_packaged_ship_has_a_type():
    assert {hull_of(name, scu) for name, scu in SHIPS.items()} <= set(HULL_TYPES)


def test_cargo_status_publishes_the_hull():
    book = CargoBook({"ARGO_MOLE": 32})
    book.follow("ARGO_MOLE")
    assert book.status()["hull"] == "mining"
    book.follow("ACME_Unknown")
    assert book.status()["hull"] == "generic"
    book.set_capacity(500, at=1)
    assert book.status()["hull"] == "hauler_large"
