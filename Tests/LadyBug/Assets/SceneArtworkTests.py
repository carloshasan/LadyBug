"""SceneArtworkTests.py
Lady Bug asset integration tests

Ownership: Check decoded screen pixels, tile maps and the shadows used by redraw.
Dependencies: Native scene loading and the artwork in Resources/LadyBug/Scenes.
"""

from PIL import Image

from Library.TestKit import MachineTestCase
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class SceneArtworkTests(MachineTestCase):
    ROW = 40
    LOWER = (2 + 6 + 11) * ROW

    def checkBitmap(self, name, packed):
        with Image.open(LadyBugMachine.SCENES / (name + ".png")) as image:
            pixels = bytes((value >> shift) & 3 for value in packed for shift in (6, 4, 2, 0))
            rowWidth = len(pixels) // image.height
            margin = (rowWidth - image.width) // 2
            expected = Image.new("P", (rowWidth, image.height))
            expected.paste(image, (margin, 0))
            assert pixels == expected.tobytes(), name

    @MachineTestCase.cases(scene=("INSTRUCTION", "EXTRA", "SPECIAL"))
    def testPlayfieldTilesInCharacterOrder(self, scene):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        name = "Playfield" if scene == "INSTRUCTION" else scene.title()
        with Image.open(LadyBugMachine.SCENES / f"{name}TileSet.png") as image:
            columns = image.width // 4
            count = columns * (image.height // 8)
            assert count == {"Playfield": 40, "Extra": 84, "Special": 66}[name]
            charset = machine.readBytes("GraphicsDriver__workingCharset", count * 8)
            for code in range(count):
                row, column = divmod(code, columns)
                x, y = column * 4, row * 8
                tile = image.crop((x, y, x + 4, y + 8))
                packed = charset[code * 8 : (code + 1) * 8]
                assert tile.tobytes() == bytes((v >> shift) & 3 for v in packed for shift in (6, 4, 2, 0)), code

    def testPlayfieldAndStatus(self):
        machine = self.createMachine(LadyBugMachine)

        expectedHeader = machine.tileMapBytes("Header")
        for scene in ("INSTRUCTION", "EXTRA", "SPECIAL", "CARD", "BOARD"):
            playfield = machine.tileMapBytes(scene.title() if scene in ("EXTRA", "SPECIAL") else "Playfield")
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
            screen = machine.readBytes("GraphicsDriver__screen", 32 * self.ROW)
            header = screen[: 2 * self.ROW]
            assert header == expectedHeader, scene
            assert screen[8 * self.ROW : self.LOWER] == playfield
            assert machine.readBytes("TileDriver__state", len(playfield + header)) == playfield + header
            lower = screen[self.LOWER :]
            self.checkBitmap("PlayfieldBorders", screen[2 * self.ROW : 8 * self.ROW] + lower[: 2 * self.ROW])
            shadow = bytearray(6 * self.ROW)
            if scene == "INSTRUCTION":
                assert not any(lower[2 * self.ROW :])
            else:
                icons = b"".join(lower[y * self.ROW + 2 : y * self.ROW + 10] for y in range(6, 13))
                self.checkBitmap("StatusIconsGreen", icons)
                with Image.open(LadyBugMachine.SCENES / "StatusIconsRed.png") as image:
                    assert image.size == (16, 7)
                    redPixels = bytes(bool(pixel) for pixel in image.tobytes())
                # P0 begins at x=8. Its first lit column must meet the outer border.
                border = next(x for x in range(160) if lower[x // 4] & (0xC0 >> (2 * (x % 4))))
                for bank in range(2):
                    players = machine.readBytes(f"PlayerGraphicsDriver__pixels{bank}", 512)
                    lives = players[224:231]
                    vegetable = players[480:487]
                    assert 8 + min(8 - row.bit_length() for row in lives) == border == 10
                    rows = zip(lives, vegetable)
                    assert bytes((b >> bit) & 1 for row in rows for b in row for bit in reversed(range(8))) == redPixels
                shadow[:] = lower[7 * self.ROW : 13 * self.ROW]
            assert machine.readBytes("TextDriver__state", len(shadow)) == shadow

    def testTitleFooterAndCreditOverlay(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        lower = machine.address("GraphicsDriver__screen", offset=self.LOWER)
        footer = machine.readBytes(lower, 12 * self.ROW)
        self.checkBitmap("TitleFooter", footer)
        assert machine.readBytes("TextDriver__state", 6 * self.ROW) == footer[7 * self.ROW :] + bytes(self.ROW)

        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE_CREDIT")
        heading = machine.readBytes("GraphicsDriver__screen", 5 * self.ROW)
        prompt = 6 * self.ROW
        assert machine.readBytes(lower, prompt) == footer[:prompt]
        self.checkBitmap("TitleCredit", heading + machine.readBytes(lower + prompt, 6 * self.ROW))
