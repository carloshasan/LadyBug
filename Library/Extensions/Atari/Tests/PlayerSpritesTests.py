"""PlayerSpritesTests.py
Atari build-extension tests

Ownership: Verify sprite bank packing, pointer offsets and manifest validation.
Dependencies: Synthetic player sprites and the Atari encoder.
"""

import json

from PIL import Image

from Library.Extensions.Atari import PlayerSprites
from Library.TestKit import TestCase


class PlayerSpritesTests(TestCase):
    def setUp(self):
        self.source = self.temporaryDirectory() / "Actors.json"
        self.sheet = self.source.parent / "art" / "actors.png"
        self.sheet.parent.mkdir()
        image = Image.new("P", (16, 4))
        image.putpalette([0, 0, 0, 255, 255, 255])
        image.putpixel((0, 0), 1)
        image.putpixel((15, 3), 1)
        image.save(self.sheet)
        self.colorMap = self.source.parent / "ColorMap.json"
        self.colors = {
            key: {"id": index, "ntsc": "00", "pal": "00"} for index, key in enumerate(("BLACK", "RED", "BLUE"))
        }
        self.colorMap.write_text(json.dumps(self.colors))
        self.manifest = {
            "bitmaps": "art/actors.png",
            "width": 8,
            "height": 2,
            "colorMap": "ColorMap.json",
            "sprites": {
                "first": {"height": 2, "planes": [{"cell": 0, "color": "RED"}]},
                "second": {
                    "height": 1,
                    "planes": [{"cell": 0, "color": "BLUE"}, {"cell": 3, "color": "RED"}],
                    "sideBySide": True,
                    "blend": True,
                },
            },
        }

    def encode(self, **overrides):
        self.source.write_text(json.dumps({**self.manifest, **overrides}))
        return PlayerSprites()(self.source, "Actors")

    def testTwoPlanesAndSharedCells(self):
        metadata, placement, binary = self.encode()
        assert PlayerSprites().dependencies(self.source) == (self.sheet.resolve(), self.colorMap.resolve())
        assert "Actors__BITMAP_COUNT = 4" in metadata and "Actors__COUNT = 2" in metadata
        assert "__CELL" not in metadata + placement
        assert binary == bytes([2, 1, 1, 2, 0, 1, 1, 2, 0, 6, 128, 0, 0, 0, 0, 0, 0, 1])
        assert placement.count(".incbin") == 1
        assert placement.startswith('Actors__DATA:\n        .incbin "Actors.bin"\n')
        assert "Actors__PIXELS = Actors__DATA + 10" in placement
        for op in (".lobytes", ".hibytes"):
            assert f"{op} Actors__PIXELS+0, Actors__PIXELS+0" in placement
            assert f"{op} 0, Actors__PIXELS+6" in placement

    def testColorKeyOrderDoesNotChangeSprites(self):
        original = self.encode()
        self.colorMap.write_text(json.dumps(self.colors, sort_keys=True))
        assert self.encode() == original

    def testReassignedColorIDsChangeOnlyColorIndices(self):
        original = self.encode()[2]
        self.colors["RED"]["id"], self.colors["BLUE"]["id"] = 2, 1
        self.colorMap.write_text(json.dumps(self.colors))
        assert self.encode()[2] == original[:2] + bytes([2, 1, 0, 2]) + original[6:]

    def testRejectsInvalidSprites(self):
        plane = {"cell": 0, "color": "RED"}
        for invalid in (
            {"height": 0},
            {"height": True},
            {"height": 3},
            {"planes": []},
            {"planes": [plane] * 3},
            {"planes": [{"cell": -1, "color": "RED"}]},
            {"planes": [{"cell": 4, "color": "RED"}]},
            {"planes": [{"cell": 0, "color": "UNKNOWN"}]},
            {"planes": [{"color": "RED"}]},
            {"free": 1},
            {"blned": True},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.encode(sprites={"pose": {"height": 2, "planes": [plane], **invalid}})

    def testRejectsInvalidManifest(self):
        for invalid in (
            {"width": 4},
            {"height": 3},
            {"colorMap": ["RED", "RED"]},
            {"bitmaps": str(self.sheet)},
            {"sprites": {}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.encode(**invalid)
        self.source.write_text('{"sprites": {}, "sprites": {}}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            PlayerSprites()(self.source, "Actors")
