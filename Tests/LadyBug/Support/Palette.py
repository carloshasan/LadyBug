"""Palette.py
LadyBug test support

Approved palette references and linked color tables.

Ownership: Palette expectations and read-only fixtures.
Dependencies: Linked artifacts and the shared test fixture.
"""

from functools import cached_property

from Library.TestKit import ArtifactTestCase, MemoryImage
from Tests.LadyBug.Support.PlayerSprites import PlayerSpriteLayout

NTSC_PALETTE_SHA256 = "b6bc334a16e7a5ef315bae71e6e861cf2130485d1eb5531ad73649000d2d6ee6"
PAL_PALETTE_SHA256 = "1b4b7511237947f560fee0ee7d84ea4e34577a1ad911e37399b445ab3b5887a0"
NTSC_PMG_SHA256 = "42b413d4babc827024adc3cacdc76b3cecf88c2e5928034fafe6eea883386acb"
# Card and Board set PF0 to blue in their final row in both raster banks.
NTSC_SCENES_SHA256 = "bac9947680d44ffbffa01711cbc7a286ed32bb34f719fb8ef6739c81fe4d9867"


class PaletteTestCase(ArtifactTestCase):
    def setUp(self):
        super().setUp()
        self.names = self.artifacts.linkedLabels
        self.image = self.artifacts.readProgram()
        self.memory = MemoryImage(self.image, self.names)

    @cached_property
    def count(self):
        count = self.memory.symbol("GraphicsDriver__Color__COUNT")
        assert count > 0, "Empty color palette"
        return count

    @cached_property
    def ntsc(self):
        return self.memory.readBytes("ColorMap__NTSC", self.count)

    @cached_property
    def pal(self):
        return self.memory.readBytes("ColorMap__NTSC", self.count, index=self.count)

    @cached_property
    def sprites(self):
        return PlayerSpriteLayout(self.memory)

    @cached_property
    def imageColors(self):
        return self.memory.readBytes(self.sprites.color0, self.sprites.count * 2)
