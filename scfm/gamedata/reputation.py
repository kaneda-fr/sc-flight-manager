"""The reputation each contract gives when completed, from the player's own game files.

Neither the telemetry nor Game.log says anything of the reputation; the log gives the id of a contract, and Data\\Game2.dcb
what the contract of that id is meant to give. That is the listed amount: what the game really gave is not known, and
a shared contract may give less. Some contracts have an amount worked out by the game's servers: these are left out.

Read once per patch, as it is unpacked: no copy of the file is made. The result is kept in the app's cache on the player's PC.
"""
from __future__ import annotations

import json
import logging
import re
import struct
import time
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from scfm.cargo import _read_json, _write
from scfm.gamedata import archive
from scfm.gamedata.datacore import DataCore
from scfm.telemetry.profile import channel_root

log = logging.getLogger(__name__)

VERSION = 1
DATA = "Data\\Game2.dcb"
WORDS = "Data\\Localization\\english\\global.ini"
# the structs whose rows are read
STRUCTS = ("CareerContract", "Contract", "ContractResults", "ContractResult_LegacyReputation", "SReputationAmountParams",
           "FactionReputation", "SReputationScopeParams", "SReputationRewardAmount")
_RECORD = re.compile(r"^.*?FactionReputation_(?:Lawful_|Unlawful_|Guild_)?")
_WORD = re.compile(r"(?<=[a-z])(?=[A-Z])")


class Loaded(NamedTuple):
    contracts: dict[str, list]      # {contract definition id: [[name, amount, "" | "guild" | "affinity"]]}, the company first
    error: str | None = None        # missing | encrypted | unreadable
    seconds: float | None = None    # None: from the cache


def load(exe: Path, cache: Path) -> Loaded:
    """For the game at `exe`, read from its archive once per patch. Blocking: call it in a thread."""
    path = channel_root(Path(exe)) / "Data.p4k"
    try:
        st = path.stat()
    except OSError:
        return Loaded({}, "missing")
    stamp, known = [str(path), st.st_size, st.st_mtime_ns], _read_json(cache)
    if isinstance(known, dict) and known.get("version") == VERSION and known.get("archive") == stamp and isinstance(known.get("contracts"), dict):
        return Loaded(known["contracts"], known.get("error"))
    start, found, error = time.perf_counter(), {}, None
    try:
        found = _from(path)
    except archive.Missing:
        error = "missing"
    except archive.Encrypted:
        error = "encrypted"
    except (archive.ArchiveError, ValueError, IndexError, struct.error) as e:
        log.warning("the game's contracts could not be read: %s", e)
        error = "unreadable"
    except OSError as e:                    # tried again at the next start
        log.warning("the game's contracts could not be read: %s", type(e).__name__)
        return Loaded({}, "unreadable")
    got = Loaded(found, error, time.perf_counter() - start)
    try:
        _write(cache, json.dumps({"version": VERSION, "archive": stamp, "error": error, "contracts": found}))
    except OSError:
        log.warning("the reputation of the contracts could not be saved")
    return got


def _from(path: Path) -> dict[str, list]:
    try:
        words = _words(archive.read(path, WORDS))
    except archive.ArchiveError as e:
        log.info("no names from the game's texts: %s", type(e).__name__)
        words = {}
    pieces = archive.stream(path, DATA)
    next(pieces)                            # its size
    return gains(DataCore(pieces, STRUCTS), words)


def _words(raw: bytes) -> dict[str, str]:
    """The game's English texts, by key in lower case."""
    lines = (line.partition("=") for line in raw.decode("utf-8-sig", "replace").splitlines())
    return {key.split(",")[0].strip().lower(): text.strip() for key, _, text in lines}


def gains(core: DataCore, words: dict[str, str]) -> dict[str, list]:
    names = {}
    for guid, (record, row) in core.records("FactionReputation").items():
        names[guid] = words.get(row["displayName"].lstrip("@").lower()) or _WORD.sub(" ", _RECORD.sub("", record)).replace("_", " ")
    kinds = {guid: "guild" if record.endswith("_Guild") else "affinity" if record.endswith("_Affinity") else ""
             for guid, (record, _) in core.records("SReputationScopeParams").items()}
    amounts = {guid: row["reputationAmount"] for guid, (_, row) in core.records("SReputationRewardAmount").items()}
    out: dict[str, list] = {}
    for contract in core.rows("CareerContract") + core.rows("Contract"):
        got: dict[tuple[str, str], int] = {}
        for result in contract["contractResults"]["contractResults"]:
            if result is None or result.kind != "ContractResult_LegacyReputation" or not (result["missionResults"] or [False])[0]:
                continue                    # the first of the results: completed
            listed = result["contractResultReputationAmounts"]
            name, amount = names.get(listed["factionReputation"]), amounts.get(listed["reward"])
            if name and amount:
                key = name, kinds.get(listed["reputationScope"], "")
                got[key] = got.get(key, 0) + amount
        if got:
            out[contract["id"]] = _rows(got, lambda x: (x[1] < 0, x[0][1] != "", -x[1], x[0]))    # the company first, losses last
    return out


def _rows(got: dict[tuple[str, str], int], order) -> list:
    return [[name, amount, kind] for (name, kind), amount in sorted(got.items(), key=order)]


def total(contracts: dict[str, list], done: Iterable[str | None]) -> list:
    """What the completed contracts gave together, most first; one that is not known adds nothing."""
    got: dict[tuple[str, str], int] = {}
    for contract in done:
        for name, amount, kind in contracts.get((contract or "").lower(), ()):
            got[name, kind] = got.get((name, kind), 0) + amount
    return _rows(got, lambda x: (-x[1], x[0][1] != "", x[0]))
