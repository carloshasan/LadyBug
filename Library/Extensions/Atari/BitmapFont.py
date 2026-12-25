"""BitmapFont.py
Atari build extensions

Ownership: Pack shifted glyphs, masks and character pointers.
Dependencies: Indexed cells and ca65 resource placement.
"""

from dataclasses import dataclass, field

from .Assembly import address_tables, resource
from .Pixels import cells


@dataclass(frozen=True)
class BitmapFont:
    """Emit a ca65 font with four horizontal shifts and split character pointers."""

    width: int
    height: int
    characters: str
    aliases: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        # Two bytes hold eight pixels, including room to shift right by three.
        if not 1 <= self.width <= 5 or self.height < 1 or 3 * self.height * 2 > 255:
            raise ValueError("Glyphs require a width of 1–5 pixels and byte-sized shift offsets")
        if not self.characters or len(set(self.characters)) != len(self.characters):
            raise ValueError("Expected a nonempty string of unique characters")
        for alias, target in self.aliases.items():
            if len(alias) != 1 or alias in self.characters or len(target) != 1 or target not in self.characters:
                raise ValueError("Each alias must map an unused character to a sheet character")
        if any(ord(c) > 255 for c in self.characters + "".join(self.aliases)):
            raise ValueError("Character codes must fit in one byte")

    def __call__(self, source, name):
        base = f"{name}__PIXELS"
        data = bytearray()
        addresses = {}
        sheet = cells(source, self.width, self.height, 1, len(self.characters))
        for pixels, character in zip(sheet, self.characters):
            addresses[character] = f"{base}+{len(data)}"
            glyph = []
            for offset in range(0, len(pixels), self.width):
                # Expand ink to 11 and left-align each row in two bytes.
                value = 0
                for pixel in pixels[offset : offset + self.width]:
                    value = (value << 2) | (pixel * 3)
                glyph.append(value << (16 - 2 * self.width))
            for shift in range(0, 8, 2):
                for value in glyph:
                    data.extend((value >> shift).to_bytes(2, "big"))

        # Cover the whole glyph rectangle, including blank pixels.
        mask = 0xFFFF << (16 - self.width * 2) & 0xFFFF
        tables = []
        for suffix, values in (
            ("SHIFT", (shift * self.height * 2 for shift in range(4))),
            ("MASK_FIRST", (mask >> (8 + shift) for shift in range(0, 8, 2))),
            ("MASK_SECOND", ((mask >> shift) & 255 for shift in range(0, 8, 2))),
        ):
            tables.append(f"{name}__GLYPH_{suffix} = {base} + {len(data)}")
            data.extend(values)

        for alias, target in self.aliases.items():
            addresses[alias] = addresses[target]
        first, last = ord(min(addresses)), ord(max(addresses))
        lines = [
            f"{name}__FIRST = {first}", f"{name}__LAST = {last}",
            f"{name}__WIDTH = {self.width}", f"{name}__HEIGHT = {self.height}", f"{name}__ROW_BYTES = 2",
            f"{name}__COUNT = {len(self.characters)}", f"{name}__SHIFT_COUNT = 4",
            f"{name}__GLYPH_BYTES = {self.height * 2 * 4}",
        ]

        pointers = [addresses.get(chr(code), "0") for code in range(first, last + 1)]
        tables.extend(address_tables(pointers, f"{name}__LOW", f"{name}__HIGH"))
        return resource(name, lines, base, data, tables)
