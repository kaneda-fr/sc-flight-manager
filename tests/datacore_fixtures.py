"""A made-up DataCore file (Game2.dcb), built in code: no game data here."""
import struct

BOOL, INT, TEXT, LOCALE, GUID, CLASS, STRONG, REF = 1, 4, 10, 13, 14, 0x10, 0x110, 0x310
ORDER = [2, 3, 4, 5, 6, 7, 8, 9, BOOL, 11, 12, GUID, TEXT, LOCALE, 15, STRONG, 0x210, REF, "options"]
COUNTS = [BOOL, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, GUID, TEXT, LOCALE, 15, STRONG, 0x210, REF, "options"]
SIZE = {BOOL: 1, INT: 4, TEXT: 4, LOCALE: 4, GUID: 16, STRONG: 8, REF: 20}
# name -> (parent, [(property, type, the struct of a class or a pointer, array)])
STRUCTS = {
    "ContractBase": (None, [("id", GUID, None, 0), ("hidden", BOOL, None, 0)]),
    "Contract": ("ContractBase", [("contractResults", CLASS, "ContractResults", 0)]),
    "CareerContract": (None, [("id", GUID, None, 0), ("debugName", TEXT, None, 0), ("contractResults", CLASS, "ContractResults", 0)]),
    "ContractResults": (None, [("time", INT, None, 0), ("contractResults", STRONG, "ContractResultBase", 1)]),
    "ContractResultBase": (None, []),
    "ContractResult_Other": (None, [("missionResults", BOOL, None, 1)]),
    "ContractResult_LegacyReputation": (None, [("missionResults", BOOL, None, 1), ("contractResultReputationAmounts", CLASS, "SReputationAmountParams", 0)]),
    "SReputationAmountParams": (None, [("factionReputation", REF, "FactionReputation", 0), ("reputationScope", REF, "SReputationScopeParams", 0),
                                       ("reward", REF, "SReputationRewardAmount", 0)]),
    "FactionReputation": (None, [("name", TEXT, None, 0), ("displayName", LOCALE, None, 0)]),
    "SReputationScopeParams": (None, [("scopeName", TEXT, None, 0)]),
    "SReputationRewardAmount": (None, [("editorName", TEXT, None, 0), ("reputationAmount", INT, None, 0)]),
}


def guid(text):
    x = text.replace("-", "")
    return struct.pack("<QQ", int(x[:16], 16), int(x[16:], 16))


def uid(n):
    return f"0000000a-1111-4222-8333-{n:012d}"


