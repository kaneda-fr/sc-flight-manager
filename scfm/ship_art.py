"""Which per-model outline drawing (ui/static/ships/<slug>.svg) the SHIP view uses.

The table is explicit and hand-checked: a class name it does not know, after the edition and
livery suffixes are stripped, has no art (the view draws the `cargo.hull` type instead).
"""
from __future__ import annotations

import re

ART: dict[str, str] = {
    "AEGS_Avenger_Titan": "aegs-avenger-titan",
    "AEGS_Avenger_Titan_Renegade": "aegs-avenger-titan-renegade",
    "AEGS_Hammerhead_GS": "aegs-hammerhead",
    "AEGS_Idris_M": "aegs-idris-m",
    "AEGS_Idris_P": "aegs-idris-p",
    "AEGS_Reclaimer": "aegs-reclaimer",
    "AEGS_Redeemer": "aegs-redeemer",
    "AEGS_Tiburon": "aegs-tiburon",
    "ANVL_Asgard": "anvl-asgard",
    "ANVL_C8X_Pisces_Expedition": "anvl-c8x-pisces-expedition",
    "ANVL_C8_Pisces": "anvl-c8-pisces",
    "ANVL_Carrack": "anvl-carrack",
    "ANVL_Carrack_Expedition": "anvl-carrack-expedition",
    "ANVL_Hornet_F7C_Mk2": "anvl-f7c-hornet-mk-ii",
    "ANVL_Liberator": "anvl-liberator",
    "ANVL_Paladin": "anvl-paladin",
    "ANVL_Valkyrie": "anvl-valkyrie",
    "ARGO_MOLE": "argo-mole",
    "ARGO_MOLE_BTALA": "argo-mole",
    "ARGO_MOTH": "argo-moth",
    "ARGO_MPUV": "argo-mpuv",                     # the cargo version
    "ARGO_MPUV_1T": "argo-mpuv-tractor",
    "ARGO_RAFT": "argo-raft",
    "ARGO_SRV": "argo-srv",
    "CNOU_Mustang_Alpha": "cnou-mustang-alpha",
    "CNOU_Nomad": "cnou-nomad",
    "CRUS_Intrepid": "crus-intrepid",
    "CRUS_Spirit_C1": "crus-c1-spirit",
    "CRUS_Spirit_C1_Civilian": "crus-c1-spirit",
    "CRUS_Star_Runner": "crus-mercury-star-runner",
    "CRUS_Starlifter_A2": "crus-a2-hercules",
    "CRUS_Starlifter_C2": "crus-c2-hercules",
    "CRUS_Starlifter_M2": "crus-m2-hercules",
    "DRAK_Caterpillar": "drak-caterpillar",
    "DRAK_Clipper": "drak-clipper",
    "DRAK_Corsair": "drak-corsair",
    "DRAK_Cutlass_Black": "drak-cutlass-black",
    "DRAK_Cutlass_Blue": "drak-cutlass-blue",
    "DRAK_Cutlass_Red": "drak-cutlass-red",
    "DRAK_Cutter": "drak-cutter",
    "DRAK_Cutter_Rambler": "drak-cutter-rambler",
    "DRAK_Cutter_Scout": "drak-cutter-scout",
    "DRAK_Golem_OX": "drak-golem-ox",
    "DRAK_Ironclad": "drak-ironclad",
    "DRAK_Ironclad_Assault": "drak-ironclad-assault",
    "DRAK_Vulture": "drak-vulture",
    "ESPR_Prowler_Utility": "espr-prowler-utility",
    "GAMA_Hyun": "gama-hyun",
    "GAMA_Railen": "gama-railen",
    "GAMA_Syulen": "gama-syulen",
    "GAMA_Tyilui": "gama-tyilui",
    "GLSN_Shiv": "grey-shiv",
    "MISC_Fortune": "misc-fortune",
    "MISC_Freelancer": "misc-freelancer",
    "MISC_Freelancer_DUR": "misc-freelancer-dur",
    "MISC_Freelancer_MAX": "misc-freelancer-max",
    "MISC_Freelancer_MIS": "misc-freelancer-mis",
    "MISC_Hull_A": "misc-hull-a",
    "MISC_Hull_B": "misc-hull-b",
    "MISC_Hull_C": "misc-hull-c",
    "MISC_Reliant": "misc-reliant-kore",          # the base Reliant is the Kore
    "MISC_Reliant_Tana": "misc-reliant-tana",
    "MISC_Starfarer": "misc-starfarer",
    "MISC_Starfarer_Gemini": "misc-starfarer-gemini",
    "MISC_Starlancer_Max": "misc-starlancer-max",
    "MISC_Starlancer_TAC": "misc-starlancer-tac",
    "ORIG_100i": "orig-100i",
    "ORIG_125a": "orig-125a",
    "ORIG_135c": "orig-135c",
    "ORIG_300i": "orig-300i",
    "ORIG_315p": "orig-315p",
    "ORIG_325a": "orig-325a",
    "ORIG_350r": "orig-350r",
    "ORIG_400i": "orig-400i",
    "ORIG_600i": "orig-600i-explorer",            # the base 600i is the Explorer
    "ORIG_600i_Executive_Edition": "orig-600i-executive-edition",
    "ORIG_600i_Touring": "orig-600i-touring",
    "ORIG_890Jump": "orig-890-jump",
    "ORIG_m80": "orig-m80",
    "RSI_Apollo_Medivac": "rsi-apollo-medivac",
    "RSI_Apollo_Triage": "rsi-apollo-triage",
    "RSI_Aurora_GS_CL": "rsi-aurora-mk-i-cl",
    "RSI_Aurora_GS_ES": "rsi-aurora-mk-i-es",
    "RSI_Aurora_GS_LN": "rsi-aurora-mk-i-ln",
    "RSI_Aurora_GS_LX": "rsi-aurora-mk-i-lx",
    "RSI_Aurora_GS_MR": "rsi-aurora-mk-i-mr",
    "RSI_Aurora_GS_SE": "rsi-aurora-mk-i-se",
    "RSI_Aurora_Mk2": "rsi-aurora-mk-ii",
    "RSI_Constellation_Andromeda_GS": "rsi-constellation-mk-iv-andromeda",
    "RSI_Constellation_Aquila_GS": "rsi-constellation-mk-iv-aquila",
    "RSI_Constellation_Mk5_Centaurus": "rsi-constellation-mk-v-centaurus",
    "RSI_Constellation_Phoenix": "rsi-constellation-mk-iv-phoenix",
    "RSI_Constellation_Phoenix_GS": "rsi-constellation-mk-iv-phoenix",
    "RSI_Constellation_Taurus": "rsi-constellation-mk-iv-taurus",
    "RSI_Constellation_Taurus_GS": "rsi-constellation-mk-iv-taurus",
    "RSI_Constellation_Taurus_GS_Military": "rsi-constellation-mk-iv-taurus",
    "RSI_Galaxy": "rsi-galaxy",
    "RSI_Galaxy_TEMP_Cargo": "rsi-galaxy",
    "RSI_Galaxy_TEMP_Medical": "rsi-galaxy",
    "RSI_Hermes": "rsi-hermes",
    "RSI_Perseus": "rsi-perseus",
    "RSI_Polaris": "rsi-polaris",
    "RSI_Salvation": "rsi-salvation",
    "RSI_Zeus_CL": "rsi-zeus-mk-ii-cl",
    "RSI_Zeus_ES": "rsi-zeus-mk-ii-es",
}
SLUGS = frozenset(ART.values())   # the only drawings the server hands out
# 3D models: one per drawing, plus the shape with the cargo arms out for the ships that extend
MODELS = SLUGS | {f"misc-hull-{size}-extended" for size in "abc"}

# edition / livery endings seen in data/ships.json, plus the AI and Wikelo spawns
_SUFFIX = re.compile(
    r"_(?:PU_AI(?:_\w+)?|Wikelo(?:_\w+)?|Collector_(?:Military|Indust|Industrial|Stealth)"
    r"|Exec_(?:Military|Stealth|StealthIndustrial)|FW_25|TSG|BIS295[01]|Showdown|Display"
    r"|CitizenCon2018|Boarded_ShatteredBlade|Pirate)$")


def art_of(class_name: str | None) -> str | None:
    """The drawing for this class: the exact name, then with suffixes stripped one by one."""
    name = class_name or ""
    while name not in ART:
        shorter = _SUFFIX.sub("", name)
        if shorter == name:
            return None
        name = shorter
    return ART[name]
