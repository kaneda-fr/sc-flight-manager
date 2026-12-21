"""Read the telemetry passphrase from the player's game profile, like CIG's StarDeck plugin.

    <channel root>/USER/Client/<any>/Profiles/default/attributes.xml
        <Attributes Version="1"><Attr name="GameTelemetryPassphrase" value="..."/>...</Attributes>

The channel root is the folder holding Bin64 (exe.parent.parent, e.g. ...\\StarCitizen\\LIVE).
Path segments match case-insensitively. Several clients may exist; newest-modified first.
Nothing here logs or returns the passphrase except `find_*`, whose callers must not log it.
"""
from __future__ import annotations

import logging
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

ATTRIBUTE = "GameTelemetryPassphrase"
MAX_BYTES = 1_000_000
_TAIL = ("Profiles", "default", "attributes.xml")


def valid_passphrase(value: object) -> bool:
    """1-128 printable ASCII characters (32..126)."""
    return (isinstance(value, str) and 1 <= len(value) <= 128
            and all(32 <= ord(c) <= 126 for c in value))


def channel_root(exe: Path) -> Path:
    """The folder holding Bin64: <root>/Bin64/StarCitizen.exe."""
    return Path(exe).parent.parent


def _child(parent: Path, name: str) -> Path | None:
    """The directory entry of `parent` named `name`, ignoring case."""
    try:
        for entry in os.scandir(parent):
            if entry.name.lower() == name.lower():
                return Path(entry.path)
    except OSError:
        pass
    return None


def _subdirs(parent: Path) -> list[Path]:
    try:
        return [Path(e.path) for e in os.scandir(parent) if e.is_dir()]
    except OSError:
        return []


def profile_files(root: Path) -> list[Path]:
    """Existing attributes.xml files under root, newest-modified first."""
    user = _child(root, "USER")
    client = _child(user, "Client") if user else None
    found: list[tuple[int, Path]] = []
    for sub in _subdirs(client) if client else []:
        path: Path | None = sub
        for seg in _TAIL:
            path = _child(path, seg) if path else None
        if path is not None and path.is_file():
            try:
                found.append((path.stat().st_mtime_ns, path))
            except OSError:
                continue
    found.sort(key=lambda t: (-t[0], str(t[1])))
    return [p for _, p in found]


def passphrase_in(xml_text: str) -> str | None:
    """The GameTelemetryPassphrase value, or None when missing, empty or malformed XML.
    The value is NOT validated here."""
    # Files are tiny and have no DTD; refuse any, so no entity expansion can happen.
    if "<!DOCTYPE" in xml_text.upper() or "<!ENTITY" in xml_text.upper():
        return None
    try:
        tree = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    for attr in tree.iter("Attr"):
        if attr.get("name") == ATTRIBUTE:
            return attr.get("value") or None
    return None


@dataclass(frozen=True)
class ProfileLookup:
    passphrase: str | None
    path: Path | None
    stamp: tuple          # (path, mtime_ns, size) of every candidate: changes when any file does


def profile_stamp(exe: Path) -> tuple:
    out = []
    for p in profile_files(channel_root(exe)):
        try:
            st = p.stat()
            out.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            continue
    return tuple(out)


def _read(path: Path) -> str | None:
    with open(path, "rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        log.info("telemetry profile %s is larger than %d bytes; skipped", path, MAX_BYTES)
        return None
    return data.decode("utf-8", errors="replace")


def find_profile(exe: Path) -> ProfileLookup:
    """First valid passphrase among the profile files, newest first."""
    stamp = profile_stamp(exe)
    for path in profile_files(channel_root(exe)):
        try:
            text = _read(path)
        except OSError as e:
            log.info("telemetry profile %s unreadable: %s", path, e)
            continue
        value = None if text is None else passphrase_in(text)
        if value is None:
            log.debug("telemetry profile %s: no passphrase", path)
        elif not valid_passphrase(value):
            log.info("telemetry profile %s: passphrase present but invalid "
                     "(needs 1-128 printable ASCII); skipped", path)
        else:
            log.info("telemetry passphrase found in %s", path)
            return ProfileLookup(value, path, stamp)
    return ProfileLookup(None, None, stamp)


def find_passphrase(exe: Path) -> tuple[str, Path] | None:
    found = find_profile(exe)
    return (found.passphrase, found.path) if found.passphrase else None


def channel_name(path: Path) -> str:
    """'LIVE' for <...>/LIVE/USER/Client/0/Profiles/default/attributes.xml."""
    try:
        return path.parents[5].name
    except IndexError:
        return "?"
