"""HeaderAssetsTests.py
LadyBug unit tests

Check linked header character references against their charset.

Ownership: Linked header charset contracts and measurement evidence.
Dependencies: Linked tables, the source map and tiles and native scene and tile drawing.
"""

import json
from pathlib import Path

from PIL import Image

from Library.TestKit import MachineTestCase, MemoryImage
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class HeaderAssetsTests(MachineTestCase):
    def testLinkedCharsetReferences(self):
        memory = MemoryImage.fromArtifacts(self.artifacts)
        cells = memory.symbol("HeaderAssets__CELL_COUNT")
        codes = memory.readBytes("HeaderAssets__CELL_CODE", 4 * cells)
        charsetBytes = memory.segmentSize("HEADER_CHARSET")
        assert charsetBytes > 0, "Header charset is empty"
        assert charsetBytes % 8 == 0, "Header charset size must be divisible by 8"
        for index, code in enumerate(codes):
            if code != 0xFF:
                assert (code & 0x7F) < charsetBytes // 8, f"Invalid code ${code:02x} at {index}"
        self.evidence = dict(table_bytes=len(codes), charset_bytes=charsetBytes)

    def testRenderedHeaderMatchesArtwork(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        scenes = Path(__file__).parents[3] / "Resources/LadyBug/Scenes"
        document = json.loads((scenes / "HeaderTileMap.json").read_text())
        assert document["tileSet"] == "HeaderTileSet.png"
        grid = document["tiles"]
        unlit = bytearray(160 * 16)
        with Image.open(scenes / document["tileSet"]) as tiles:
            columns = tiles.width // 4
            for y in range(16):
                for x in range(160):
                    code = grid[y // 8][x // 4]
                    row, column = divmod(code & 127, columns)
                    ink = tiles.getpixel((column * 4 + x % 4, row * 8 + y % 8))
                    unlit[y * 160 + x] = 4 if ink == 3 and code & 128 else ink
        charset = machine.readBytes("__HEADER_CHARSET_RUN__", machine.segmentSize("HEADER_CHARSET"))

        # The three boxes occupy separate cells. Exercise every mask in each box.
        for special in range(128):
            extra = special % 32
            multiplier = (0, 3, 15, 63)[special % 4]
            machine.call("FrameDriver__beginFrame")
            machine.writeBytes("FrameView__headerMasks", (special, extra, multiplier))
            machine.call("HeaderRenderer__render")
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            machine.commitFrame()

            expected = bytearray(unlit)
            for left, mask, color in ((15, special, 4), (68, extra, 1), (109, multiplier, 3)):
                for bit in range(mask.bit_length()):
                    if not mask & (1 << bit):
                        continue
                    for y in range(8, 16):
                        start = y * 160 + left + bit * 6
                        span = slice(start, start + 5)
                        expected[span] = unlit[span].replace(b"\x02", bytes([color]))

            codes = machine.readBytes("GraphicsDriver__screen", 80)
            for index, code in enumerate(codes):
                row, column = divmod(index, 40)
                for y in range(8):
                    packed = charset[(code & 127) * 8 + y]
                    start = (row * 8 + y) * 160 + column * 4
                    for x in range(4):
                        pixel = (packed >> (6 - x * 2)) & 3
                        if pixel == 3 and code & 128:
                            pixel = 4
                        assert pixel == expected[start + x], (special, extra, multiplier, index, y, x)
