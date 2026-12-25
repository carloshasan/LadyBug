"""SpriteArtworkTests.py
Lady Bug asset integration tests

Ownership: Verify linked sprite lookups against the indexed source pixels.
Dependencies: Resources/LadyBug/Sprites and the assembled image descriptors.
"""

import json
from pathlib import Path

from Library.Extensions import Atari
from Library.TestKit import MachineTestCase
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.PlayerSprites import PlayerSpriteLayout


class SpriteArtworkTests(MachineTestCase):
    SPRITES = Path(__file__).parents[3] / "Resources/LadyBug/Sprites"

    def addresses(self, machine, lowLabel, highLabel, count):
        low = machine.readBytes(lowLabel, count)
        high = machine.readBytes(highLabel, count)
        return [lo | hi << 8 for lo, hi in zip(low, high)]

    def testInsectFramesInImageOrder(self):
        machine = self.createMachine(LadyBugMachine)
        frames = Atari.cells(self.SPRITES / "SoftSprites.png", 8, 8, 3, 96)
        masks = Atari.cells(self.SPRITES / "SoftSpriteMasks.png", 8, 8, 1, 96)
        for image, (pixels, mask) in enumerate(zip(frames, masks, strict=True)):
            packed = machine.readBytes("SoftSpriteMasks__PIXELS", 8, index=image * 8)
            assert bytes((b >> shift) & 1 for b in packed for shift in reversed(range(8))) == mask, image
            assert any(mask) and all(not bit or pixel in (1, 3) for bit, pixel in zip(mask, pixels)), image
            data = machine.readBytes("SoftSprites__PIXELS", 16, index=image * 16)
            assert bytes((b >> shift) & 3 for b in data for shift in (6, 4, 2, 0)) == pixels, image

    def testRetainedImagesFitOneOverlayRow(self):
        machine = self.createMachine(LadyBugMachine)
        sprites = PlayerSpriteLayout(machine)
        for image in machine.readBytes("ImageSelectionAssets__VEGETABLE", 18):
            if image != 255:
                assert machine.readByte(sprites.height + image - 144) == 14
                assert machine.readByte(sprites.planes + image - 144) in (1, 2)

    def testInsectSelectorsCoverSheet(self):
        machine = self.createMachine(LadyBugMachine)
        species = machine.readBytes(
            "ImageSelectionAssets__INSECT_SPECIES_OFFSET", machine.symbol("Insect__SPECIES_COUNT")
        )
        directions = machine.readBytes("ImageSelectionAssets__INSECT_DIRECTION_OFFSET", 5)
        phases = machine.readBytes("ImageSelectionAssets__INSECT_PHASE_OFFSET", 256)
        # Each sheet row has four directions with three poses each. NONE faces up.
        assert species == bytes(range(0, 96, 12))
        assert directions == bytes([0, 3, 6, 9, 0])
        # 21 strides per animation byte. Hold each pose for three pixels, plus one every 21 poses.
        poses = (0, 1, 2, 1) * 21
        assert phases == bytes(pose for i, pose in enumerate(poses) for _ in range(4 if i % 21 == 0 else 3))

    def testTitleWalk(self):
        machine = self.createMachine(LadyBugMachine)
        machine.stub("ColorDriver__set", "PlayerGraphicsDriver__submit", "InsectsView__prepare")
        images = []

        def recordImage():
            images.append(machine.readByte("PlayerGraphicsDriver__submit__image"))

        for clock in range(256):
            machine.writeByte("TitleView__data__clock", clock)
            machine.call("TitleView__prepare", onEntry={"PlayerGraphicsDriver__submit": recordImage})
        assert images == ([153] * 4 + [154] * 4 + [155] * 4 + [154] * 4) * 16

    def testPlayerImageSelectors(self):
        machine = self.createMachine(LadyBugMachine)
        # The first twelve descriptors are three poses per direction. NONE reuses up.
        assert machine.symbol("ImageSelectionAssets__LADYBUG_STRIDE") == 4
        phases = machine.readBytes(
            "ImageSelectionAssets__LADYBUG_PHASE", machine.symbol("ImageSelectionAssets__LADYBUG_PHASE_SIZE")
        )
        assert set(phases) == set(range(4))
        walk = machine.readBytes("ImageSelectionAssets__LADYBUG_WALK", 20)
        for direction, first in enumerate((144, 147, 150, 153, 144)):
            assert walk[direction * 4 : direction * 4 + 4] == bytes([first, first + 1, first + 2, first + 1])
        assert machine.symbol("InstructionAssets__LADYBUG_REWARD") == 153
        assert machine.readBytes("ImageSelectionAssets__LADYBUG_DEATH", 9) == bytes(range(156, 165))

        # Only multipliers 1, 2, 3 and 5 have images in each color group.
        assert machine.symbol("ImageSelectionAssets__POPUP_STRIDE") == 6
        for color, first in enumerate((165, 169, 173)):
            row = machine.readBytes("ImageSelectionAssets__POPUP", 6, index=color * 6)
            assert row == bytes([255, first, first + 1, first + 2, 255, first + 3])

        assert machine.symbol("InstructionAssets__VEGETABLE_REWARD") == 177
        vegetables = machine.readBytes("ImageSelectionAssets__VEGETABLE", machine.symbol("Vegetable__KIND_COUNT"))
        decals = ("PARSLEY", "JAPANESE_RADISH", "TURNIP", "CELERY")
        assert {i for i, image in enumerate(vegetables) if image == 255} == {
            machine.symbol("Vegetable__Kind__" + name) for name in decals
        }
        # The cucumber comes first in gameplay but is the penultimate player image.
        assert [image for image in vegetables if image != 255] == [190, *range(178, 190), 191]

    def testDecalHalvesAndColorSelection(self):
        machine = self.createMachine(LadyBugMachine)
        halves = Atari.cells(self.SPRITES / "Decals.png", 4, 8, 4, 100)
        for address, half in zip(
            self.addresses(machine, "Decals__HALF_LOW", "Decals__HALF_HIGH", 100), halves, strict=True
        ):
            recipe = machine.readBytes(address, 9)
            assert recipe[8] == (4 in half)
            ink = bytes((b >> shift) & 3 for b in recipe[:8] for shift in (6, 4, 2, 0))
            assert ink == half.replace(b"\x04", b"\x03")

    def testEasterEggPosesInSpriteCache(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("EasterEggDriver__prepare")
        cache = machine.symbol("SoftSpriteDriver__cachePixels4")
        green = Atari.cells(self.SPRITES / "EasterEggGreen.png", 32, 64, 1, 3)
        white = Atari.cells(self.SPRITES / "EasterEggWhite.png", 32, 32, 2, 3)
        for pose, (players, playfield) in enumerate(zip(green, white, strict=True)):
            strips = machine.readBytes(cache + pose * 256, 256)
            rows = machine.readBytes(cache + 768 + pose * 256, 256)
            assert (
                bytes(
                    (strips[strip * 64 + y] >> bit) & 1
                    for y in range(64)
                    for strip in range(4)
                    for bit in reversed(range(8))
                )
                == players
            ), pose
            assert bytes((b >> shift) & 3 for b in rows for shift in (6, 4, 2, 0)) == playfield, pose

    def testPlayerPlanePixels(self):
        machine = self.createMachine(LadyBugMachine)
        manifest = json.loads((self.SPRITES / "PlayerSprites.json").read_text())
        colors = json.loads((self.SPRITES / manifest["colorMap"]).read_text())
        assert len(colors) == machine.symbol("GraphicsDriver__Color__COUNT")
        for index, color in enumerate(colors):
            assert machine.symbol("GraphicsDriver__Color__" + color) == index, color
        layout = PlayerSpriteLayout(machine)
        cells = Atari.cells(self.SPRITES / manifest["bitmaps"], 8, 16, 16, 60)
        for cell, pixels in enumerate(cells):
            rows = machine.readBytes(layout.pixels, 16, index=cell * 16)
            bits = bytes((row >> shift) & 1 for row in rows for shift in reversed(range(8)))
            assert bits == bytes(map(bool, pixels)), cell

            # Spare cells and rows below the visible artwork must stay blank.
            if cell in (8, 9, 18, 19, 29):
                assert not any(rows), cell
            elif 30 <= cell < 40:
                assert not any(rows[12:]), cell
            elif cell >= 40:
                assert not any(rows[14:]), cell

    def testPlayerImagesSelectSheetCells(self):
        machine = self.createMachine(LadyBugMachine)
        layout = PlayerSpriteLayout(machine)
        count = layout.count
        assert count == 48
        heights = machine.readBytes(layout.height, count)
        flags = machine.readBytes(layout.flags, count)
        planes = machine.readBytes(layout.planes, count)
        colors = machine.readBytes(layout.color1, count)
        primary = self.addresses(machine, "PlayerSprites__LOW0", "PlayerSprites__HIGH0", count)
        secondary = self.addresses(machine, "PlayerSprites__LOW1", "PlayerSprites__HIGH1", count)
        first = layout.pixels
        black = machine.symbol("GraphicsDriver__Color__BLACK")

        # Walk and death, points, then reward and vegetables.
        free, sideBySide, blend = 1, 2, 4
        assert heights == bytes([16] * 21 + [12] * 12 + [14] * 15)
        assert flags == bytes([blend] * 21 + [blend | sideBySide] * 12 + [free] * 15)

        def check(image, body, overlay=None):
            assert primary[image] == first + body * 16, image
            if overlay is None:
                assert planes[image] == 1 and secondary[image] == 0, image
                assert colors[image] == black, image
            else:
                assert planes[image] == 2, image
                assert secondary[image] == first + overlay * 16, image

        # Four walking directions, each with a body and three step planes.
        for direction, start in enumerate((0, 4, 10, 14)):
            for step in range(3):
                check(direction * 3 + step, start, start + 1 + step)
        for frame in range(9):
            # The middle death pose uses the same cell on both planes.
            check(12 + frame, 20 + frame, 24 if frame == 4 else None)
        for group, start in enumerate((30, 32, 34)):
            for multiplier in range(4):
                image = 21 + group * 4 + multiplier
                body = start if multiplier == 0 else start + 1
                check(image, body, 36 + multiplier)

        # Each vegetable is immediately followed by its overlay, if present.
        cell = 40
        for image in (34, 35, 36, 37, 38, 39, 41, 40, 42, 43, 44, 45, 46, 47, 33):
            hasOverlay = image in (35, 38, 39, 40, 42)
            check(image, cell, cell + 1 if hasOverlay else None)
            cell += 2 if hasOverlay else 1
        assert cell == 60
