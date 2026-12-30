"""The game's binary XML (CryXmlB) as an ElementTree. Layout as documented by StarBreaker (MIT)."""
from __future__ import annotations

import struct
import xml.etree.ElementTree as ET

MAGIC = b"CryXmlB\0"


def parse(data: bytes) -> ET.Element:
    """The root element. ValueError when the data is not whole."""
    if not data.startswith(MAGIC):
        try:
            return ET.fromstring(data)
        except ET.ParseError as e:
            raise ValueError(str(e)) from e
    try:
        _, nodes_at, nodes, attrs_at, attrs, _, _, text_at, text = struct.unpack_from("<9I", data, len(MAGIC))
        if not nodes or nodes_at + nodes * 28 > len(data) or attrs_at + attrs * 8 > len(data) or text_at + text > len(data):
            raise ValueError("binary XML is cut")
        strings: dict[int, str] = {}

        def string(at: int) -> str:
            if at not in strings:
                stop = data.index(b"\0", text_at + at, text_at + text)
                strings[at] = data[text_at + at:stop].decode("utf-8", "replace")
            return strings[at]

        pairs = list(struct.iter_unpack("<II", data[attrs_at:attrs_at + attrs * 8]))
        made: list[ET.Element] = []
        for i, (tag, _, n, _, parent, first, _, _) in enumerate(struct.iter_unpack("<IIHHiiii", data[nodes_at:nodes_at + nodes * 28])):
            attributes = {string(k): string(v) for k, v in pairs[first:first + n]} if n else {}
            if i == 0:
                made.append(ET.Element(string(tag), attributes))
            elif 0 <= parent < i:       # a parent always comes before its children
                made.append(ET.SubElement(made[parent], string(tag), attributes))
            else:
                raise ValueError("binary XML: a node without its parent")
        return made[0]
    except struct.error as e:
        raise ValueError("binary XML is cut") from e
