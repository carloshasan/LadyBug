"""TitleScreenIntegrationTests.py
LadyBug integration tests

Check Title artwork and the title insect cadence.

Ownership: Title logo composition and actor animation.
Dependencies: Title artwork, native scene loading, TitleScreen and insect storage.
"""

import json
from pathlib import Path

from PIL import Image

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class TitleScreenIntegrationTests(MachineTestCase):
    def testLogoMatchesArtwork(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        # Two header rows and six bitmap rows precede the playfield.
        playfield = machine.address("GraphicsDriver__screen", offset=8 * 40)
        codes = machine.readBytes(playfield, 8 * 40)
        assert codes == machine.readBytes("TileDriver__state", len(codes))
        charset = machine.readBytes("GraphicsDriver__workingCharset", 1024)
        scenes = Path(__file__).parents[3] / "Resources/LadyBug/Scenes"
        document = json.loads((scenes / "TitleTileMap.json").read_text())
        assert document["tileSet"] == "TitleTileSet.png"
        grid = document["tiles"]
        assert codes == b"".join(map(bytes, grid))
        with Image.open(scenes / document["tileSet"]) as tiles:
            columns = tiles.width // 4
            for code in codes:
                tile = code & 127
                assert code == 0 or code & 128
                row, column = divmod(tile, columns)
                for y in range(8):
                    packed = charset[tile * 8 + y]
                    for x in range(4):
                        pixel = (packed >> (6 - 2 * x)) & 3
                        assert pixel == tiles.getpixel((column * 4 + x, row * 8 + y)), (x, y, code)

    @MachineTestCase.cases(standard=VideoStandard)
    def testInsectAnimationCadenceAndWraparound(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("World__titleScreen__start")
        expected = [0, 127, 250, 255]
        assert machine.symbol("Insect__COUNT") == len(expected)
        machine.writeBytes("World__insects__body__anim", expected)
        for clock in range(450):
            increment = int(clock % 4 < 3)
            expected = [(value + increment) & 0xFF for value in expected]
            machine.call("World__titleScreen__step", clock=clock)
            actual = machine.readBytes("World__insects__body__anim", len(expected))
            assert actual == bytes(expected), (standard, clock, actual, expected)
        self.evidence = dict(animation_ticks=450, insects=len(expected))
