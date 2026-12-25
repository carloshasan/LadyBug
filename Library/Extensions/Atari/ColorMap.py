"""ColorMap.py
Atari build extensions

Ownership: Validate named Atari colors and pack matching NTSC and PAL tables.
Dependencies: Named JSON colors with explicit IDs and two-digit hexadecimal values.
"""

import json
import re
from dataclasses import dataclass

from .Assembly import resource


def _unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"Duplicate color map key {key!r}")
        fields[key] = value
    return fields


def read_color_map(source):
    colors = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
    if not isinstance(colors, dict) or not 1 <= len(colors) <= 256:
        raise ValueError(f"{source}: expected 1–256 named colors")
    ids = set()
    for key, entry in colors.items():
        if key in {"COUNT", "NTSC", "PAL"}:
            raise ValueError(f"{source}: reserved color name {key!r}")
        if not re.fullmatch(r"[A-Z][A-Z_0-9]*", key):
            raise ValueError(f"{source}: invalid color name {key!r}")
        if not isinstance(entry, dict) or entry.keys() != {"id", "ntsc", "pal"}:
            raise ValueError(f"{source}: {key} requires id, ntsc and pal")
        index = entry["id"]
        if type(index) is not int or not 0 <= index < len(colors):
            raise ValueError(f"{source}: {key} requires an integer ID in 0–{len(colors) - 1}")
        if index in ids:
            raise ValueError(f"{source}: duplicate color ID {index} for {key}")
        ids.add(index)
        for standard in ("ntsc", "pal"):
            value = entry[standard]
            if not isinstance(value, str) or not re.fullmatch(r"[0-9A-Fa-f]{2}", value):
                raise ValueError(f"{source}: {key}.{standard} requires two hexadecimal digits")
    return colors


@dataclass(frozen=True)
class ColorMap:
    def __call__(self, source, name):
        colors = sorted(read_color_map(source).items(), key=lambda item: item[1]["id"])
        metadata = [f"{name}__COUNT = {len(colors)}"]
        metadata.extend(f"{name}__{key} = {entry['id']}" for key, entry in colors)
        data = bytes(int(entry[standard], 16) for standard in ("ntsc", "pal") for _, entry in colors)
        return resource(name, metadata, f"{name}__NTSC", data, [f"{name}__PAL = {name}__NTSC + {name}__COUNT"])
