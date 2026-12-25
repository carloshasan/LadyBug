"""SpriteSheetTests.py
Atari build-extension tests

Ownership: Verify row-major cell IDs, bit packing and independent decal colors.
Dependencies: Synthetic indexed PNGs and the Atari sprite encoders.
"""

import subprocess

from PIL import Image

from Library.Extensions.Atari import DecalSheet, SpriteSheet
from Library.TestKit import TestCase


class SpriteSheetTests(TestCase):
    def sheet(self, width, pixels):
        source = self.temporaryDirectory() / "Sprites.png"
        image = Image.frombytes("P", (width, len(pixels) // width), bytes(pixels))
        image.putpalette([0, 0, 0] * 5)
        image.save(source)
        return source

    def testCellsRunLeftToRightThenDownIncludingBlanks(self):
        pixels = []
        for a, b, c in ((0, 1, 2), (3, 2, 1)):
            pixels.extend(([a] * 8 + [b] * 8 + [c] * 8) * 8)
        metadata, placement, binary = SpriteSheet(width=8, height=8, bits=2)(self.sheet(24, pixels), "Sprites")
        directory = self.temporaryDirectory()
        (directory / "Sprites.inc").write_text(metadata + placement)
        (directory / "Sprites.bin").write_bytes(binary)
        program = directory / "check.s"
        program.write_text("""\
.segment "CODE"
.include "Sprites.inc"
.assert Sprites__WIDTH = 8 .and Sprites__HEIGHT = 8, error
.assert Sprites__BITS_PER_PIXEL = 2 .and Sprites__ROW_BYTES = 2, error
.assert Sprites__COLUMNS = 3 .and Sprites__ROWS = 2, error
.assert Sprites__SPRITE_BYTES = 16 .and Sprites__COUNT = 6, error
.assert Sprites__PIXEL_BYTES = 96, error
.assert *-Sprites__PIXELS = Sprites__PIXEL_BYTES, error
.word Sprites__PIXELS + 3*Sprites__SPRITE_BYTES
""")
        subprocess.run(["ca65", "check.s"], cwd=directory, check=True)
        subprocess.run(["ld65", "-t", "none", "-S", "0x2000", "check.o", "-o", "check.bin"], cwd=directory, check=True)
        expected = b"".join(bytes([value]) * 16 for value in (0, 85, 170, 255, 170, 85))
        assert (directory / "check.bin").read_bytes() == expected + (0x2030).to_bytes(2, "little")

    def testPlayerInkUsesOneBitPerPixel(self):
        source = self.sheet(8, [1, 0, 0, 0, 0, 0, 0, 4] + [0] * 8)
        metadata, placement, binary = SpriteSheet(width=8, height=2, bits=1)(source, "Sprites")
        assert "Sprites__SPRITE_BYTES = 2" in metadata
        assert placement == 'Sprites__PIXELS:\n        .incbin "Sprites.bin"\n'
        assert binary == bytes([0x81, 0])

    def testDecalPointersShareMatchingHalvesAndPreservePF3(self):
        source = self.sheet(12, ([3] * 4 + [4] * 4 + [3] * 4) * 8)
        metadata, placement, binary = DecalSheet()(source, "Sprites")
        assert binary == bytes([255] * 8 + [0] + [255] * 8 + [1])
        assert placement.count(".incbin") == 1
        assert placement.startswith('Sprites__PIXELS:\n        .incbin "Sprites.bin"\n')
        assert "Sprites__HALF_0" not in placement
        assert "Sprites__RECORD_BYTES = 9" in metadata and "Sprites__PF3_OFFSET = 8" in metadata
        assert "Sprites__HEIGHT = 8" in metadata and "Sprites__COUNT = 3" in metadata
        assert (
            "Sprites__HALF_LOW:\n        .lobytes Sprites__PIXELS+0, Sprites__PIXELS+9, Sprites__PIXELS+0" in placement
        )
        assert (
            "Sprites__HALF_HIGH:\n        .hibytes Sprites__PIXELS+0, Sprites__PIXELS+9, Sprites__PIXELS+0" in placement
        )

    def testDecalCannotMixPF2AndPF3InOneHalf(self):
        source = self.sheet(8, [3, 4, 0, 0, 0, 0, 0, 0] * 8)
        with self.assertRaisesRegex(ValueError, "half 0"):
            DecalSheet()(source, "Sprites")

    def testRejectsPartialBytesAndCells(self):
        source = self.sheet(8, [0] * 64)
        for width, height, bits in ((7, 8, 1), (8, 3, 2), (8, 8, 4)):
            with self.assertRaises(ValueError):
                SpriteSheet(width, height, bits)(source, "Sprites")
