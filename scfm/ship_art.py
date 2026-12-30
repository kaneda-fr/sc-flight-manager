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

# Ships without a cargo hold, so absent from data/ships.json. Class names checked on 2026-12-26
# against api.star-citizen.wiki and the StarCitizenWiki/scunpacked-data file names (4.10.3-LIVE).
NO_CARGO: dict[str, str] = {
    "AEGS_Avenger_Stalker": "aegs-avenger-stalker",
    "AEGS_Avenger_Warlock": "aegs-avenger-warlock",
    "AEGS_Eclipse": "aegs-eclipse",
    "AEGS_Gladius": "aegs-gladius",
    "AEGS_Gladius_Dunlevy": "aegs-gladius-dunlevy",
    "AEGS_Gladius_PIR": "aegs-gladius-pirate-edition",
    "AEGS_Gladius_Valiant": "aegs-gladius-valiant",
    "AEGS_Javelin": "aegs-javelin",
    "AEGS_Retaliator": "aegs-retaliator",
    "AEGS_Sabre": "aegs-sabre",
    "AEGS_Sabre_Comet": "aegs-sabre-comet",
    "AEGS_Sabre_Firebird": "aegs-sabre-firebird",
    "AEGS_Sabre_Peregrine": "aegs-sabre-peregrine",
    "AEGS_Sabre_Raven": "aegs-sabre-raven",
    "AEGS_Sabre_Raven_EX": "aegs-sabre-raven-ex",
    "AEGS_Vanguard": "aegs-vanguard-warden",     # the base Vanguard is the Warden
    "AEGS_Vanguard_Harbinger": "aegs-vanguard-harbinger",
    "AEGS_Vanguard_Hoplite": "aegs-vanguard-hoplite",
    "AEGS_Vanguard_Sentinel": "aegs-vanguard-sentinel",
    "ANVL_Arrow": "anvl-arrow",
    "ANVL_C8R_Pisces": "anvl-c8r-pisces",
    "ANVL_Gladiator": "anvl-gladiator",
    "ANVL_Hawk": "anvl-hawk",
    "ANVL_Hornet_F7A_Mk1": "anvl-f7a-hornet-mk-i",
    "ANVL_Hornet_F7A_Mk2": "anvl-f7a-hornet-mk-ii",
    "ANVL_Hornet_F7C": "anvl-f7c-hornet-mk-i",
    "ANVL_Hornet_F7CM": "anvl-f7c-m-super-hornet-mk-i",
    "ANVL_Hornet_F7CM_Heartseeker": "anvl-f7c-m-super-hornet-heartseeker-mk-i",
    "ANVL_Hornet_F7CM_Mk2": "anvl-f7c-m-super-hornet-mk-ii",
    "ANVL_Hornet_F7CM_Mk2_Heartseeker": "anvl-f7c-m-hornet-heartseeker-mk-ii",
    "ANVL_Hornet_F7CR": "anvl-f7c-r-hornet-tracker-mk-i",
    "ANVL_Hornet_F7CR_Mk2": "anvl-f7c-r-hornet-tracker-mk-ii",
    "ANVL_Hornet_F7CS": "anvl-f7c-s-hornet-ghost-mk-i",
    "ANVL_Hornet_F7CS_Mk2": "anvl-f7c-s-hornet-ghost-mk-ii",
    "ANVL_Hornet_F7C_Wildfire": "anvl-f7c-hornet-wildfire-mk-i",
    "ANVL_Hurricane": "anvl-hurricane",
    "ANVL_Lightning_F8C": "anvl-f8c-lightning",
    "ANVL_Lightning_F8C_Exec": "anvl-f8c-lightning-executive-edition",
    "ANVL_Lightning_F8C_Plat": "anvl-f8c-lightning",
    "ANVL_Terrapin": "anvl-terrapin",
    "ANVL_Terrapin_Medic": "anvl-terrapin-medic",
    "ARGO_MPUV_Transport": "argo-mpuv-personnel",
    "BANU_Defender": "banu-defender",
    "CNOU_Mustang_Beta": "cnou-mustang-beta",
    "CNOU_Mustang_Delta": "cnou-mustang-delta",
    "CNOU_Mustang_Gamma": "cnou-mustang-gamma",
    "CNOU_Mustang_Omega": "cnou-mustang-omega",
    "CRUS_Spirit_A1": "crus-a1-spirit",
    "CRUS_Starfighter_Inferno": "crus-ares-inferno",
    "CRUS_Starfighter_Ion": "crus-ares-ion",
    "DRAK_Buccaneer": "drak-buccaneer",
    "DRAK_Command_Module": "drak-command-module",
    "DRAK_Cutlass_Steel": "drak-cutlass-steel",
    "DRAK_Dragonfly": "drak-dragonfly-black",    # the base Dragonfly is the Black
    "DRAK_Dragonfly_Pink": "drak-dragonfly-starkitten-edition",
    "DRAK_Dragonfly_Yellow": "drak-dragonfly-yellowjacket",
    "DRAK_Golem": "drak-golem",
    "DRAK_Golem_BTALA": "drak-golem",
    "DRAK_Herald": "drak-herald",
    "DRAK_Marauder": "drak-marauder",
    "DRAK_Pitbull": "drak-pitbull",
    "ESPR_Prowler": "espr-prowler",
    "ESPR_Talon": "espr-talon",
    "ESPR_Talon_Shrike": "espr-talon-shrike",
    "GLSN_Basher": "grey-basher",
    "KRIG_L21_Wolf": "krig-l-21-wolf",
    "KRIG_L22_AlphaWolf": "krig-l-22-alpha-wolf",
    "KRIG_P52_Merlin": "krig-p-52-merlin",
    "KRIG_P72_Archimedes": "krig-p-72-archimedes",
    "KRIG_P72_Archimedes_Emerald": "krig-p-72-archimedes-emerald",
    "KRIG_S65_Stingray": "krig-s-65-stingray",
    "KRIG_S65_Stingray_BALLISTIC": "krig-s-65-stingray",
    "MISC_Fury": "mrai-fury",                    # Mirai ships that kept the MISC prefix
    "MISC_Fury_LX": "mrai-fury-lx",
    "MISC_Fury_Miru": "mrai-fury-mx",
    "MISC_Prospector": "misc-prospector",
    "MISC_Prospector_BTALA": "misc-prospector",
    "MISC_Razor": "mrai-razor",
    "MISC_Razor_EX": "mrai-razor-ex",
    "MISC_Razor_LX": "mrai-razor-lx",
    "MISC_Reliant_Mako": "misc-reliant-mako",
    "MISC_Reliant_Sen": "misc-reliant-sen",
    "MISC_Starlite": "misc-starlite",
    "MRAI_Guardian": "mrai-guardian",
    "MRAI_Guardian_MX": "mrai-guardian-mx",
    "MRAI_Guardian_Military": "mrai-guardian",   # Wikelo edition, named without "Collector"
    "MRAI_Guardian_QI": "mrai-guardian-qi",
    "ORIG_85X": "orig-85x",
    "ORIG_X1": "orig-x1",
    "ORIG_X1_Force": "orig-x1-force",
    "ORIG_X1_Velocity": "orig-x1-velocity",
    "ORIG_m50": "orig-m50",
    "RSI_Mantis": "rsi-mantis",
    "RSI_Meteor": "rsi-meteor",
    "RSI_Scorpius": "rsi-scorpius",
    "RSI_Scorpius_Antares": "rsi-scorpius-antares",
    "RSI_Scorpius_Stealth": "rsi-scorpius",      # Wikelo edition
    "RSI_Skylark": "rsi-skylark",
    "VNCL_Blade": "espr-blade",                  # flown as the Esperia replica
    "VNCL_Glaive": "espr-glaive",
    "VNCL_Mauler": "vncl-mauler-destroyer",
    "VNCL_Scythe": "vncl-scythe",
    "VNCL_Stinger": "espr-stinger",
    "XIAN_Nox": "xnaa-nox",
    "XIAN_Nox_Kue": "xnaa-nox-kue",
    "XIAN_Scout": "xnaa-khartu-al",
    "XNAA_SanTokYai": "xnaa-san-tok-yai",
}
ART |= NO_CARGO
SLUGS = frozenset(ART.values())   # the only drawings the server hands out

