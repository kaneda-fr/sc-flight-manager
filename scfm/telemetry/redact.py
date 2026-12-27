"""Redaction of everything that is stored or served (recordings, the dev port).

Handles and ids are recognised in the forms Game.log writes them, remembered, and then
removed wherever they appear again. What was learned lives in memory only: it is never
logged, stored or published. The names of other players are masked in the line forms known to
hold one. Limit: they can still appear in free text (chat, notifications) and in forms not met
yet, because nothing marks them as names.
"""
from __future__ import annotations

import ipaddress
import re
import threading

from google.protobuf.descriptor import FieldDescriptor

GONE = "-"

_KEYS = r"(?:nickname|handle|login|username|playerGEID|characterGEID|geid|accountId|account_id|playerId|player_id)"
_IDS = r"(?:playerGEID|characterGEID|geid|accountId|account_id|playerId|player_id)"
_FORMS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\b(?:Player|PlayerId|Handle|Nickname|Login|UserName|AccountId|Account|PlayerGEID|"
    r"CharacterGEID|GEID|leader)\[(?P<v>[^\]]*)\]",
    r"\bplayer\s+\[(?P<v>[^\]]*)\]",                    # "for player [..]", "owner player [..]"
    r"\bPlayer:\s*(?P<v>[^\s\[\],]+)(?=\[\d+\])",       # "Player: name[id]": the name,
    r"\bPlayer:\s*(?:[^\s\[\],]+|-)\[(?P<v>\d+)\]",     # then the id
    rf'\b{_KEYS}\s*=\s*"?(?P<v>[^\s,;"\[\]{{}}()<>]+)',
    rf'"{_KEYS}"\s*:\s*"?(?P<v>[^",}}\]\s]+)',
    rf"\b{_IDS}(?:\s*:\s*|\s+)(?P<v>\d{{3,}})\b",
    r'\bnickname\s*:\s*"?(?P<v>[^\s,;"\[\]{}()<>]+)',
    r"(?<=- name )(?P<v>\S+)(?= - state\b)",
))
# masked where they stand but not remembered: the slot may hold another player's name or the
# Windows user, and blanking that word everywhere would damage unrelated text
_SLOTS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"(?<=Quantum Travel Calibration Started By )(?P<v>[^\s:]+)",
    r'(?P<v>[^\s"\[\]:>]+)(?= has started to QT to your current location)',
    r"(?<=LandingArea: )(?P<v>[^\s']+)(?='s\b)",
    r"(?<=[\\/]Users[\\/])(?P<v>[^\\/\r\n]+)(?=[\\/])",
    # other players, as the game names them near the player
    r"\bPlayer (?P<v>[\w-]+)(?=\[[\d-]+\])",                # "Player name[id] entered this carriage"
    r"\bPlayer (?:[\w-]+)\[(?P<v>\d+)\]",
    r"\bUser: (?P<v>[^\s,]+)(?=,)",
    r"\bkiller '(?P<v>[^']*)'",
    r"\bhosted child id = \S+ name = (?P<v>\S+)",
    r"\bof parent id = \S+ name = (?P<v>\S+)",
    r"\bafter hitting entity: (?P<v>[^\s\[]+)",
    r"\bCollider \[Id: \S+ Name: (?P<v>[^,\]]+)",
    r"\bthe Entity is in: (?P<v>\S+)",
))
# a line without any of these cannot match a form: most lines stop here
_HINTS = ("player", "handle", "nickname", "login", "account", "geid", "username", " - name ",
          "leader[", "has started to qt", "calibration started by", "landingarea:", "users", "user: ",
          "killer", "hosted child", "hitting entity", "the entity is in")
_OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
_IPV4 = re.compile(rf"(?<![\d.])(?:{_OCTET}\.){{3}}{_OCTET}(?!\d|\.\d)")
_IPV6 = re.compile(r"(?<![\w:.])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])")
# never learned: they would blank ordinary words everywhere
_COMMON = frozenset({"unknown", "none", "null", "true", "false", "known", "unsupported",
                     "success", "failed", "player", "invalid", "local", "live", "replay", "mock",
                     "public", "default", "user", "admin",
                     # placeholders for a name, and the states this app publishes
                     "unavailable", "disconnected", "connected", "stale", "waiting", "down",
                     "auth_required", "no_game", "unreadable", "error", "off", "idle"})
