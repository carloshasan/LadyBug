"""PlayerSprites.py
Atari build extensions

Ownership: Pack player descriptors and bitmap cells with relocatable plane pointers.
Dependencies: A JSON manifest with relative PNG and color map paths.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from .Assembly import address_tables, resource
from .ColorMap import read_color_map
from .Pixels import cells, pack_mask


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate player sprite name or field {key!r}")
        result[key] = value
    return result


def _manifest(source):
    values = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
    fields = {"bitmaps", "width", "height", "colorMap", "sprites"}
    if not isinstance(values, dict) or values.keys() != fields:
        raise ValueError(f"{source}: expected bitmaps, width, height, colorMap and sprites")
    for key in ("bitmaps", "colorMap"):
        path = values[key]
        if not isinstance(path, str) or not path or Path(path).is_absolute():
            raise ValueError(f"{source}: expected a relative {key} path")
        values[key] = (source.parent / path).resolve()
    return values


@dataclass(frozen=True)
class PlayerSprites:
    """One or two hardware players per sprite, ordered by JSON entry."""

    def dependencies(self, source):
        manifest = _manifest(source)
        return manifest["bitmaps"], manifest["colorMap"]

    def __call__(self, source, name):
        manifest = _manifest(source)
        width, height = manifest["width"], manifest["height"]
        if type(width) is not int or width != 8 or type(height) is not int or not 1 <= height <= 255:
            raise ValueError(f"{source}: expected 8-pixel player cells with height 1–255")
        colors = read_color_map(manifest["colorMap"])
        sprites = manifest["sprites"]
        if not isinstance(sprites, dict) or not 1 <= len(sprites) <= 256:
            raise ValueError(f"{source}: expected 1–256 named player sprites")

        pixels = b"".join(pack_mask(cell) for cell in cells(manifest["bitmaps"], width, height, 255))
        stride = height  # One byte per PMG scanline.
        count = len(pixels) // stride
        options = {"free": 1, "sideBySide": 2, "blend": 4}
        fields = {field: bytearray() for field in ("HEIGHT", "COLOR0", "COLOR1", "PLANES", "FLAGS")}
        addresses = ([], [])
        for key, sprite in sprites.items():
            label = f"{source}: {key}"
            if not key or not isinstance(sprite, dict) or sprite.keys() - {"height", "planes", *options}:
                raise ValueError(f"{label}: invalid sprite definition")
            rows = sprite.get("height")
            if type(rows) is not int or not 1 <= rows <= height:
                raise ValueError(f"{label}: expected height 1–{height}")
            planes = sprite.get("planes")
            if not isinstance(planes, list) or len(planes) not in (1, 2):
                raise ValueError(f"{label}: expected one or two planes")
            if any(type(sprite.get(flag, False)) is not bool for flag in options):
                raise ValueError(f"{label}: sprite flags must be boolean")
            fields["HEIGHT"].append(rows)
            fields["PLANES"].append(len(planes))
            fields["FLAGS"].append(sum(bit for flag, bit in options.items() if sprite.get(flag)))
            for slot, pointers in enumerate(addresses):
                if slot >= len(planes):
                    fields[f"COLOR{slot}"].append(0)
                    pointers.append("0")
                    continue
                plane = planes[slot]
                if not isinstance(plane, dict) or plane.keys() != {"cell", "color"}:
                    raise ValueError(f"{label}: each plane needs a cell and color")
                cell, color = plane["cell"], plane["color"]
                if type(cell) is not int or not 0 <= cell < count:
                    raise ValueError(f"{label}: invalid cell {cell!r} for {count} bitmaps")
                if not isinstance(color, str) or color not in colors:
                    raise ValueError(f"{label}: unknown color {color!r}")
                fields[f"COLOR{slot}"].append(colors[color]["id"])
                pointers.append(f"{name}__PIXELS+{cell * stride}")

        metadata = [
            f"{name}__COUNT = {len(sprites)}",
            f"{name}__WIDTH = {width}",
            f"{name}__BITMAP_HEIGHT = {height}",
            f"{name}__BITMAP_BYTES = {stride}",
            f"{name}__BITMAP_COUNT = {count}",
            f"{name}__PIXEL_BYTES = {len(pixels)}",
            f"{name}__FREE = {options['free']}",
            f"{name}__SIDE_BY_SIDE = {options['sideBySide']}",
            f"{name}__BLEND = {options['blend']}",
        ]
        base = f"{name}__DATA"
        data = bytearray()
        tables = []
        fields["PIXELS"] = pixels
        for field, values in fields.items():
            tables.append(f"{name}__{field} = {base} + {len(data)}")
            data.extend(values)
        for slot, pointers in enumerate(addresses):
            tables.extend(address_tables(pointers, f"{name}__LOW{slot}", f"{name}__HIGH{slot}"))
        return resource(name, metadata, base, data, tables)