# edition / livery endings seen in the public class name lists, plus the AI and Wikelo spawns
_SUFFIX = re.compile(
    r"_(?:PU_AI(?:_\w+)?|Wikelo(?:_\w+)?"
    r"|Collector_(?:Military|Milt|Indust|Industrial|Stealth|Competition|Medic|Mod)"
    r"|Exec_(?:Military|Stealth|StealthIndustrial)|FW_25|TSG|BIS295[01]|Showdown|Display"
    r"|CitizenCon2018|Boarded_ShatteredBlade|Pirate)$", re.IGNORECASE)
_BY_NAME = {name.lower(): slug for name, slug in ART.items()}   # the public lists disagree on the case


def art_of(class_name: str | None) -> str | None:
    """The drawing for this class: the exact name, then with suffixes stripped one by one."""
    name = class_name or ""
    while name.lower() not in _BY_NAME:
        shorter = _SUFFIX.sub("", name)
        if shorter == name:
            return None
        name = shorter
    return _BY_NAME[name.lower()]


def size_of(class_name: str, sizes: dict[str, float]) -> float | None:
    """The ship's longest side from `sizes`; an edition or livery has its base ship's. None when unknown."""
    while class_name not in sizes:
        base = _SUFFIX.sub("", class_name)
        if base == class_name:
            return None
        class_name = base
    return sizes[class_name]