def datacore(instances, records, version=8):
    """instances: {struct: [{property: value}]}; a strong pointer is (struct, instance), a reference the guid of a record or None.
    records: [(name, guid, struct, instance)]"""
    names = list(STRUCTS)
    blob, text, values = b"", b"", {k: b"" for k in ORDER}

    def said(s):
        nonlocal text
        at, text = len(text), text + s.encode() + b"\0"
        return struct.pack("<I", at)

    def named(s):
        nonlocal blob
        at, blob = len(blob), blob + s.encode() + b"\0"
        return at

    def props(name):
        parent, own = STRUCTS[name]
        return (props(parent) if parent else []) + own

    def size(name):
        return sum(8 if arr else size(of) if t == CLASS else SIZE[t] for _, t, of, arr in props(name))

    def one(t, of, v):
        if t == CLASS:
            return laid(of, v)
        if t == BOOL:
            return bytes([v])
        if t == INT:
            return struct.pack("<i", v)
        if t in (TEXT, LOCALE):
            return said(v)
        if t == GUID:
            return guid(v)
        if t == STRONG:
            return struct.pack("<II", names.index(v[0]), v[1]) if v else b"\xff" * 8
        return struct.pack("<I", 0) + (guid(v) if v else bytes(16))

    def laid(name, row):
        out = b""
        for prop, t, of, arr in props(name):
            if arr:
                first = len(values[t]) // SIZE[t]
                new = b"".join(one(t, of, v) for v in row[prop])
                values[t] += new
                out += struct.pack("<II", len(row[prop]), first)
            else:
                out += one(t, of, row[prop])
        return out

    data = b"".join(laid(n, row) for n, rows in instances.items() for row in rows)
    structs = defs = b""
    first = 0
    for n in names:
        parent, own = STRUCTS[n]
        structs += struct.pack("<IIHHI", named(n), names.index(parent) if parent else 0xFFFFFFFF, len(own), first, size(n))
        first += len(own)
        for prop, t, of, arr in own:
            defs += struct.pack("<IHHHH", named(prop), names.index(of) if of else 0, t, arr, 0)
    maps = b"".join(struct.pack("<II", len(rows), names.index(n)) for n, rows in instances.items())
    recs = b"".join(struct.pack("<4I", named(n), 0, 0, names.index(s)) + guid(g) + struct.pack("<HH", i, 0) for n, g, s, i in records)
    counts = [len(values[k]) // SIZE.get(k, 4) for k in COUNTS]
    head = struct.pack("<30I", 0, version, 0, 0, len(names), first, 0, len(instances), len(records), *counts, 0, 0)
    head = head[:112] + struct.pack("<II", len(text), len(blob))
    return head + structs + defs + maps + recs + b"".join(values[k] for k in ORDER) + text + blob + data


def result(faction, scope, reward, when=(1, 0, 0, 0, 0)):
    return {"missionResults": when, "contractResultReputationAmounts": {"factionReputation": faction, "reputationScope": scope, "reward": reward}}


LEGACY = "ContractResult_LegacyReputation"
FTL, GUILD, STANDING, GUILDS, AFFINITY, FIFTY, HUNDRED, LESS = map(uid, range(1, 9))
COURIER, STORY, NOTHING = uid(101), uid(102), uid(103)


def example(version=8):
    """COURIER: +100 FTL, +50 guild, -100 FTL when it fails. STORY: +50 affinity and, to a rival, -50. NOTHING: no reputation."""
    return datacore({
        LEGACY: [result(FTL, STANDING, HUNDRED), result(GUILD, GUILDS, FIFTY), result(FTL, STANDING, LESS, (0, 0, 1, 0, 0)),
                 result(FTL, AFFINITY, FIFTY), result(GUILD, STANDING, LESS), result(None, STANDING, FIFTY)],
        "ContractResult_Other": [{"missionResults": (1, 0, 0, 0, 0)}],
        "CareerContract": [
            {"id": COURIER, "debugName": "x", "contractResults": {"time": 1, "contractResults": [("ContractResult_Other", 0), (LEGACY, 1), (LEGACY, 0), (LEGACY, 2), None]}},
            {"id": NOTHING, "debugName": "y", "contractResults": {"time": 1, "contractResults": [("ContractResult_Other", 0), (LEGACY, 5)]}}],
        "Contract": [{"id": STORY, "hidden": 1, "contractResults": {"time": 0, "contractResults": [(LEGACY, 3), (LEGACY, 4)]}}],
        "FactionReputation": [{"name": "a", "displayName": "@FTL_Name"}, {"name": "b", "displayName": "@Unknown_Name"}],
        "SReputationScopeParams": [{"scopeName": "FactionReputationScope"}, {"scopeName": "Guild"}, {"scopeName": "Affinity"}],
        "SReputationRewardAmount": [{"editorName": "m", "reputationAmount": 50}, {"editorName": "l", "reputationAmount": 100},
                                    {"editorName": "n", "reputationAmount": -50}],
    }, [("FactionReputation.FactionReputation_Lawful_FTL", FTL, "FactionReputation", 0),
        ("FactionReputation.FactionReputation_Guild_BigMovers", GUILD, "FactionReputation", 1),
        ("SReputationScopeParams.FactionReputationScope", STANDING, "SReputationScopeParams", 0),
        ("SReputationScopeParams.ReputationScope_Guild", GUILDS, "SReputationScopeParams", 1),
        ("SReputationScopeParams.ReputationScope_Affinity", AFFINITY, "SReputationScopeParams", 2),
        ("SReputationRewardAmount.M", FIFTY, "SReputationRewardAmount", 0), ("SReputationRewardAmount.L", HUNDRED, "SReputationRewardAmount", 1),
        ("SReputationRewardAmount.N", LESS, "SReputationRewardAmount", 2)], version)
