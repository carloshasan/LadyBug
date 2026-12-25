"""PaletteAssetsTests.py
LadyBug unit tests

Validate frozen palette/image references without invoking runtime color code.

Ownership: Named contract scenarios, each with fresh state.
Dependencies: Linked artifacts and shared test support.
"""

from hashlib import sha256

from Tests.LadyBug.Support.Palette import NTSC_PALETTE_SHA256, NTSC_PMG_SHA256, PAL_PALETTE_SHA256, PaletteTestCase


class PaletteAssetsTests(PaletteTestCase):
    def testApprovedPaletteReferences(self):
        # The original shared colors stay frozen. Dedicated indices may share hardware values.
        assert sha256(self.ntsc[:17]).hexdigest() == NTSC_PALETTE_SHA256
        assert sha256(self.pal[:17]).hexdigest() == PAL_PALETTE_SHA256
        assert len(set(self.ntsc[:17])) == 17
        assert self.ntsc[17:] == bytes.fromhex("76 46 CC 48 28 2A 98 BC")
        assert self.pal[17:] == bytes.fromhex("66 36 AC 38 E8 EA 88 AC")
        assert self.memory.readBytes("InsectsView__OVERLAY", 8) == bytes(range(17, self.count))

    def testPlayerImageColorReferences(self):
        assert all(index < self.count for index in self.imageColors)
        pmg = bytes(self.ntsc[index] for index in self.imageColors)
        assert sha256(pmg).hexdigest() == NTSC_PMG_SHA256
        self.evidence = dict(pmg_values=len(pmg))
