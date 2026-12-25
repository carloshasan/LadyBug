"""BitmapFontTests.py
Atari build-extension tests

Ownership: Verify bitmap packing, sheet addressing, pixel shifts and input checks.
Dependencies: Synthetic indexed PNG sheets and Atari bitmap and font encoders.
"""

import json
import subprocess
from types import SimpleNamespace

from PIL import Image

from Library.BuildKit import Resource
from Library.BuildKit.Operations.Transformations import GenerateResources
from Library.Extensions.Atari import Bitmap, BitmapFont, TileMap, TileSet
from Library.TestKit import TestCase


class BitmapFontTests(TestCase):
    def sheet(self, size, pixels):
        source = self.temporaryDirectory() / "Font.png"
        image = Image.frombytes("P", size, bytes(pixels))
        image.putpalette([255, 255, 255, 0, 0, 0, 64, 64, 64, 128, 128, 128, 255, 0, 0])
        image.save(source)
        return source

    def testBitmapPacksCompleteRowsWithoutSceneEscapes(self):
        source = self.sheet((8, 2), [3, 3, 3, 2, 0, 1, 2, 3] + [0] * 8)
        metadata, placement, binary = Bitmap(bits=2, size=(8, 2))(source, "Logo")
        assert "Logo__ROW_BYTES = 2" in metadata
        assert placement == 'Logo__PIXELS:\n        .incbin "Logo.bin"\n'
        assert binary == bytes.fromhex("fe 1b 00 00")
        source = self.sheet((8, 1), [1, 0, 0, 0, 0, 0, 0, 1])
        assert Bitmap(bits=1)(source, "Font")[2] == bytes([0x81])

    def testBitmapMetadataAllowsDirectSlicing(self):
        packed = bytes(range(200))
        pixels = [(value >> shift) & 3 for value in packed for shift in (6, 4, 2, 0)]
        source = self.sheet((160, 5), pixels)
        metadata, _, binary = Bitmap()(source, "Banner")
        assert binary == packed
        assert len(metadata.splitlines()) == 5
        directory = source.parent
        (directory / "Banner.inc").write_text(metadata)
        (directory / "Banner.bin").write_bytes(binary)
        (directory / "check.s").write_text(
            '.include "Banner.inc"\n'
            '.incbin "Banner.bin", 4*Banner__ROW_BYTES+39, 1\n'
            '.incbin "Banner.bin", 2*Banner__ROW_BYTES+5, 3\n'
        )
        subprocess.run(["ca65", "check.s"], cwd=directory, check=True)
        subprocess.run(["ld65", "-t", "none", "check.o", "-o", "check.bin"], cwd=directory, check=True)
        assert (directory / "check.bin").read_bytes() == packed[-1:] + packed[85:88]

    def testBitmapRejectsWrongSizePartialRowsAndInvalidInk(self):
        source = self.sheet((4, 2), [2] * 8)
        with self.assertRaisesRegex(ValueError, "8×1"):
            Bitmap(size=(8, 1))(source, "Font")
        with self.assertRaisesRegex(ValueError, "palette indices"):
            Bitmap(bits=1)(source, "Font")
        with self.assertRaisesRegex(ValueError, "whole bytes"):
            Bitmap()(self.sheet((2, 2), [0] * 4), "Font")

    def testTileSetPreservesBlankAndDuplicateIdsAcrossRows(self):
        source = self.sheet((8, 16), [0, 1, 2, 3, 3, 2, 1, 0] * 8 + [0, 0, 0, 0, 0, 1, 2, 3] * 8)
        metadata, placement, binary = TileSet()(source, "Tiles")
        assert "Tiles__COUNT = 4" in metadata and "Tiles__TILE_BYTES = 8" in metadata
        assert "Tiles__PIXEL_BYTES = 32" in metadata
        assert placement == 'Tiles__PIXELS:\n        .incbin "Tiles.bin"\n'
        assert binary == b"".join(bytes([value]) * 8 for value in (0x1B, 0xE4, 0, 0x1B))

    def testTileSetChecksGeometryAndInk(self):
        source = self.sheet((4, 8), [4] * 32)
        with self.assertRaisesRegex(ValueError, "palette indices"):
            TileSet()(source, "Tiles")
        for width, height, bits in ((0, 8, 2), (4, 0, 2), (3, 8, 2), (4, 8, 4)):
            with self.assertRaises(ValueError):
                TileSet(width, height, bits)(source, "Tiles")

    def testOneBitTilesRequireBinaryIndices(self):
        tiles = TileSet(width=8, height=1, bits=1)
        source = self.sheet((8, 1), [1, 0, 0, 0, 0, 0, 0, 1])
        assert tiles(source, "Tiles")[2] == bytes([0x81])
        with self.assertRaisesRegex(ValueError, "palette indices"):
            tiles(self.sheet((8, 1), [2] * 8), "Tiles")

    def testTileMapPreservesScreenBytesAndExcludesPf3FromMaximum(self):
        source = self.temporaryDirectory() / "level-2.json"
        source.write_text(json.dumps({"tileSet": "Tiles.png", "columns": 2, "rows": 2, "tiles": [[0, 129], [7, 130]]}))
        metadata, placement, binary = TileMap()(source, "Level")
        assert metadata.splitlines() == [
            "Level__COLUMNS = 2",
            "Level__ROWS = 2",
            "Level__ROW_BYTES = 2",
            "Level__MAP_BYTES = 4",
            "Level__MAX_TILE_INDEX = 7",
        ]
        assert placement == 'Level__MAP:\n        .incbin "Level.bin"\n'
        assert binary == bytes([0, 129, 7, 130])
        source.write_text(json.dumps({"tileSet": "Tiles.png", "columns": 1, "rows": 1, "tiles": [[255]]}))
        assert "Level__MAX_TILE_INDEX = 127" in TileMap()(source, "Level")[0]

    def testTileMapRejectsEmptyRaggedOrInvalidData(self):
        source = self.temporaryDirectory() / "Level.json"
        for grid in ([], [[]], [1], [[0], [1, 2]], [[0], None], [[-1]], [[256]], [[True]], [[1.5]]):
            source.write_text(json.dumps({"tileSet": "Tiles.png", "columns": 1, "rows": len(grid) or 1, "tiles": grid}))
            with self.subTest(grid=grid), self.assertRaises(ValueError):
                TileMap()(source, "Level")

    def testTileMapRequiresDeclaredDimensions(self):
        source = self.temporaryDirectory() / "Level.json"
        document = {"tileSet": "Tiles.png", "columns": 1, "rows": 1, "tiles": [[0]]}
        for field in ("columns", "rows"):
            incomplete = document.copy()
            del incomplete[field]
            source.write_text(json.dumps(incomplete))
            with self.assertRaisesRegex(ValueError, field):
                TileMap()(source, "Level")
            for value in (0, -1, True, 1.0, "1", None):
                source.write_text(json.dumps(document | {field: value}))
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "positive integer"):
                    TileMap()(source, "Level")
        for field, message in (("columns", "2 cells"), ("rows", "2 tile rows")):
            source.write_text(json.dumps(document | {field: 2}))
            with self.assertRaisesRegex(ValueError, message):
                TileMap()(source, "Level")

    def testTileMapRequiresRelativeTileSet(self):
        source = self.temporaryDirectory() / "Level.json"
        for document in ([[0]], {}, {"tiles": [[0]]}, {"tileSet": "Tiles.png"}):
            source.write_text(json.dumps(document))
            with self.subTest(document=document), self.assertRaisesRegex(
                ValueError, "tileSet, columns, rows and tiles"
            ):
                TileMap()(source, "Level")
        for path in ("", 1, None, "/Tiles.png"):
            source.write_text(json.dumps({"tileSet": path, "columns": 1, "rows": 1, "tiles": [[0]]}))
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "relative tileSet"):
                TileMap()(source, "Level")

    def testMapsShareOneDeclaredTileSetInEitherOrder(self):
        source = self.sheet((16, 8), [0] * 128)
        maps = source.parent / "maps"
        maps.mkdir()
        first = Resource(maps / "First.json", TileMap())
        second = Resource(maps / "Second.json", TileMap())
        tiles = Resource(source, TileSet(width=8), name="Tiles")
        for item, code in ((first, 0), (second, 129)):
            item.source.write_text(json.dumps({"tileSet": "../Font.png", "columns": 1, "rows": 1, "tiles": [[code]]}))

        output = source.parent / "out"
        stage = GenerateResources()
        context = SimpleNamespace(directory=output)

        def generate(*resources):
            inputs = stage.Inputs(resources)
            stage.validate(inputs, context)
            return stage.transform(inputs, context).files

        for order in ((first, second, tiles), (tiles, first, second)):
            assert len(generate(*order)) == 6
            assert (output / "Second.bin").read_bytes() == bytes([129])
        (output / "game.s").write_text('.include "First.inc"\n.include "Second.inc"\n.include "Tiles.inc"\n')
        subprocess.run(["ca65", "game.s"], cwd=output, check=True)
        with self.assertRaisesRegex(ValueError, "No resource declared"):
            generate(first)
        with self.assertRaisesRegex(ValueError, "Ambiguous resource"):
            generate(first, tiles, Resource(source, TileSet()))
        with self.assertRaisesRegex(ValueError, "TileSet encoder"):
            generate(first, Resource(source, Bitmap()))
        second.source.write_text(json.dumps({"tileSet": "../Font.png", "columns": 2, "rows": 1, "tiles": [[0, 130]]}))
        with self.assertRaisesRegex(ValueError, r"Second.json.*tiles\[0\]\[1\].*tile 2.*contains 2 tiles"):
            generate(first, tiles, second)
        assert (output / "Second.bin").read_bytes() == bytes([129])

    def testInkAtBothEdgesUsesBothBytesAtAllFourAlignments(self):
        source = self.sheet((5, 1), [1, 0, 0, 0, 1])
        _, placement, binary = BitmapFont(5, 1, "A")(source, "Font")
        assert binary == bytes.fromhex("c0 c0 30 30 0c 0c 03 03 00 02 04 06 ff 3f 0f 03 c0 f0 fc ff")
        assert placement.count(".incbin") == 1
        assert placement.startswith('Font__PIXELS:\n        .incbin "Font.bin"\n')
        assert "Font__GLYPH_SHIFT = Font__PIXELS + 8" in placement
        assert "Font__GLYPH_MASK_FIRST = Font__PIXELS + 12" in placement
        assert "Font__GLYPH_MASK_SECOND = Font__PIXELS + 16" in placement

    def testCharacterOrderGapsAndAliases(self):
        source = self.sheet((4, 1), [1, 1, 0, 1])
        metadata, placement, binary = BitmapFont(2, 1, "CA", {"D": "A"})(source, "Font")
        assert "Font__FIRST = 65" in metadata and "Font__LAST = 68" in metadata
        assert "Font__GLYPH_BYTES = 8" in metadata and len(binary) == 28
        pointers = "Font__PIXELS+8, 0, Font__PIXELS+0, Font__PIXELS+8"
        assert f".lobytes {pointers}" in placement
        assert f".hibytes {pointers}" in placement

    def testRejectsInvalidCharacterMaps(self):
        for characters, aliases in (("", {}), ("AA", {}), ("Ā", {}), ("A", {"A": "A"}), ("A", {"B": "C"})):
            with self.assertRaises(ValueError):
                BitmapFont(2, 1, characters, aliases)
        with self.assertRaisesRegex(ValueError, "2 complete"):
            BitmapFont(2, 1, "AB")(self.sheet((2, 1), [0, 1]), "Font")

    def testGlyphOrderIsIndependentOfSheetLayout(self):
        font = BitmapFont(2, 2, "AB")
        horizontal = font(self.sheet((4, 2), [1, 0, 1, 1, 0, 1, 0, 0]), "Font")
        vertical = font(self.sheet((2, 4), [1, 0, 0, 1, 1, 1, 0, 0]), "Font")
        assert vertical == horizontal
        assert horizontal[2].startswith(bytes.fromhex("c0 00 30 00"))

    def testRejectsPartialCellsWrongCountAndInvalidInk(self):
        with self.assertRaisesRegex(ValueError, "Font.png"):
            TileSet()(self.sheet((4, 7), [0] * 28), "Font")
        font = BitmapFont(2, 1, "A")
        for size, pixels in (((3, 1), [0] * 3), ((2, 1), [0, 2])):
            with self.assertRaisesRegex(ValueError, "Font.png"):
                font(self.sheet(size, pixels), "Font")

    def testRejectsRgbAndTransparency(self):
        source = self.temporaryDirectory() / "Font.png"
        for mode in ("RGB", "P"):
            Image.new(mode, (4, 8)).save(source, transparency=0 if mode == "P" else None)
            with self.assertRaisesRegex(ValueError, "opaque indexed PNG"):
                TileSet()(source, "Font")

    def testRejectsInvalidGlyphSettings(self):
        for settings in ((6, 1), (0, 1), (1, 0), (1, 43)):
            with self.assertRaises(ValueError):
                BitmapFont(*settings, characters="A")
