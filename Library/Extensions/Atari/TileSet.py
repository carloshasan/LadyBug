"""TileSet.py
Atari build extensions

Ownership: Encode fixed-size tiles in sheet order.
Dependencies: Pixel packing and ca65 resource placement.
"""

from dataclasses import dataclass

from .Assembly import resource
from .Pixels import cell_bytes, pack_sheet, pixel_metrics


@dataclass(frozen=True)
class TileSet:
    """Pack the tile grid in row-major order, preserving blank and duplicate IDs."""

    width: int = 4
    height: int = 8
    bits: int = 2

    def tile_count(self, payload):
        return len(payload) // cell_bytes(self.width, self.height, self.bits)

    def __call__(self, source, name):
        data, stride, columns, rows = pack_sheet(source, self.width, self.height, self.bits)
        lines = pixel_metrics(name, self.width, self.height, self.bits, len(data))
        lines.extend([f"{name}__TILE_BYTES = {stride}", f"{name}__COUNT = {columns * rows}"])
        return resource(name, lines, f"{name}__PIXELS", data)