_MIN_LENGTH, _MIN_DIGITS = 3, 5


def _ipv6(m: re.Match) -> str:
    text = m.group(0)
    if not any(c.isdigit() for c in text):      # "Foo::Add" is a scope, not an address
        return text
    try:
        ipaddress.IPv6Address(text)
    except ValueError:
        return text
    return GONE


class Redactor:
    """Thread safe: the event loop, the recording writer and request threads share one."""

    def __init__(self) -> None:
        self._learned: set[str] = set()
        self._pattern: re.Pattern | None = None
        self._lock = threading.Lock()

    def learn(self, value: str) -> None:
        value = (value or "").strip().strip("<>")
        if (len(value) < _MIN_LENGTH or value.lower() in _COMMON
                or value.isdigit() and len(value) < _MIN_DIGITS or value in self._learned):
            return
        with self._lock:
            self._learned.add(value)
            words = "|".join(map(re.escape, sorted(self._learned, key=len, reverse=True)))
            # whole words only ("_" separates): a short handle or id is part of many others
            self._pattern = re.compile(rf"(?<![^\W_])(?:{words})(?![^\W_])", re.IGNORECASE)

    def _forms(self, text: str, learn: bool) -> str:
        low = text.lower()
        if not any(h in low for h in _HINTS):
            return text

        def cut(m: re.Match, learn: bool = learn) -> str:
            value = m.group("v")
            if value in ("", GONE):
                return m.group(0)
            if learn:
                self.learn(value)
            start, end = m.start("v") - m.start(), m.end("v") - m.start()
            return m.group(0)[:start] + GONE + m.group(0)[end:]

        for form in _FORMS:
            text = form.sub(cut, text)
        for form in _SLOTS:
            text = form.sub(lambda m: cut(m, False), text)
        return text

    def learn_from(self, line: str) -> None:
        """Remember what a line reveals, when the line itself is not kept."""
        self._forms(line, True)

    def text(self, text: str, *, learn: bool = True) -> str:
        text = self._forms(text, learn)
        if text.count(".") >= 3:
            text = _IPV4.sub(GONE, text)
        if text.count(":") >= 2:
            text = _IPV6.sub(_ipv6, text)
        pattern = self._pattern
        return text if pattern is None else pattern.sub(GONE, text)

    def frame(self, data: dict, descriptor) -> dict:
        """Redact a `MessageToDict` of a frame in place (the dict is a copy of the message).
        Only string fields are touched, so enum names still parse on replay."""
        state = (data.get("actor") or {}).get("state") or {}
        if state.get("player_name"):
            self.learn(state["player_name"])
            state["player_name"] = GONE
        self._message(data, descriptor)
        return data

    def _message(self, data: dict, descriptor) -> None:
        for key, value in data.items():
            field = descriptor.fields_by_name.get(key)
            if field is None:
                continue
            kind = field.message_type
            if kind is not None and kind.GetOptions().map_entry:
                field, kind = kind.fields_by_name["value"], kind.fields_by_name["value"].message_type
                items = [(value, k) for k in value]
            elif isinstance(value, list):
                items = [(value, i) for i in range(len(value))]
            else:
                items = [(data, key)]
            for box, k in items:
                if kind is not None:
                    if kind.full_name.startswith("google.protobuf."):
                        if kind.name in ("Struct", "Value", "ListValue", "Any"):
                            box[k] = self.tree(box[k])
                    else:
                        self._message(box[k], kind)
                elif field.type == FieldDescriptor.TYPE_STRING:
                    box[k] = self.text(box[k], learn=False)

    def tree(self, value):
        """A redacted copy of any JSON-like value (keys are left alone)."""
        if isinstance(value, str):
            return self.text(value, learn=False)
        if isinstance(value, dict):
            return {k: self.tree(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.tree(v) for v in value]
        return value

    def snapshot(self, snap: dict) -> dict:
        """A redacted copy of the status hub's snapshot."""
        values = (snap.get("cockpit") or {}).get("values") or {}
        name = values.get("player_name")
        if isinstance(name, str):
            self.learn(name)
        out = self.tree(snap)
        if isinstance(name, str):
            out["cockpit"]["values"]["player_name"] = GONE
        return out


def player_name_of(msg) -> str:
    """The handle in a frame ("" when absent, or when the schema has no such field)."""
    try:
        return msg.actor.state.player_name
    except AttributeError:
        return ""
