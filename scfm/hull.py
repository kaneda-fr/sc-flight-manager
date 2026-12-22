"""Which generic silhouette the SHIP view draws for a ship, from its class name.

The first matching rule wins. A name matches whole `_`-separated tokens of the class name
(several tokens must be adjacent), so "ROC" is not found in "Rocket". A ship no rule names
is a hauler sized by its hold, else "generic".
"""
from __future__ import annotations

_BY_NAME: tuple[tuple[str, str], ...] = (
    ("mining", "MOLE Prospector Arrastra ROC Golem Orion"),
    ("salvage", "Vulture Reclaimer Salvation Fortune"),
    ("capital", "Idris Javelin Polaris Kraken Perseus Nautilus Pioneer Hull_D Hull_E "
                "Liberator 890Jump Endeavor Odyssey"),
    ("explorer", "Carrack Terrapin Constellation_Aquila 600i Corsair C8X_Pisces_Expedition"),
    ("heavy_fighter", "Hammerhead Redeemer Vanguard Scorpius Hurricane Ares Eclipse "
                      "Retaliator Harbinger Sentinel Warden Paladin Valkyrie Cutlass_Steel"),
    ("fighter", "Gladius Arrow Hornet Sabre Blade Glaive Talon Khartu Buccaneer Mustang "
                "Avenger Aurora Gladiator Fury Merlin Archimedes Razor Defender Lightning "
                "Scythe Hawk Mantis Pisces"),
    ("hauler_large", "Hull_C"),
)
_BY_CAPACITY: tuple[tuple[float, str], ...] = (
    (400, "hauler_large"), (96, "hauler_medium"), (1, "hauler_small"))
HULL_TYPES = (*(hull for hull, _ in _BY_NAME[:-1]),
              *(hull for _, hull in _BY_CAPACITY), "generic")


def hull_of(class_name: str | None, capacity_scu: float | None) -> str:
    if not class_name:
        return "generic"
    name = f"_{class_name.lower()}_"
    for hull, names in _BY_NAME:
        if any(f"_{n}_" in name for n in names.lower().split()):
            return hull
    for minimum, hull in _BY_CAPACITY:
        if capacity_scu is not None and capacity_scu >= minimum:
            return hull
    return "generic"
