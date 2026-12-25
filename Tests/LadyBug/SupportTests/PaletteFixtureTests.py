"""PaletteFixtureTests.py
LadyBug unit tests

Verify that palette fixtures read only the data a test requests.

Ownership: Game-specific palette fixture isolation.
Dependencies: Mocked artifact inputs; no game image or CPU execution.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from Library.TestKit import Artifacts, SymbolTable
from Tests.LadyBug.Support.Palette import PaletteTestCase


class PaletteFixtureTests(unittest.TestCase):
    def testRawImageSetupDoesNotRequirePaletteOrPmgTables(self):
        fixture = self._fixture({})
        assert fixture.image == b"\x46\x0e\xea\x0e"
        with self.assertRaises(KeyError):
            _ = fixture.ntsc

    def testPaletteAccessDoesNotRequirePmgTables(self):
        fixture = self._fixture({"GraphicsDriver__Color__COUNT": 2, "ColorMap__NTSC": 0})
        assert fixture.ntsc == b"\x46\x0e"
        assert fixture.pal == b"\xea\x0e"
        with self.assertRaises(KeyError):
            _ = fixture.imageColors

    def testPaletteReadsRejectTruncatedSpans(self):
        for field in ("ntsc", "pal"):
            names = {"GraphicsDriver__Color__COUNT": 2, "ColorMap__NTSC": 0}
            names["ColorMap__NTSC"] = 3 if field == "ntsc" else 1
            fixture = self._fixture(names)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "outside image"):
                getattr(fixture, field)

    def testPmgPlaneBoundsAndContents(self):
        def sprites(low, high, nextLow):
            return self._fixture(
                {
                    "PlayerSprites__DATA": 1,
                    "PlayerSprites__LOW0": low,
                    "PlayerSprites__HIGH0": high,
                    "PlayerSprites__LOW1": nextLow,
                },
                image=b"\x00\x10\x0c\x46\x0e\xea\x0e" + bytes(10),
            )

        fixture = sprites(12, 14, 16)
        assert fixture.sprites.count == 2
        assert fixture.imageColors == b"\x46\x0e\xea\x0e"

        for bounds in ((12, 14, 17), (14, 12, 16), (12, 12, 16), (12, 14, 18), (11, 13, 15)):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                _ = sprites(*bounds).imageColors

    def _fixture(self, names, image=b"\x46\x0e\xea\x0e"):
        artifacts = SimpleNamespace(
            directory=Path("unused"), linkedLabels=SymbolTable(names), readProgram=lambda: image
        )
        fixture = PaletteTestCase()
        fixture.options = SimpleNamespace(artifacts=Path("unused"))
        with patch.object(Artifacts, "load", return_value=artifacts):
            fixture.setUp()
        return fixture
