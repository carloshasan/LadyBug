"""Bitmap.py
Atari build extensions

Ownership: Pack a single indexed image into contiguous rows.
Dependencies: Pixel packing and ca65 resource placement.
"""

from dataclasses import dataclass

from .Assembly import resource
from .Pixels import indexed_sheet, pack_mask, pack_pixels, pixel_metrics


@dataclass(frozen=True)
class Bitmap:
    """Pack one indexed PNG as whole rows, most significant pixels first."""

    bits: int = 2
    size: tuple[int, int] | None = None

    def __call__(self, source, name):
        if self.bits not in (1, 2):
            raise ValueError("Expected one or two bits per pixel")
        sheet = indexed_sheet(source, (1 << self.bits) - 1)
        if self.size is not None and sheet.size != self.size:
            raise ValueError(f"{source}: expected {self.size[0]}×{self.size[1]} bitmap")
        if sheet.width * self.bits % 8:
            raise ValueError(f"{source}: bitmap rows must fill whole bytes")
        pixels = sheet.tobytes()
        data = pack_pixels(pixels) if self.bits == 2 else pack_mask(pixels)
        lines = pixel_metrics(name, sheet.width, sheet.height, self.bits, len(data))
        return resource(name, lines, f"{name}__PIXELS", data)
