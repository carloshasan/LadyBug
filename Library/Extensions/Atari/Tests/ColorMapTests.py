"""ColorMapTests.py
Atari build-extension tests

Ownership: Validate color IDs, hardware bytes and malformed map diagnostics.
Dependencies: Temporary JSON maps and the Atari color encoder.
"""

import json

from Library.Extensions.Atari import ColorMap
from Library.TestKit import TestCase


class ColorMapTests(TestCase):
    def encode(self, text):
        source = self.temporaryDirectory() / "Colors.json"
        source.write_text(text)
        return ColorMap()(source, "Ink")

    def testTablesFollowIDsRegardlessOfKeyOrder(self):
        colors = {"RED": {"id": 0, "pal": "36", "ntsc": "46"}, "BLUE": {"id": 1, "ntsc": "9c", "pal": "8C"}}
        result = self.encode(json.dumps(colors))
        assert self.encode(json.dumps(colors, sort_keys=True)) == result
        metadata, placement, binary = result
        assert metadata.splitlines() == ["Ink__COUNT = 2", "Ink__RED = 0", "Ink__BLUE = 1"]
        assert binary == bytes.fromhex("46 9c 36 8c")
        assert placement == 'Ink__NTSC:\n        .incbin "Ink.bin"\nInk__PAL = Ink__NTSC + Ink__COUNT\n'

    def testActiveIsAColorName(self):
        metadata, _, binary = self.encode('{"ACTIVE":{"id":0,"ntsc":"46","pal":"36"}}')
        assert metadata.splitlines() == ["Ink__COUNT = 1", "Ink__ACTIVE = 0"]
        assert binary == bytes.fromhex("46 36")

    def testRejectsReservedSymbols(self):
        for name in ("COUNT", "NTSC", "PAL"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "reserved color name"):
                self.encode('{"' + name + '":{"id":0,"ntsc":"00","pal":"00"}}')

    def testRejectsInvalidIDs(self):
        for invalid in (True, False, None, "1", 1.0, -1, 0, 2):
            colors = {"RED": {"id": 0, "ntsc": "46", "pal": "36"}, "BLUE": {"id": invalid, "ntsc": "9C", "pal": "8C"}}
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "ID"):
                self.encode(json.dumps(colors))
        with self.assertRaisesRegex(ValueError, "requires id"):
            self.encode('{"RED":{"ntsc":"46","pal":"36"}}')

    def testRejectsAmbiguousOrInvalidEntries(self):
        for text in (
            "{}",
            "[]",
            '{"RED": {}, "RED": {}}',
            '{"RED":{"id":0,"ntsc":"00","pal":"00","pal":"01"}}',
            '{"bad-name":{"id":0,"ntsc":"00","pal":"00"}}',
            '{"RED":{"id":0,"ntsc":"00"}}',
            '{"RED":{"id":0,"ntsc":"00","pal":36}}',
            '{"RED":{"id":0,"ntsc":"ZZ","pal":"00"}}',
            '{"RED":{"id":0,"ntsc":"100","pal":"00"}}',
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.encode(text)
