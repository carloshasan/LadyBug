"""PlayerSprites.py
LadyBug test support

Ownership: Locate packed player sprite fields from linked data and pointer labels.
Dependencies: The five byte arrays preceding the bitmap cells in PlayerSprites.bin.
"""


class PlayerSpriteLayout:
    def __init__(self, memory):
        # Each sprite contributes one byte to each pointer table.
        low, high = memory.bounds("PlayerSprites__LOW0", "PlayerSprites__HIGH0")
        _, nextLow = memory.bounds("PlayerSprites__HIGH0", "PlayerSprites__LOW1")
        self.count = high - low
        if nextLow - high != self.count:
            raise ValueError("PMG pointer tables must have equal sizes")

        self.height = memory.symbol("PlayerSprites__DATA")
        self.color0 = self.height + self.count
        self.color1 = self.color0 + self.count
        self.planes = self.color1 + self.count
        self.flags = self.planes + self.count
        self.pixels = self.flags + self.count
        if self.pixels >= low:
            raise ValueError("PMG descriptors leave no space for bitmap cells")
