"""DecalSheet.py
Atari build extensions

Ownership: Pack shared ANTIC decal halves and emit their address tables.
Dependencies: Indexed cells, pixel packing and ca65 resource placement.
"""

from dataclasses import dataclass

from .Assembly import address_tables, resource
from .Pixels import cells, pack_pixels


@dataclass(frozen=True)
class DecalSheet:
    """Each 4×8 cell is an independently addressable decal half with a PF3 flag."""

    def __call__(self, source, name):
        rows = 8
        output = [
            f"{name}__WIDTH = 4", f"{name}__HEIGHT = {rows}",
            f"{name}__ROW_BYTES = 1", f"{name}__BITS_PER_PIXEL = 2",
            f"{name}__PF3_OFFSET = {rows}", f"{name}__RECORD_BYTES = {rows + 1}",
        ]
        base = f"{name}__PIXELS"
        offsets = {}
        addresses = []
        for index, pixels in enumerate(cells(source, 4, rows, 4)):
            if 3 in pixels and 4 in pixels:
                raise ValueError(f"{source}: decal half {index} mixes PF2 and PF3")
            recipe = pack_pixels(pixels.replace(b"\x04", b"\x03")) + bytes([4 in pixels])
            offset = offsets.setdefault(recipe, len(offsets) * len(recipe))
            addresses.append(f"{base}+{offset}")
        output.append(f"{name}__COUNT = {len(addresses)}")
        tables = address_tables(addresses, f"{name}__HALF_LOW", f"{name}__HALF_HIGH")
        return resource(name, output, base, b"".join(offsets), tables)
