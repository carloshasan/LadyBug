"""SpriteSheet.py
Atari build extensions

Ownership: Encode fixed-size sprites in sheet order.
Dependencies: Pixel packing and ca65 resource placement.
"""

from dataclasses import dataclass

from .Assembly import resource
from .Pixels import pack_sheet, pixel_metrics


@dataclass(frozen=True)
class SpriteSheet:
    """Emit ca65 sheet metrics and tightly packed cells at the caller's address."""

    width: int
    height: int
    bits: int

    def __call__(self, source, name):
        # PMG color comes from the hardware register. Every nonzero index sets one bit.
        data, stride, columns, rows = pack_sheet(source, self.width, self.height, self.bits, mask_max_index=255)
        lines = pixel_metrics(name, self.width, self.height, self.bits, len(data))
        lines.extend(
            [
                f"{name}__COLUMNS = {columns}",
                f"{name}__ROWS = {rows}",
                f"{name}__SPRITE_BYTES = {stride}",
                f"{name}__COUNT = {columns * rows}",
            ]
        )
        return resource(name, lines, f"{name}__PIXELS", data)
