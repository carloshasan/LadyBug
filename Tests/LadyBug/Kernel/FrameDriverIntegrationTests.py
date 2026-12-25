"""FrameDriverIntegrationTests.py
LadyBug integration tests

Ownership: Check queue admission and independent Player and Playfield updates during Play.
Dependencies: TestKit machine tests, LadyBugMachine and PlayerSpriteLayout.
"""

from itertools import product

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.PlayerSprites import PlayerSpriteLayout


class FrameDriverIntegrationTests(MachineTestCase):
    def testUnsupportedPlayerLimitBlocksBeforeTopRowExpansion(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.writeByte("PlayerGraphicsDriver__submittedBlend", 1)
        # A fifth pair with leading PRIOR used to overwrite the first deadline byte.
        output = {"plan_registers": 10, "plan_values": 10, "plan_planes": 10, "PlayerRasterDriver__rowDeadlineCycle": 9}
        for field, size in output.items():
            machine.writeBytes(field, bytes([0xA5]) * size)
        before = machine.captureMemory(output)
        for limit in range(256):
            if limit in (2, 4):
                continue
            machine.writeByte(machine.symbol("image_free_limit") + 1, limit)
            machine.writeByte("FrameDriver__imageState", "FrameDriver__State__BUILDING")
            machine.call("PlayerRasterDriver__stage")
            assert machine.captureMemory(output) == before, limit
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED"), limit

    @MachineTestCase.cases(limit=(2, 4), blend=(0, 1))
    def testTopRowKeepsPositionAndColorTogether(self, limit, blend):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        # Scene entry patches this operand when P2/P3 are retained.
        machine.writeByte(machine.symbol("image_free_limit") + 1, limit)
        machine.writeByte("PlayerRasterDriver__playerPart", 0)
        machine.writeByte("PlayerRasterDriver__flowPrior", 255)
        machine.writeByte("PlayerGraphicsDriver__submittedBlend", blend)
        machine.writeBytes("plan_current", bytes([0, 1, 2, 255]))
        machine.writeBytes("PlayerRasterDriver__planeDrawn", bytes([1, 1, 1]))
        machine.writeBytes("PlayerRasterDriver__planeFirstDrawn", bytes([40, 30, 30]))
        machine.writeBytes("PlayerGraphicsDriver__objectX", bytes([50, 80, 80]))
        machine.writeBytes("PlayerGraphicsDriver__objectColor", bytes([2, 4, 6]))
        machine.call("PlayerRasterDriver__producePlayerRow")

        # P1 and P2 tie. P0 comes later, and absent P3 sorts before PRIOR-off.
        pairs = [(1, 80, 1), (19, 4, 1)]
        if limit == 4:
            pairs += [(2, 80, 2), (20, 6, 2)]
        pairs += [(0, 50, 0), (18, 2, 0)]
        if limit == 4:
            pairs += [(3, 0, 255), (21, 0, 255)]
        pairs.insert(0 if blend else len(pairs), (27, 33 if blend else 1, 255))
        pairs.append((29, 2, 255))
        count = machine.readByte("PlayerRasterDriver__playerCount")
        assert count == len(pairs)
        for field, expected in zip(("plan_registers", "plan_values", "plan_planes"), zip(*pairs)):
            assert machine.readBytes(field, count) == bytes(expected)

    @MachineTestCase.cases(limit=(2, 4))
    def testTopRowKeepsPlayerNumbersAcrossAbsentPlayers(self, limit):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.writeByte(machine.symbol("image_free_limit") + 1, limit)
        machine.writeBytes("plan_current", (255, 0, 255, 1))
        machine.writeBytes("PlayerRasterDriver__planeDrawn", (1, 1))
        machine.writeBytes("PlayerRasterDriver__planeFirstDrawn", (40, 30))
        machine.writeBytes("PlayerGraphicsDriver__objectX", (60, 90))
        machine.writeBytes("PlayerGraphicsDriver__objectColor", (2, 4))
        machine.writeByte("PlayerRasterDriver__flowPrior", 255)
        machine.writeByte("PlayerRasterDriver__playerPart", 0)
        machine.call("PlayerRasterDriver__producePlayerRow")

        # Visible pairs sort first. Missing players retain their own zeroed register pairs.
        pairs = [(1, 60, 0), (19, 2, 0), (0, 0, 255), (18, 0, 255)]
        if limit == 4:
            pairs = [(3, 90, 1), (21, 4, 1)] + pairs + [(2, 0, 255), (20, 0, 255)]
        pairs += [(27, 1, 255), (29, 2, 255)]
        assert machine.readByte("PlayerRasterDriver__playerCount") == len(pairs)
        for field, expected in zip(("plan_registers", "plan_values", "plan_planes"), zip(*pairs)):
            assert machine.readBytes(field, len(pairs)) == bytes(expected)

    @MachineTestCase.cases(limit=(2, 4), middleBlend=(0, 1))
    def testTopRowEstablishesPriorWithoutChangingSubmittedBands(self, limit, middleBlend):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.writeByte(machine.symbol("image_free_limit") + 1, limit)
        submitted = bytes((0, middleBlend, 1 - middleBlend, 0, 0, 0))
        machine.writeBytes("PlayerGraphicsDriver__submittedBlend", submitted)
        machine.writeBytes("KernelScratch__drawing", bytes([0xA5]) * 48)
        machine.call("PlayerRasterDriver__prepareFlow")

        # Even a matching previous value must be written at the top of a new program.
        machine.writeByte("PlayerRasterDriver__flowPrior", 33 if middleBlend else 1)
        rows = ([(0, 33)], [], [(0, 1)]) if middleBlend else ([(2 * limit, 1)], [], [(0, 33)])
        for part, expected in enumerate(rows):
            machine.writeByte("PlayerRasterDriver__playerPart", part)
            machine.call("PlayerRasterDriver__producePlayerRow")
            count = machine.readByte("PlayerRasterDriver__playerCount")
            registers = machine.readBytes("plan_registers", count)
            values = machine.readBytes("plan_values", count)
            assert [(i, values[i]) for i, register in enumerate(registers) if register == 27] == expected
            controls = [(i, values[i]) for i, register in enumerate(registers) if register == 29]
            assert controls == ([(2 * limit + 1, 2)] if part == 0 else [])
            assert machine.readBytes("PlayerGraphicsDriver__submittedBlend", 6) == submitted

    def testEventWindowsUseTheImmediatelyPrecedingPlane(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        # Submit the last band first. P1 changes neither register in the middle
        # band, but that plane still sets the release time for its next pair.
        machine.writeByte("PlayerGraphicsDriver__objectCount", 6)
        machine.writeBytes("PlayerGraphicsDriver__objectPlayer", (0, 1, 0, 1, 0, 1))
        machine.writeBytes("PlayerGraphicsDriver__objectFirstBand", (2, 2, 1, 1, 0, 0))
        machine.writeBytes("PlayerGraphicsDriver__objectEndBand", (3, 3, 2, 2, 1, 1))
        machine.writeBytes("PlayerGraphicsDriver__objectX", (80, 100, 80, 90, 60, 90))
        machine.writeBytes("PlayerGraphicsDriver__objectColor", (4, 8, 2, 6, 2, 6))
        machine.writeBytes("PlayerRasterDriver__planeDrawn", (1,) * 6)
        machine.writeBytes("PlayerRasterDriver__planeFirstDrawn", (230, 232, 60, 70, 22, 24))
        machine.writeBytes("PlayerRasterDriver__planeLastDrawn", (236, 238, 80, 95, 30, 32))
        machine.writeBytes("plan_old", (255,) * 4)
        machine.writeByte("PlayerRasterDriver__rowOwnCount", 0)
        machine.call("PlayerRasterDriver__prepareFlow")
        machine.writeByte("PlayerRasterDriver__playerPart", 0)
        machine.call("PlayerRasterDriver__producePlayerRow")

        for part, registers, releases, deadlines in (
            (1, [0], [30], [60]),
            (2, [18, 1, 19], [80, 95, 95], [230, 232, 232]),
        ):
            machine.writeByte("PlayerRasterDriver__playerPart", part)
            machine.call("PlayerRasterDriver__producePlayerRow")
            machine.call("PlayerRasterDriver__prepareRowWindows")
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
            count = machine.readByte("PlayerRasterDriver__playerCount")
            assert count == len(registers)
            assert machine.readBytes("plan_registers", count) == bytes(registers)
            assert machine.readBytes("PlayerRasterDriver__rowReleaseLine", count) == bytes(releases)
            assert machine.readBytes("PlayerRasterDriver__rowDeadlineLine", count) == bytes(deadlines)

    def testEmptyEventCountBlocksBeforeDecrement(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.writeByte("PlayerGraphicsDriver__objectCount", 1)
        machine.writeByte("PlayerGraphicsDriver__objectEndBand", 1)
        machine.writeByte("PlayerRasterDriver__playerPart", 1)
        machine.writeArrayByte("plan_events", 1, index=1)
        machine.writeByte("plan_current", 0)
        machine.writeByte("plan_remaining", 0)
        machine.call("PlayerRasterDriver__producePlayerRow")
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readByte("plan_remaining") == 0
        assert machine.readByte("PlayerRasterDriver__playerCount") == 0

    @MachineTestCase.cases(blend=(0, 1), tiedLine=(30, 255))
    def testEventRowOrdersPriorAroundTiedAndInvisiblePlanes(self, blend, tiedLine):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.writeByte("PlayerRasterDriver__playerPart", 1)
        machine.writeArrayByte("plan_events", 15, index=1)
        machine.writeArrayByte("PlayerGraphicsDriver__submittedBlend", blend, index=1)
        machine.writeByte("PlayerRasterDriver__flowPrior", 1 if blend else 33)
        machine.writeBytes("plan_current", bytes(range(4)))
        machine.writeBytes("plan_remaining", bytes([2] * 4))
        machine.writeByte("PlayerGraphicsDriver__objectCount", 8)
        machine.writeBytes("PlayerGraphicsDriver__objectPlayer", bytes(range(4)) * 2)
        machine.writeBytes("PlayerGraphicsDriver__objectEndBand", bytes([1] * 4 + [2] * 4))
        machine.writeBytes("PlayerGraphicsDriver__objectFirstBand", bytes(4) + bytes([1] * 4))
        machine.writeBytes("PlayerGraphicsDriver__objectX", bytes(4) + bytes([70, 80, 80, 50]))
        machine.writeBytes("PlayerGraphicsDriver__objectColor", bytes(4) + bytes([2, 4, 6, 8]))
        machine.writeBytes("PlayerRasterDriver__planeDrawn", bytes(4) + bytes([0, 1, 1, 1]))
        machine.writeBytes("PlayerRasterDriver__planeFirstDrawn", bytes(4) + bytes([0, tiedLine, tiedLine, 30]))
        machine.call("PlayerRasterDriver__producePlayerRow")

        # P3 precedes tied P1/P2. Their last-line key is 256, just before invisible P0.
        # PRIOR-off ties P0 on line and precedes it on horizontal position.
        writes = [(3, 50, 7), (21, 8, 7), (1, 80, 5), (19, 4, 5), (2, 80, 6), (20, 6, 6), (0, 70, 4), (18, 2, 4)]
        writes.insert(0 if blend else 6, (27, 33 if blend else 1, 255))
        assert machine.readByte("PlayerRasterDriver__playerCount") == len(writes)
        for field, expected in zip(("plan_registers", "plan_values", "plan_planes"), zip(*writes)):
            assert machine.readBytes(field, len(writes)) == bytes(expected)

    def testPlayerSpanValidationKeepsFullPagesAndRejectsOverflow(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.writeByte("PlayerGraphicsDriver__objectCount", 1)
        machine.writeByte("PlayerGraphicsDriver__objectPlayer", 0)
        source = PlayerSpriteLayout(machine).pixels
        machine.writeBytes("PlayerGraphicsDriver__objectSource", source.to_bytes(2, "little"))
        for first, length in ((255, 1), (1, 255), (0, 256), (1, 256), (0, 257), (1, 65535), (256, 1)):
            machine.call("FrameDriver__beginPreparation")
            machine.writeBytes("PlayerGraphicsDriver__objectFirst", first.to_bytes(2, "little"))
            machine.writeBytes("PlayerGraphicsDriver__objectLength", length.to_bytes(2, "little"))
            machine.call("PlayerRasterDriver__prepare")
            state = "BUILDING" if first + length <= 256 else "BLOCKED"
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__" + state)

    @MachineTestCase.cases(first=(0, 8, 256))
    def testEmptyPlaneCannotOverwriteAdjacentPlayer(self, first):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginFrame")
        image = machine.readByte("ImageSelectionAssets__LADYBUG_WALK")
        machine.call("PlayerGraphicsDriver__submit", image=image, x=32, line=96)
        assert machine.readByte("PlayerGraphicsDriver__objectCount") == 2
        machine.writeBytes("PlayerGraphicsDriver__objectFirst", first.to_bytes(2, "little"))
        machine.writeBytes("PlayerGraphicsDriver__objectLength", bytes(2))
        banks = {machine.symbol(f"PlayerGraphicsDriver__pixels{bank}"): 1024 for bank in range(2)}
        before = machine.captureMemory(banks)
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__ready") == 0
        assert machine.captureMemory(banks) == before

    @MachineTestCase.cases(shown=(0, 1))
    def testInactivePlayerBankClearsAndCopiesWholeSpans(self, shown):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.writeByte("PlayerGraphicsDriver__shownBank", shown)
        banks = [page * 256 + 1024 for page in machine.readBytes("PlayerGraphicsDriver__pages", 2)]
        visible = machine.readBytes(banks[shown], 1024)
        back = banks[1 - shown]
        source = machine.symbol("GraphicsDriver__screen")
        pixels = bytes(reversed(range(256)))
        machine.writeBytes(source, pixels)
        machine.writeByte("PlayerGraphicsDriver__objectCount", 1)
        machine.writeByte("PlayerGraphicsDriver__objectPlayer", 0)
        machine.writeBytes("PlayerGraphicsDriver__objectSource", source.to_bytes(2, "little"))
        # Exercise both exposed edges, full overlap, disjoint spans and
        # each remainder of the four-row copy loop in the same bank.
        for first, length in (
            (0, 256),
            (1, 255),
            (255, 1),
            (32, 16),
            (34, 16),
            (31, 16),
            (31, 16),
            (90, 16),
            (0, 14),
            (0, 15),
        ):
            machine.writeBytes("PlayerGraphicsDriver__objectFirst", first.to_bytes(2, "little"))
            machine.writeBytes("PlayerGraphicsDriver__objectLength", length.to_bytes(2, "little"))
            machine.call("PlayerGraphicsDriver__stageInactiveBank")
            expected = bytearray(256)
            expected[first : first + length] = pixels[:length]
            assert machine.readBytes(back, 256) == expected
            assert machine.readBytes(banks[shown], 1024) == visible

    def testTileBoundsFollowLoadedBands(self):
        machine = self.createMachine(LadyBugMachine)
        maps = machine.symbol("TileDriver__state") + 520
        for scene in ("TITLE", "TITLE_CREDIT", "BOARD", "INSTRUCTION", "CARD", "EXTRA", "SPECIAL"):
            rows = (8, 0) if scene in ("TITLE", "TITLE_CREDIT") else (11, 2)
            for band, height in enumerate(rows):
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
                assert machine.readByte(maps + 8 + band) == (40 if height else 0)
                assert machine.readPointer(maps + 10 + 2 * band) == height * 40
                machine.call("FrameDriver__beginFrame")
                if height:
                    last = machine.readPointer(maps + 2 * band) + height * 40 - 1
                    code = machine.readByte(last) ^ 128
                    machine.call("TileDriver__draw", band=band, column=39, row=height - 1, code=code, decalHalf=255)
                    assert machine.readByte(last) == code
                machine.call("TileDriver__draw", band=band, column=0, row=height, code=3, decalHalf=255)
                assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")

    @MachineTestCase.cases(widthAndRow=((39, 1), (41, 1), (40, 32), (40, 255)))
    def testInvalidTileGeometryLeavesShadowUntouched(self, widthAndRow):
        width, row = widthAndRow
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginFrame")
        machine.writeByte(machine.symbol("TileDriver__state") + 520 + 8, width)
        before = machine.readBytes("TileDriver__state", 520)
        machine.call("TileDriver__draw", band=0, column=0, row=row, code=3, decalHalf=255)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readWord("FrameDriver__runs") == 0
        assert machine.readBytes("TileDriver__state", 520) == before

    @MachineTestCase.cases(
        draw=(
            ("TileDriver__draw", dict(band=0, column=1, row=1, code=3, decalHalf=255)),
            ("TextDriver__draw", dict(character=65, x=4, line=7, ink=1)),
            ("PlayerGraphicsDriver__submit", dict(image=144, x=32, line=96)),
            ("ColorDriver__set", dict(part=1, register="GraphicsDriver__ColorRegister__PF3", color=3)),
        )
    )
    def testDrawingCannotReopenAnAcceptedFrame(self, draw):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        operation, arguments = draw
        # Pending work must survive a stray draw. Publication releases the
        # queue, but drawing still requires a new begin.
        for pending, state in ((1, "ACCEPTED"), (0, "BLOCKED")):
            assert machine.readByte("FrameDriver__ready") == pending
            before = machine.rasterColors()
            machine.call(operation, **arguments)
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__" + state)
            assert machine.readWord("FrameDriver__runs") == 0
            assert machine.readByte("PlayerGraphicsDriver__objectCount") == 0
            assert machine.rasterColors() == before
            if pending:
                machine.commitFrame()

    def testInvalidTilesBlockOnlyOpenFrames(self):
        # Past the last column, decal on another band, and invalid decal below the no-decal sentinel.
        for band, column, decal in ((0, 40, 255), (1, 0, 0), (0, 0, 254)):
            machine = self._litBoard(VideoStandard.NTSC)
            machine.call("FrameDriver__beginFrame")
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.readByte("FrameDriver__ready") == 1
            for sealed in (True, False):
                machine.call("TileDriver__draw", band=band, column=column, row=0, code=3, decalHalf=decal)
                assert machine.readWord("FrameDriver__runs") == 0
                if sealed:
                    machine.commitFrame()
                    machine.call("FrameDriver__beginFrame")
                else:
                    assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")

    def testTimeBarRowsNeverCrossTileMapBoundaries(self):
        machine = self._litBoard(VideoStandard.NTSC)
        # TileState stores two map addresses after the shadow, then offsets, columns and lengths.
        maps = machine.symbol("TileDriver__state") + 520
        boundaries = set()
        for offset in (0, 2):
            start = int.from_bytes(machine.readBytes(maps + offset, 2), "little")
            length = int.from_bytes(machine.readBytes(maps + 10 + offset, 2), "little")
            assert length > 0
            boundaries.update((start, start + length))

        for patch in range(2 * machine.symbol("TimeBar__FULL_TICKS")):
            cursor = machine.symbol(f"time_bar_patch_{patch}")
            groups = machine.readByte(cursor)
            cursor += 1
            for _ in range(groups):
                address = int.from_bytes(machine.readBytes(cursor, 2), "little")
                width, rows = machine.readBytes(cursor + 2, 2)
                assert 0 < width <= 40 and rows > 0
                for row in range(rows):
                    start = address + 40 * row
                    assert not any(start < edge < start + width for edge in boundaries), (patch, row)
                cursor += 4 + width

    def testTimeBarAdmitsContiguousChangesAndSkipsUnchangedBytes(self):
        machine = self._litBoard(VideoStandard.NTSC)
        # Patch 92 repeats three bytes across four rows. Exercise a gap,
        # an unchanged row and a suffix following an unchanged first byte.
        start = machine.symbol("GraphicsDriver__screen") + 102
        for row, values in enumerate(((0, 0, 0), (0, 42, 0), (170, 42, 143), (170, 0, 0))):
            machine.writeBytes(start + 40 * row, values)
        machine.call("FrameDriver__beginPlayfieldFrame", due=2)
        assert machine.cpu.a == 1
        machine.call("PatchDriver__draw", patch=92)
        assert machine.readWord("FrameDriver__runs") == 4
        assert machine.readWord("FrameDriver__payloadBytes") == 7
        assert machine.readBytes("FrameDriver__length", 4) == bytes((3, 1, 1, 2))
        assert machine.readBytes("FrameDriver__payload", 7) == bytes((170, 42, 143, 170, 143, 42, 143))
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 1
        machine.commitFrame()
        for row in range(4):
            assert machine.readBytes(start + 40 * row, 3) == bytes((170, 42, 143))

    @MachineTestCase.cases(split=(0, 1))
    def testHeaderAndContentUseTheSameTransferTiming(self, split):
        machine = self._litBoard(VideoStandard.NTSC)
        screen = machine.symbol("GraphicsDriver__screen")
        for start, length in ((screen - 1, 1), (screen - 1, 2), (screen + 79, 1), (screen + 80, 1)):
            # Isolate final timing flags before VBI can consume the queue.
            machine.call("FrameDriver__beginPreparation")
            machine.writeByte("FrameDriver__splitPublication", split)
            machine.writeByte("FrameDriver__frontSafe", 1)
            machine.writeWord("FrameDriver__runs", 1)
            machine.writeWord("FrameDriver__payloadBytes", length)
            machine.writeWords("FrameDriver__destination", (start,))
            machine.writeByte("FrameDriver__length", length)
            cost = machine.readWord("FrameDriver__cost")
            machine.call("FrameDriver__submitPreparedFrame")
            assert machine.cpu.a == 1
            flags = machine.symbol("FrameDriver__FRONT_SAFE_FLAG")
            if not split:
                flags |= machine.symbol("FrameDriver__PRELUDE_FLAG")
            assert machine.readByte("FrameDriver__pendingFlags") == flags
            assert machine.readWord("FrameDriver__queueCost") == cost + 20 * length
            machine.writeByte("FrameDriver__ready", 0)

    def testCellFinalizationPreservesQueueAndChargesEachStore(self):
        machine = self.createMachine(LadyBugMachine)
        capacity = machine.symbol("FrameDriver__CELL_CAPACITY")
        queue = {
            "FrameDriver__cellAddress__lo": capacity,
            "FrameDriver__cellAddress__hi": capacity,
            "FrameDriver__cellCode": capacity,
        }
        screen = machine.symbol("GraphicsDriver__screen")
        for addresses in (
            (),
            (screen, screen + 80, screen + 1279),
            (screen + 79,),
            tuple(range(screen + 256, screen + 256 + capacity)),
        ):
            self._stageCells(machine, addresses)
            before = machine.captureMemory(queue)
            machine.call("FrameDriver__finalizeCells")
            assert machine.captureMemory(queue) == before
            assert machine.readByte("FrameDriver__stores") == len(addresses)
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
            assert machine.readWord("FrameDriver__queueCost") == 0x1FF + 39 * len(addresses)

    def testCellFinalizationBlocksInvalidAddressAndOversizeQueue(self):
        machine = self.createMachine(LadyBugMachine)
        screen = machine.symbol("GraphicsDriver__screen")
        for addresses, count, accepted in (
            ((screen + 1, screen - 1, screen + 64), 3, 1),
            ((screen + 1279, screen + 1280), 2, 1),
            ((0xFFFF,), 1, 0),
            ((), machine.symbol("FrameDriver__CELL_CAPACITY") + 1, 0),
        ):
            self._stageCells(machine, addresses)
            machine.writeByte("FrameDriver__stores", count)
            machine.call("FrameDriver__finalizeCells")
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
            assert machine.readByte("FrameDriver__ready") == 0
            assert machine.readByte("FrameDriver__stores") == accepted
            assert machine.readWord("FrameDriver__queueCost") == 0x1FF + 39 * accepted

    @MachineTestCase.cases(split=(False, True))
    def testSpriteMapCannotPublishOutsideScreenOrWithInvalidStride(self, split):
        screen = self.artifacts.symbols["GraphicsDriver__screen"]
        for address, columns in ((screen - 1, 40), (screen + 1280, 40), (screen + 320, 39), (screen + 320, 41)):
            machine = self._litBoard(VideoStandard.NTSC)
            # Band-zero address and width follow the 520-byte shadow and two pairs of words.
            maps = machine.symbol("TileDriver__state") + 520
            machine.writeBytes(maps, address.to_bytes(2, "little"))
            machine.writeByte(maps + 8, columns)
            before = machine.readBytes(address, 2)
            if split:
                machine.call("FrameDriver__beginPlayfieldFrame", due=2)
                assert machine.cpu.a == 1
            else:
                machine.call("FrameDriver__beginFrame")
            machine.call("SoftSpriteDriver__submit", slot=0, image=0, x=0, y=0)
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
            if split:
                machine.call("FrameDriver__submitPlayfieldFrame")
            else:
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == 0
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
            assert machine.readByte("FrameDriver__ready") == 0
            machine.interrupt()
            assert machine.readBytes(address, 2) == before

    @MachineTestCase.cases(standard=VideoStandard, split=(False, True))
    def testRepeatedBeginPreservesOpenQueue(self, standard, split):
        machine = self._litBoard(standard)
        playfield = machine.address("GraphicsDriver__screen", offset=8 * 40)
        background = machine.readBytes(playfield, 2)
        start = machine.symbol("GraphicsDriver__screen") + 102
        for row in range(4):
            machine.writeBytes(start + 40 * row, bytes(3))
        if split:
            machine.call("FrameDriver__beginPlayfieldFrame", due=2)
            assert machine.cpu.a == 1
        else:
            machine.call("FrameDriver__beginFrame")
        machine.call("PatchDriver__draw", patch=92)
        machine.call("SoftSpriteDriver__submit", slot=0, image=0, x=0, y=0)
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__beginPlayfieldFrame", due=3)
        assert machine.cpu.a == 0
        assert machine.readWord("FrameDriver__runs") == 4
        assert machine.readWord("FrameDriver__payloadBytes") == 12
        if split:
            assert machine.readByte("FrameDriver__playfieldDue") == 2
            machine.call("FrameDriver__submitPlayfieldFrame")
        else:
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        machine.commitFrame()
        for row in range(4):
            assert machine.readBytes(start + 40 * row, 3) == bytes((170, 42, 143))
        assert machine.readBytes(playfield, 2) != background

        # Only an accepted begin clears the sprite submission. Leave the next frame empty.
        if split:
            machine.call("FrameDriver__beginPlayfieldFrame", due=2)
            assert machine.cpu.a == 1
            machine.call("FrameDriver__submitPlayfieldFrame")
        else:
            machine.call("FrameDriver__beginFrame")
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        machine.commitFrame()
        assert machine.readBytes(playfield, 2) == background

    def testResetClosesPlayerAdmissionUntilReload(self):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("SceneLoader__resetScene")
        machine.call("FrameDriver__beginPlayerFrame", due=2)
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__playerPreparationState") == 0
        assert machine.readByte("FrameDriver__splitPublication") == 0
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        machine.commitFrame()
        machine.call("FrameDriver__beginPlayerFrame", due=3)
        assert machine.cpu.a == 1

    @MachineTestCase.cases(standard=VideoStandard)
    def testPreludeRequiresTwoSafePictures(self, standard):
        machine = self._litBoard(standard)
        image = machine.readArrayByte("ImageSelectionAssets__LADYBUG_WALK", index=0)
        safe = machine.symbol("FrameDriver__FRONT_SAFE_FLAG")
        both = safe | machine.symbol("FrameDriver__PRELUDE_FLAG")
        # The first opaque row of this image is 20 lines below the supplied line.
        for line, change, first, flags in (
            (15, False, 35, 0),
            (16, False, 36, safe),
            (16, False, 36, both),
            (16, True, 0, 0),
        ):
            machine.call("FrameDriver__beginFrame")
            if change:
                machine.call(
                    "ColorDriver__set",
                    part=0,
                    register="GraphicsDriver__ColorRegister__PF0",
                    color="GraphicsDriver__Color__BLACK",
                )
            machine.call("PlayerGraphicsDriver__submit", image=image, x=32, line=line)
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == 1
            assert machine.readByte("FrameDriver__firstSafeLine") == first
            assert machine.readByte("FrameDriver__pendingFlags") == flags
            machine.commitFrame()

    @MachineTestCase.cases(split=(0, 1))
    def testDirectPublicationAppliesCellsAfterRuns(self, split):
        machine = self._litBoard(VideoStandard.NTSC)
        start = machine.symbol("GraphicsDriver__screen") + 255
        machine.writeByte("FrameDriver__splitPublication", split)
        machine.writeByte("FrameDriver__playfieldDue", machine.readByte("VBIService__vblankClock"))
        machine.data[0xD40B] = 124
        # A run crosses the page, then the cell replaces its second byte.
        for run, cell, expected in ((1, 1, b"aX"), (0, 1, b".X"), (1, 0, b"ab"), (0, 0, b"..")):
            machine.writeBytes(start, b"..")
            machine.call("FrameDriver__beginPreparation")
            if run:
                machine.writePointer("KernelRegisters__R4", start)
                machine.cpu.a = 2
                machine.call("FrameDriver__admitRun")
                assert not machine.cpu.p & machine.cpu.CARRY
                machine.writeBytes("FrameDriver__payload", b"ab")
            if cell:
                machine.writeWords("FrameDriver__cellAddress", (start + 1,))
                machine.writeByte("FrameDriver__cellCode", ord("X"))
                machine.writeByte("FrameDriver__stores", 1)
            machine.call("FrameDriver__finalizeCells")
            machine.call("FrameDriver__submitPreparedFrame")
            assert machine.cpu.a == 1
            machine.call("FrameDriver__commit")
            assert machine.readBytes(start, 2) == expected
            assert machine.readWord("FrameDriver__runs") == machine.readWord("FrameDriver__payloadBytes") == 0
            assert machine.readByte("FrameDriver__stores") == machine.readByte("FrameDriver__ready") == 0

    @MachineTestCase.cases(split=(False, True))
    def testQueueRetiresByteCountsBeforeReopening(self, split):
        machine = self._litBoard(VideoStandard.NTSC)
        start = machine.symbol("GraphicsDriver__screen") + 128
        # Follow a full sliced run and a direct run with empty submissions.
        # A busy begin must leave the current slice intact.
        for size in (256, 0, 1, 0):
            machine.writeBytes(start, bytes(256))
            if split:
                machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock"))
                assert machine.cpu.a
            else:
                machine.call("FrameDriver__beginFrame")
            for offset in range(0, size, 128):
                machine.writePointer("KernelRegisters__R4", start + offset)
                machine.cpu.a = min(128, size - offset)
                machine.call("FrameDriver__admitRun")
                assert not machine.cpu.p & machine.cpu.CARRY and machine.cpu.x == offset
            if size:
                machine.writeBytes("FrameDriver__payload", bytes([0xA5]) * size)
            if split:
                machine.call("FrameDriver__submitPlayfieldFrame")
            else:
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a
            for _ in range(10):
                machine.call("FrameDriver__beginFrame")
                machine.call("FrameDriver__beginPlayfieldFrame", due=0)
                assert not machine.cpu.a
                machine.interrupt()
                if not machine.readByte("FrameDriver__ready"):
                    break
            assert not machine.readByte("FrameDriver__ready")
            assert machine.readWord("FrameDriver__runs") == machine.readWord("FrameDriver__payloadBytes") == 0
            assert machine.readBytes(start, 256) == bytes([0xA5]) * size + bytes(256 - size)

    def testDirectQueueDistinguishesEmptyAndFullDescriptorPages(self):
        machine = self._litBoard(VideoStandard.NTSC)
        start = machine.symbol("GraphicsDriver__screen")
        payload = bytes(range(256))
        machine.writeBytes("FrameDriver__payload", payload)
        for index in range(256):
            machine.writeArrayWord("FrameDriver__destination", start + 2 * index, index=index)
        machine.writeBytes("FrameDriver__length", bytes([1]) * 256)

        # Exercise the sealed consumer in isolation, outside the ordinary VBI allowance.
        for count in range(257):
            machine.writeBytes(start, bytes(512))
            machine.writeWord("FrameDriver__runs", count)
            machine.writeWord("FrameDriver__payloadBytes", count)
            machine.call("FrameDriver__applyQueue")
            expected = bytearray(512)
            expected[: 2 * count : 2] = payload[:count]
            assert machine.readBytes(start, 512) == expected
            assert machine.readWord("FrameDriver__runs") == machine.readWord("FrameDriver__payloadBytes") == 0

    def testRunMergingRequiresBothAddressBytesAfterCarry(self):
        machine = self._litBoard(VideoStandard.NTSC)
        screen = machine.symbol("GraphicsDriver__screen")
        # The first span ends exactly at the next page. Match either byte alone, then both.
        for offset in (0, 512, 257, 256):
            machine.call("FrameDriver__beginPreparation")
            for address, length in ((screen + 254, 2), (screen + offset, 1)):
                machine.writeBytes("KernelRegisters__R4", address.to_bytes(2, "little"))
                machine.cpu.a = length
                machine.call("FrameDriver__admitRun")
                assert not machine.cpu.p & machine.cpu.CARRY
            assert machine.cpu.x == 2
            assert machine.readWord("FrameDriver__payloadBytes") == 3
            count = 1 if offset == 256 else 2
            assert machine.readWord("FrameDriver__runs") == count
            assert machine.readBytes("FrameDriver__length", count) == (bytes([3]) if count == 1 else bytes([2, 1]))
            machine.writeBytes("FrameDriver__payload", b"abc")
            machine.writeBytes(screen, bytes(513))
            machine.call("FrameDriver__applyQueue")
            assert machine.readBytes(screen + 254, 2) == b"ab"
            assert machine.readByte(screen + offset) == ord("c")

    @MachineTestCase.cases(sliced=(False, True), first=(1, 128, 255))
    def testMergedFullPayloadCopiesAcrossPageBoundary(self, sliced, first):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginPreparation")
        start = machine.symbol("GraphicsDriver__screen") + 127
        payload = bytes(range(256))
        machine.writeBytes(start - 1, bytes([170]) * 258)
        for address, length in ((start, first), (start + first, 256 - first)):
            machine.writeBytes("KernelRegisters__R4", address.to_bytes(2, "little"))
            machine.cpu.a = length
            machine.call("FrameDriver__admitRun")
            assert not machine.cpu.p & machine.cpu.CARRY
            assert machine.cpu.x == address - start
        assert machine.readWord("FrameDriver__runs") == 1
        assert machine.readWord("FrameDriver__payloadBytes") == 256
        assert machine.readByte("FrameDriver__length") == 0  # A full run encodes 256 bytes.
        machine.writeBytes("FrameDriver__payload", payload)

        if sliced:
            machine.call("FrameDriver__prepareDrain")
            for end in range(32, 257, 32):
                machine.call("FrameDriver__drainQueueSlice")
                assert machine.cpu.a == (end == 256)
                assert machine.readByte("FrameDriver__length") == 256 - end
                assert machine.readBytes(start, 256) == payload[:end] + bytes([170]) * (256 - end)
        else:
            machine.call("FrameDriver__applyQueue")
        assert machine.readBytes(start - 1, 258) == b"\xaa" + payload + b"\xaa"
        assert machine.readWord("FrameDriver__runs") == machine.readWord("FrameDriver__payloadBytes") == 0

    def testFullDescriptorPageDrainsInAdmissionOrder(self):
        machine = self._litBoard(VideoStandard.NTSC)
        start = machine.symbol("GraphicsDriver__screen")
        payload = bytes(range(256))
        machine.call("FrameDriver__beginPreparation")
        machine.writeBytes(start, bytes([0x55]) * 256)
        for offset in range(256):
            # Descending destinations keep all 256 runs separate.
            machine.writePointer("KernelRegisters__R4", start + 255 - offset)
            machine.cpu.a = 1
            machine.call("FrameDriver__admitRun")
            assert not machine.cpu.p & machine.cpu.CARRY
            assert machine.cpu.x == offset
        machine.writeBytes("FrameDriver__payload", payload)
        machine.call("FrameDriver__prepareDrain")
        for end in range(8, 257, 8):
            machine.call("FrameDriver__drainQueueSlice")
            assert machine.cpu.a == (end == 256)
            assert machine.readWord("FrameDriver__runs") == 256 - end
            assert machine.readBytes(start, 256) == bytes([0x55]) * (256 - end) + payload[:end][::-1]

    def testDrainResumesWhenBothLimitsExpireTogether(self):
        machine = self._litBoard(VideoStandard.NTSC)
        start = machine.symbol("GraphicsDriver__screen")
        machine.writeBytes(start, bytes(45))
        machine.call("FrameDriver__beginPreparation")
        # Leave gaps to prevent merging. Eight four-byte runs exhaust both budgets.
        for index in range(9):
            machine.writePointer("KernelRegisters__R4", start + 5 * index)
            machine.cpu.a = 4
            machine.call("FrameDriver__admitRun")
            assert not machine.cpu.p & machine.cpu.CARRY
        machine.writeBytes("FrameDriver__payload", bytes(range(1, 37)))
        machine.call("FrameDriver__prepareDrain")

        expected = b"".join(bytes(range(i, i + 4)) + b"\x00" for i in range(1, 37, 4))
        machine.call("FrameDriver__drainQueueSlice")
        assert machine.cpu.a == 0 and machine.readWord("FrameDriver__runs") == 1
        assert machine.readBytes(start, 45) == expected[:40] + bytes(5)
        machine.call("FrameDriver__drainQueueSlice")
        assert machine.cpu.a == 1 and machine.readWord("FrameDriver__runs") == 0
        assert machine.readBytes(start, 45) == expected

    def testDrainResumesPartialRunAfterRunAndByteLimits(self):
        machine = self._litBoard(VideoStandard.NTSC)
        start = machine.symbol("GraphicsDriver__screen") + 207
        lengths = [1] * 8 + [31, 2, 31]
        payload = bytes(range(sum(lengths)))
        machine.writeBytes(start, bytes([255]) * 82)
        machine.call("FrameDriver__beginPreparation")
        offset = 0
        for index, length in enumerate(lengths):
            address = start + offset + index
            machine.writeBytes("KernelRegisters__R4", address.to_bytes(2, "little"))
            machine.cpu.a = length
            machine.call("FrameDriver__admitRun")
            assert not machine.cpu.p & machine.cpu.CARRY
            offset += length
        machine.writeBytes("FrameDriver__payload", payload)
        machine.call("FrameDriver__prepareDrain")

        # Eight short runs, then 31 bytes and half of a two-byte run across a page.
        expected = bytearray([255] * 82)
        expected[:16:2] = payload[:8]
        machine.call("FrameDriver__drainQueueSlice")
        assert machine.cpu.a == 0 and machine.readWord("FrameDriver__runs") == 3
        assert machine.readBytes(start, 82) == expected

        expected[16:47] = payload[8:39]
        expected[48] = payload[39]
        machine.call("FrameDriver__drainQueueSlice")
        assert machine.cpu.a == 0 and machine.readWord("FrameDriver__runs") == 2
        assert machine.readBytes(start, 82) == expected

        expected[49] = payload[40]
        expected[51:82] = payload[41:]
        machine.call("FrameDriver__drainQueueSlice")
        assert machine.cpu.a == 1 and machine.readWord("FrameDriver__runs") == 0
        assert machine.readBytes(start, 82) == expected

    @MachineTestCase.cases(counts=((1, 255), (1, 256), (256, 1)))
    def testRunOverflowReturnsCarryWithoutReservingOrEncoding(self, counts):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginPreparation")
        machine.writePointer("KernelRegisters__R4", machine.symbol("GraphicsDriver__screen"))
        runs, used = counts
        # Force each limit independently, even a full descriptor queue with spare bytes.
        machine.writeWord("FrameDriver__runs", runs)
        machine.writeWord("FrameDriver__payloadBytes", used)
        machine.writeWord("FrameDriver__queueCost", 78 * runs)
        queue = {
            "FrameDriver__destination__lo": 256,
            "FrameDriver__destination__hi": 256,
            "FrameDriver__length": 256,
            "FrameDriver__payload": 256,
        }
        for field in queue:
            machine.writeBytes(field, bytes(range(256)))
        before = machine.captureMemory(queue)

        machine.cpu.a = 2
        machine.call("FrameDriver__admitRun")
        assert machine.cpu.p & machine.cpu.CARRY
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readWord("FrameDriver__runs") == runs
        assert machine.readWord("FrameDriver__payloadBytes") == used
        assert machine.readWord("FrameDriver__queueCost") == 78 * runs
        assert machine.captureMemory(queue) == before

    def testDrainRetainsOnlyFixedWorkAtAllowanceBoundary(self):
        # One run of two bytes adds 78 + 40 cycles. Fixed work alone must fit.
        for fixed, accepted, sealed, draining in (
            (3382, True, 3500, False),
            (3383, True, 3383, True),
            (3500, True, 3500, True),
            (3501, False, None, False),
        ):
            machine = self._litBoard(VideoStandard.NTSC)
            drain = machine.symbol("FrameDriver__DRAIN_BYTES_FLAG")
            machine.call("FrameDriver__beginPreparation")
            machine.writeWord("FrameDriver__cost", fixed)
            machine.writeBytes(
                "KernelRegisters__R4", (machine.symbol("GraphicsDriver__screen") + 256).to_bytes(2, "little")
            )
            machine.cpu.a = 2
            machine.call("FrameDriver__admitRun")
            machine.call("FrameDriver__submitPreparedFrame")
            assert machine.cpu.a == accepted
            assert machine.readByte("FrameDriver__ready") == accepted
            assert bool(machine.readByte("FrameDriver__pendingFlags") & drain) == draining
            if accepted:
                assert machine.readWord("FrameDriver__queueCost") == sealed

    @MachineTestCase.cases(standard=VideoStandard)
    def testSubmissionRequiresTheMatchingOpenQueue(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 0
        machine.call("FrameDriver__submitFrame", minimumRefreshes=3)
        assert machine.cpu.a == 1
        machine.commitFrame()

        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=3)
        assert machine.cpu.a == 1
        # Busy begin must leave the prior acceptance and spacing alone.
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__minimumFrameRefreshes") == 3
        for _ in range(2):
            machine.interrupt()
            assert machine.readByte("FrameDriver__ready") == 1
        machine.commitFrame()
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 0

        machine.call("FrameDriver__beginPlayfieldFrame", due=6)
        assert machine.cpu.a == 1
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__minimumFrameRefreshes") == 3
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 1
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 0
        machine.interrupt()
        machine.commitFrame()
        machine.call("FrameDriver__beginPlayerFrame", due=7)
        assert machine.cpu.a == 1
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__ready") == 0

    def testSubmissionSucceedsWhenVbiConsumesTheQueueBeforeReturn(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        assert machine.readWord("FrameDriver__budget") == 3500
        shown = machine.readByte("FrameDriver__shownRaster")
        interrupted = False

        def commitAtHandoff():
            nonlocal interrupted
            if not interrupted and machine.readByte("FrameDriver__ready"):
                interrupted = True
                # Inject a VBI without replacing the interrupted foreground PC.
                machine.data[0xD40B] = 124
                machine.data[0xD40F] = 0
                machine.cpu.nmi()

        machine.call("FrameDriver__submitFrame", beforeStep=commitAtHandoff, minimumRefreshes=0)
        assert interrupted
        assert machine.cpu.a == 1
        assert machine.readByte("FrameDriver__ready") == 0
        assert machine.readByte("FrameDriver__shownRaster") == shown ^ 1

    @MachineTestCase.cases(front=(0, 1))
    def testSynchronizationEntersAtFirstCopiedByteOrEmptyTail(self, front):
        machine = self.createMachine(LadyBugMachine)
        back = front ^ 1
        machine.writeByte("FrameDriver__shownRaster", front)
        source = machine.symbol(f"raster_bank_{front}")
        destination = machine.symbol(f"raster_bank_{back}")
        # Distinct data catches copying a front jump or overwriting an unused slot.
        data = bytes(index % 251 for index in range(550))
        machine.writeBytes(source, data)
        untouched = bytes([255]) * len(data)
        for counts in product(range(7), range(6), *([range(2)] * 4)):
            machine.writeBytes(f"RasterEngine__ownCounts{front}", counts)
            machine.writeBytes(f"RasterEngine__ownCounts{back}", (255,) * 6)
            machine.writeBytes(destination, untouched)
            expected = bytearray(untouched)
            for part, count in enumerate(counts):
                entry = machine.symbol(f"raster_own_entry_{back}_{part}") - destination
                tail = machine.symbol(f"raster_own_tail_{back}_{part}") - destination
                # Each load/store pair takes five bytes. Only nonempty lower rows add WSYNC.
                start = tail - 5 * count - (3 if part and count else 0)
                expected[entry + 1 : entry + 3] = (destination + start).to_bytes(2, "little")
                expected[start:tail] = data[start:tail]

            machine.call("RasterEngine__synchronize")
            assert machine.readBytes(destination, len(data)) == expected, counts
            assert machine.readBytes(source, len(data)) == data
            assert machine.readBytes(f"RasterEngine__ownCounts{back}", 6) == bytes(counts)

    @MachineTestCase.cases(scene=("TITLE", "TITLE_CREDIT", "BOARD", "INSTRUCTION", "CARD"))
    def testSynchronizationChargeCoversBothBanks(self, scene):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        name = "CARD_SYNCHRONIZATION_CYCLES" if scene == "CARD" else "SYNCHRONIZATION_CYCLES"
        charge = machine.symbol("FrameDriver__" + name)
        for bank in range(2):
            machine.writeByte("FrameDriver__shownRaster", bank)
            # Native calls include RTS. Include the caller's JSR as well.
            assert machine.call("RasterEngine__synchronize") + 6 <= charge

    def testCoordinatedFrameReservesPlayerBanksUntilCommit(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.readByte("FrameDriver__ready") == 1
        charge = machine.readWord("FrameDriver__cost")
        shown = machine.readByte("FrameDriver__shownRaster")

        machine.call("FrameDriver__beginPlayerFrame", due=2)
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__splitPublication") == 0
        assert machine.readWord("FrameDriver__cost") == charge
        assert machine.readByte("FrameDriver__playerPreparationState") == 0
        machine.commitFrame()
        assert machine.readByte("FrameDriver__shownRaster") == shown ^ 1
        machine.call("FrameDriver__beginPlayerFrame", due=2)
        assert machine.cpu.a == 1

    def testPlayfieldPublicationPreservesRasterWorkspace(self):
        machine = self._litBoard(VideoStandard.NTSC)
        workspace = machine.symbol("KernelScratch__drawing")
        fields = ("registers", "values", "planes", "old", "events", "current", "remaining")
        assert [machine.symbol("plan_" + field) - workspace for field in fields] == [0, 10, 20, 30, 34, 40, 44]

        # A sealed overlay can publish while the next Player plan owns all 48 bytes.
        clock = machine.readByte("VBIService__vblankClock")
        machine.call("FrameDriver__beginPlayfieldFrame", due=clock)
        machine.call("SoftSpriteDriver__submit", slot=0, image=0, x=32, y=16, overlay=17)
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 1
        slots = machine.readBytes("SoftSpriteDriver__state", 12)
        machine.call("FrameDriver__beginPlayerFrame", due=(clock + 2) & 255)
        assert machine.cpu.a == 1
        assert machine.readBytes("SoftSpriteDriver__state", 12) == slots
        plan = bytes(range(1, 49))
        machine.writeBytes(workspace, plan)
        machine.commitFrame()
        assert machine.readByte("overlay_shown_line") != 0
        assert machine.readBytes(workspace, 48) == plan

    def testPlayfieldCanCommitDuringRejectedPlayerPreparation(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginPlayfieldFrame", due=1)
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.readByte("FrameDriver__ready") == 1
        charge = machine.readWord("FrameDriver__queueCost")
        state = machine.readByte("FrameDriver__imageState")
        machine.call("FrameDriver__beginPlayerFrame", due=2)
        assert machine.cpu.a == 1
        assert machine.readWord("FrameDriver__cost") != charge
        assert machine.readWord("FrameDriver__queueCost") == charge
        machine.commitFrame()
        assert machine.readByte("FrameDriver__playfieldClock") == 1

        # Missing PF3 rejects the pose without reviving the published queue.
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__imageState") == state
        assert machine.readByte("FrameDriver__ready") == 0
        assert machine.readByte("FrameDriver__playerReady") == 0

    def testPendingPlayTransactionsKeepTheirSealedDeadlines(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginPlayfieldFrame", due=12)
        assert machine.cpu.a == 1
        boardCost = machine.readWord("FrameDriver__cost")
        machine.call("FrameDriver__beginPlayerFrame", due=11)
        assert machine.cpu.a == 0
        assert machine.readWord("FrameDriver__cost") == boardCost
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.readByte("FrameDriver__ready") == 1

        machine.call("FrameDriver__beginPlayerFrame", due=11)
        assert machine.cpu.a == 1
        machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=0)
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 1
        assert machine.readByte("FrameDriver__playerReady") == 1

        machine.call("FrameDriver__beginPlayfieldFrame", due=20)
        assert machine.cpu.a == 0
        machine.call("FrameDriver__beginPlayerFrame", due=21)
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__playfieldDue") == 12
        assert machine.readByte("FrameDriver__playerDue") == 11
        assert machine.readByte("FrameDriver__ready") == 1
        assert machine.readByte("FrameDriver__playerReady") == 1

    @MachineTestCase.cases(standard=VideoStandard)
    def testSpriteTransferSafetyAppliesOnlyToTheCoordinatedFrame(self, standard):
        machine = self._litBoard(standard)
        machine.call("FrameDriver__beginFrame")
        machine.call("SoftSpriteDriver__submit", slot=0, image=0, x=32, y=16)
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        assert machine.readByte("FrameDriver__pendingFlags") == 0
        machine.commitFrame()

        machine.call("FrameDriver__beginPlayfieldFrame", due=4)
        assert machine.cpu.a == 1
        machine.call("SoftSpriteDriver__submit", slot=0, image=0, x=34, y=16)
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 1
        machine.call("FrameDriver__beginPlayerFrame", due=3)
        assert machine.cpu.a == 1
        machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=0)
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 1
        # A color-only Player frame has no drawn PMG scanline, even over an active sprite.
        assert machine.readByte("FrameDriver__firstSafeLine") == 255
        assert machine.readByte("FrameDriver__ready") == 1

    @MachineTestCase.cases(standard=VideoStandard)
    def testPlayerCannotDrawIntoPlayfieldAcrossCommit(self, standard):
        machine = self._litBoard(standard)
        machine.call("FrameDriver__beginPlayfieldFrame", due=2)
        assert machine.cpu.a == 1
        machine.call("PlayerGraphicsDriver__setRetainedVisible", visible=0)
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 1
        assert machine.readWord("FrameDriver__payloadBytes") == 2
        machine.call("FrameDriver__beginPlayerFrame", due=3)
        assert machine.cpu.a == 1
        # VBI consumes the one visibility run. Neither draw may append before or after it.
        address = machine.symbol("GraphicsDriver__screen") + 320 + 3 * 40 + 7
        code = machine.readByte(address) ^ 128
        for pending in (1, 0):
            assert machine.readByte("FrameDriver__ready") == pending
            charge = machine.readWord("FrameDriver__cost")
            sealed = machine.readWord("FrameDriver__queueCost")
            payload = machine.readBytes("FrameDriver__payload", 256)
            machine.call("PlayerGraphicsDriver__setRetainedVisible", visible=0)
            machine.call("TileDriver__draw", band=0, column=7, row=3, code=code, decalHalf=255)
            assert machine.readWord("FrameDriver__runs") == pending
            assert machine.readWord("FrameDriver__payloadBytes") == 2 * pending
            assert machine.readBytes("FrameDriver__payload", 256) == payload
            assert machine.readWord("FrameDriver__cost") == charge
            assert machine.readWord("FrameDriver__queueCost") == sealed
            assert machine.readByte("FrameDriver__playfieldDue") == 2
            if pending:
                machine.interrupt()
        assert machine.readByte(address) != code
        machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=0)
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 1

    @MachineTestCase.cases(standard=VideoStandard)
    def testPlayfieldCannotDrawIntoPlayerAcrossCommit(self, standard):
        machine = self._litBoard(standard)
        machine.call("FrameDriver__beginPlayerFrame", due=2)
        assert machine.cpu.a == 1
        machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=0)
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 1
        machine.call("FrameDriver__beginPlayfieldFrame", due=3)
        assert machine.cpu.a == 1
        image = machine.readArrayByte("ImageSelectionAssets__LADYBUG_WALK", index=0)
        for pending in (1, 0):
            assert machine.readByte("FrameDriver__playerReady") == pending
            colors = machine.rasterColors()
            count = machine.readByte("PlayerGraphicsDriver__objectCount")
            machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF1", color=0)
            machine.call("PlayerGraphicsDriver__submit", image=image, x=32, line=96)
            assert machine.rasterColors() == colors
            assert machine.readByte("PlayerGraphicsDriver__objectCount") == count
            assert machine.readByte("FrameDriver__playerDue") == 2
            if pending:
                machine.interrupt()
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.cpu.a == 1

    @MachineTestCase.cases(shown=(0, 1))
    def testStagingIgnoresDisplayedCountsForActiveAndUnusedRows(self, shown):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.writeByte("FrameDriver__shownRaster", shown)
        machine.call("FrameDriver__beginFrame")
        # Poison only the displayed counts. Staging checks all six inactive rows.
        machine.writeBytes(f"RasterEngine__ownCounts{shown}", bytes([255]) * 6)
        counts = []

        def recordCount():
            counts.append(machine.readByte("PlayerRasterDriver__rowOwnCount"))

        machine.call("PlayerRasterDriver__stage", onEntry={"PlayerRasterDriver__prepareRowWindows": recordCount})
        assert counts == [6, 5, 1]
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")

    @MachineTestCase.cases(swap=(False, True), part=range(6))
    def testCoordinatedFrameRejectsOversizedPhysicalRows(self, swap, part):
        machine = self._litBoard(VideoStandard.NTSC)
        if swap:
            machine.call("FrameDriver__beginFrame")
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            machine.commitFrame()
        shown = machine.readByte("FrameDriver__shownRaster")
        # Only three bands are active. Synchronization still indexes all six rows.
        capacity = (6, 5, 1, 1, 1, 1)[part]
        machine.writeArrayByte(f"RasterEngine__ownCounts{shown ^ 1}", capacity + 1, index=part)
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == machine.readByte("FrameDriver__ready") == 0
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        machine.commitFrame()
        assert machine.readByte("FrameDriver__shownRaster") == shown

    def testPriorWindowKeepsTheTightestDynamicPlaneAcrossScans(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        # P1 tightens both P0 bounds. Ignore the retained P2 and an empty final plane.
        source = PlayerSpriteLayout(machine).pixels
        machine.writeByte("PlayerGraphicsDriver__objectCount", 4)
        machine.writeBytes("PlayerGraphicsDriver__objectPlayer", (0, 2, 1, 0))
        machine.writeBytes("PlayerGraphicsDriver__objectX", (200, 100, 40, 80))
        for index, lines in enumerate(((31, 40), (35, 36), (34, 37), ())):
            address = source + 16 * index
            machine.writeBytes(address, bytes(int(line in lines) for line in range(28, 44)))
            for field, value in (("Source", address), ("First", 28), ("Length", 16)):
                machine.writePointer(machine.symbol("PlayerGraphicsDriver__object" + field) + 2 * index, value)
        machine.call("PlayerRasterDriver__prepare")
        machine.writeByte("PlayerRasterDriver__playerPart", 1)
        machine.writeByte("PlayerRasterDriver__rowOwnCount", 0)
        machine.writeByte("PlayerRasterDriver__playerCount", 1)
        machine.writeByte("plan_registers", "PlayerRasterDriver__WINDOW_PRIOR")
        for blend, field, line, cycle in ((0, "Release", 34, 25), (32, "Deadline", 37, 19)):
            machine.writeByte("plan_values", blend)
            machine.call("PlayerRasterDriver__prepareRowWindows")
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
            assert machine.readByte(f"PlayerRasterDriver__row{field}Line") == line
            assert machine.readByte(f"PlayerRasterDriver__row{field}Cycle") == cycle

    @MachineTestCase.cases(first=(0, 15))
    def testPriorWindowFindsNearestOpaqueRowsAcrossBand(self, first):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        # Sparse pixels on either side of line 36, with an exclusive end of 256.
        source = PlayerSpriteLayout(machine).pixels
        pixels = bytearray(256 - first)
        for line in (first, 30, 40, 255):
            pixels[line - first] = 1
        machine.writeBytes(source, pixels)
        machine.writeByte("PlayerGraphicsDriver__objectCount", 1)
        machine.writeByte("PlayerGraphicsDriver__objectPlayer", 0)
        machine.writeByte("PlayerGraphicsDriver__objectX", 80)
        for field, value in (("Source", source), ("First", first), ("Length", len(pixels))):
            machine.writeBytes("PlayerGraphicsDriver__object" + field, value.to_bytes(2, "little"))
        machine.call("PlayerRasterDriver__prepare")
        machine.writeByte("PlayerRasterDriver__playerPart", 1)
        machine.writeByte("PlayerRasterDriver__rowOwnCount", 0)
        machine.writeByte("PlayerRasterDriver__playerCount", 1)
        machine.writeByte("plan_registers", "PlayerRasterDriver__WINDOW_PRIOR")
        for blend, field, expected in ((0, "Release", 30), (32, "Deadline", 40)):
            machine.writeByte("plan_values", blend)
            machine.call("PlayerRasterDriver__prepareRowWindows")
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
            assert machine.readByte(f"PlayerRasterDriver__row{field}Line") == expected

    def testSceneStoreTimingRequiresOnlyTheFifthSlotToUsePF3(self):
        machine = self.createMachine(LadyBugMachine)

        # Scene stores start at WSYNC. The ordinary window ends on the following line.
        def timing(bound, index):
            return tuple(
                machine.readArrayByte(f"PlayerRasterDriver__{bound}_{unit}", index=index) for unit in ("LINE", "CYCLE")
            )

        for index in range(5):
            assert timing("EARLIEST", index) >= (0, 105)
            assert (timing("LATEST", index) <= (1, 23)) == (index < 4)
        # Board, Card and Instructions share base line 35 and PF3 deadline 42.
        assert timing("LATEST", 4) <= (42 - 35, 23)

    @MachineTestCase.cases(
        scene=("BOARD", "CARD", "INSTRUCTION", "EXTRA", "SPECIAL"), swap=(False, True), target=(0xD018, 0xD119)
    )
    def testCoordinatedFifthStoreRequiresBothPF3AddressBytes(self, scene, swap, target):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        if swap:
            machine.call("FrameDriver__beginFrame")
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == 1
            machine.commitFrame()
        shown = machine.readByte("FrameDriver__shownRaster")
        assert shown == swap
        fifth = machine.symbol(f"raster_own_tail_{shown ^ 1}_1") - 2
        assert machine.readBytes(fifth, 2) == bytes((0x19, 0xD0))
        machine.writeBytes(fifth, target.to_bytes(2, "little"))
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == machine.readByte("FrameDriver__ready") == 0
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        machine.commitFrame()
        assert machine.readByte("FrameDriver__shownRaster") == shown

    @MachineTestCase.cases(sceneWrites=range(6))
    def testRasterAdmissionReportsWindowLimitsWithoutBlockingTheFrame(self, sceneWrites):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.writeByte("PlayerRasterDriver__playerPart", 1)
        machine.writeByte("PlayerRasterDriver__rowOwnCount", sceneWrites)
        machine.writeByte("PlayerRasterDriver__playerCount", 1)
        # The first dynamic store starts at WSYNC or follows the scene prefix.
        first, earliest, last, latest = (
            (35, 108, 35, 113),
            (36, 6, 36, 111),
            (36, 10, 37, 9),
            (36, 14, 37, 13),
            (36, 20, 37, 19),
            (36, 26, 37, 113),
        )[sceneWrites]
        machine.writeBytes("PlayerRasterDriver__rowReleaseLine", [first])
        machine.writeBytes("PlayerRasterDriver__rowDeadlineLine", [last])
        for release, deadline, accepted in (
            (earliest, latest, True),
            (earliest + 1, latest, False),
            (earliest, latest - 1, False),
        ):
            machine.writeArrayByte("PlayerRasterDriver__rowReleaseCycle", release, index=0)
            machine.writeArrayByte("PlayerRasterDriver__rowDeadlineCycle", deadline, index=0)
            machine.call("PlayerRasterDriver__admit")
            assert machine.cpu.a == accepted
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")

    def testAdmissionSelectsSceneBase(self):
        machine = self.createMachine(LadyBugMachine)
        for scene, base in (("TITLE", 205), ("BOARD", 221), ("CARD", 105), ("INSTRUCTION", 89)):
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
            # Row two has a distinct base in each scene. Its first unprefixed write is on that line.
            machine.writeByte("PlayerRasterDriver__playerPart", 2)
            machine.writeByte("PlayerRasterDriver__rowOwnCount", 0)
            machine.writeByte("PlayerRasterDriver__playerCount", 1)
            machine.writeByte("PlayerRasterDriver__rowReleaseLine", base)
            machine.writeByte("PlayerRasterDriver__rowReleaseCycle", 108)
            machine.writeByte("PlayerRasterDriver__rowDeadlineLine", base)
            machine.writeByte("PlayerRasterDriver__rowDeadlineCycle", 113)
            machine.call("PlayerRasterDriver__admit")
            assert machine.cpu.a == 1, scene

    def testAdmissionUsesLastTimingSlot(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        # Five scene stores followed by nine player stores reach the final timing slot.
        machine.writeByte("PlayerRasterDriver__playerPart", 1)
        machine.writeByte("PlayerRasterDriver__rowOwnCount", 5)
        machine.writeByte("PlayerRasterDriver__playerCount", 9)
        machine.writeBytes("PlayerRasterDriver__rowReleaseLine", bytes(9))
        machine.writeBytes("PlayerRasterDriver__rowDeadlineLine", [255] * 8 + [40])
        for deadline, accepted in ((15, True), (14, False)):
            machine.writeArrayByte("PlayerRasterDriver__rowDeadlineCycle", deadline, index=8)
            machine.call("PlayerRasterDriver__admit")
            assert machine.cpu.a == accepted

    def testEncoderBlocksFrameWhenRasterWindowIsMissed(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")

        image = machine.readByte("ImageSelectionAssets__LADYBUG_WALK")
        machine.call("PlayerGraphicsDriver__submit", image=image, x=32, line=96)

        def delayFirstWrite():
            if machine.readByte("PlayerRasterDriver__playerPart") == 2:
                # The PRIOR release follows one scene store on the bottom row.
                assert machine.readByte("PlayerRasterDriver__playerCount") == 1
                assert machine.readByte("PlayerRasterDriver__rowOwnCount") == 1
                machine.writeArrayByte("PlayerRasterDriver__rowReleaseLine", 223, index=0)

        machine.call(
            "FrameDriver__submitFrame", minimumRefreshes=0, onEntry={"PlayerRasterDriver__admit": delayFirstWrite}
        )
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readByte("FrameDriver__ready") == 0

        # Invalid construction stays blocked until scene reload. Busy work retries separately.
        machine.call("FrameDriver__beginFrame")
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        machine.call("FrameDriver__beginPlayfieldFrame", due=2)
        assert machine.cpu.a == 0
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")

    @MachineTestCase.cases(standard=VideoStandard, limit=(2, 4))
    def testLivePairMatchesRebuiltRowsInBothBanks(self, standard, limit):
        machine = self._litBoard(standard)
        machine.writeByte(machine.symbol("image_free_limit") + 1, limit)
        blend = "PlayerGraphicsDriver__submittedBlend"
        machine.writeBytes(blend, bytes([1]) * 6)
        middleOnly = bytes((0, 1, 0, 0, 0, 0))
        expectedCost = 250 + (2 * limit + 2) * 6
        # Populate both inactive programs, then reverse the planes' sort
        # order and change X. Force a normal rebuild of each identical pose
        # by invalidating the middle entry before its second staging.
        for index, pose in enumerate((0, 0, 4, 4, 0, 0)):
            machine.call("FrameDriver__beginPlayerFrame", due=machine.readByte("VBIService__vblankClock") + 1)
            assert machine.readBytes(blend, 6) == bytes(6)
            machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=1)
            image = machine.readArrayByte("ImageSelectionAssets__LADYBUG_WALK", index=pose)
            machine.call("PlayerGraphicsDriver__submit", image=image, x=32 + pose, line=96)
            assert machine.readBytes(blend, 6) == middleOnly
            shown = machine.readByte("FrameDriver__shownRaster")
            inactive = shown ^ 1
            front = machine.symbol(f"raster_bank_{shown}")
            back = machine.symbol(f"raster_bank_{inactive}")
            size = machine.symbol(f"raster_player_tail_{inactive}_2") - back
            original = machine.readBytes(front, size)
            entry = machine.symbol(f"raster_own_tail_{inactive}_1") + 1
            warm = index >= 2
            planned = []
            observe = {"PlayerRasterDriver__producePlayerRow": lambda: planned.append(True)}
            machine.writeWord("FrameDriver__cost", 250)
            cycles = machine.call("PlayerRasterDriver__stage", onEntry=observe)
            assert bool(planned) != warm
            assert machine.readBytes(blend, 6) == middleOnly
            assert machine.readWord("FrameDriver__cost") == expectedCost
            encoded = machine.readBytes(back, size)
            machine.writeByte(entry, machine.readByte(entry) ^ 1)
            machine.writeWord("FrameDriver__cost", 250)
            planned.clear()
            rebuilt = machine.call("PlayerRasterDriver__stage", onEntry=observe)
            assert planned and machine.readWord("FrameDriver__cost") == expectedCost
            assert machine.readBytes(blend, 6) == middleOnly
            assert machine.readBytes(back, size) == encoded
            assert machine.readBytes(front, size) == original
            if warm:
                assert cycles < rebuilt
            machine.call("FrameDriver__submitPlayerFrame")
            assert machine.cpu.a == 1
            machine.commitFrame()

    def testLivePairStagesBothEdgesAndPreservesDisplayedBank(self):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.writeByte(machine.symbol("image_free_limit") + 1, 2)
        # Preserve each bank's static status icons outside the moving spans.
        base = [machine.readBytes(f"PlayerGraphicsDriver__pixels{bank}", 512) for bank in (0, 1)]
        # Seed each bank, then move its own pair down, up, in place and out of reuse range.
        for index, line in enumerate((96, 96, 100, 100, 96, 96, 96, 96, 101, 101)):
            machine.call("FrameDriver__beginPlayerFrame", due=machine.readByte("VBIService__vblankClock") + 1)
            machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=1)
            image = machine.readArrayByte("ImageSelectionAssets__LADYBUG_WALK", index=(index % 3) * 4)
            machine.call("PlayerGraphicsDriver__submit", image=image, x=32 + index, line=line)
            shown = machine.readByte("PlayerGraphicsDriver__shownBank")
            back = shown ^ 1
            visible = {f"PlayerGraphicsDriver__pixels{shown}": 1024, f"raster_bank_{shown}": 550}
            before = machine.captureMemory(visible)
            expected = bytearray(base[back])
            for plane in range(2):
                source = machine.readPointer(machine.symbol("PlayerGraphicsDriver__objectSource") + 2 * plane)
                first = 256 * plane + machine.readByte("PlayerGraphicsDriver__objectFirst")
                expected[first : first + 16] = machine.readBytes(source, 16)

            general = []
            machine.call(
                "FrameDriver__submitPlayerFrame", onEntry={"PlayerRasterDriver__stage": lambda: general.append(True)}
            )
            assert machine.cpu.a and bool(general) == (index < 2 or index >= 8)
            assert machine.captureMemory(visible) == before
            assert machine.readBytes(f"PlayerGraphicsDriver__pixels{back}", 512) == expected
            top = machine.readPointer(machine.symbol(f"raster_own_tail_{back}_0") + 1)
            assert {machine.readByte(top + 5 * slot + 3) for slot in (1, 3)} == {0, 1}
            for slot in (1, 3):
                plane = machine.readByte(top + 5 * slot + 3)
                assert machine.readByte(top + 5 * slot + 1) == 80 + index
                assert machine.readByte(top + 5 * (slot + 1) + 3) == 0x12 + plane
                assert machine.readByte(top + 5 * (slot + 1) + 1) == machine.readArrayByte(
                    "PlayerGraphicsDriver__objectColor", index=plane
                )
            machine.commitFrame()

    def testLivePairMissLeavesInactiveBankAndChargeIntact(self):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.writeByte(machine.symbol("image_free_limit") + 1, 2)
        machine.call("FrameDriver__beginPlayerFrame", due=2)
        image = machine.readByte("ImageSelectionAssets__LADYBUG_WALK")
        machine.call("PlayerGraphicsDriver__submit", image=image, x=32, line=96)
        machine.call("PlayerRasterDriver__stage")
        machine.call("PlayerGraphicsDriver__stageInactiveBank")
        back = machine.readByte("FrameDriver__shownRaster") ^ 1
        entry = machine.symbol(f"raster_own_tail_{back}_0") + 1
        # Move both players so a premature operand write is observable.
        machine.writeBytes("PlayerGraphicsDriver__objectX", (100, 100))
        fields = {
            f"PlayerGraphicsDriver__pixels{back}": 1024,
            f"raster_bank_{back}": 550,
            "FrameDriver__cost__lo": 1,
            "FrameDriver__cost__hi": 1,
        }
        for address in (
            machine.symbol("PlayerGraphicsDriver__objectSource") + 1,
            machine.symbol("PlayerGraphicsDriver__objectSource") + 3,
            machine.symbol("PlayerGraphicsDriver__objectX") + 1,
            machine.symbol("PlayerGraphicsDriver__objectPlayer") + 1,
            machine.symbol("PlayerGraphicsDriver__submittedBlend") + 2,
            machine.symbol(f"RasterEngine__ownCounts{back}") + 1,
            entry,
            entry + 1,
        ):
            original = machine.readByte(address)
            machine.writeByte(address, original ^ 0x80)
            before = machine.captureMemory(fields)
            machine.call("PlayerGraphicsDriver__stagePair")
            assert not machine.cpu.p & machine.cpu.CARRY
            assert machine.captureMemory(fields) == before
            machine.writeByte(address, original)
        machine.call("PlayerGraphicsDriver__stagePair")
        assert machine.cpu.p & machine.cpu.CARRY

    @MachineTestCase.cases(change=("retained", "extent", "blend", "capacity", "target"))
    def testLivePairRechecksEligibilityBeforePatching(self, change):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginPlayerFrame", due=2)
        image = machine.readArrayByte("ImageSelectionAssets__LADYBUG_WALK", index=0)
        machine.call("PlayerGraphicsDriver__submit", image=image, x=32, line=96)
        machine.call("PlayerRasterDriver__stage")
        inactive = machine.readByte("FrameDriver__shownRaster") ^ 1
        if change == "retained":
            machine.writeByte(machine.symbol("image_free_limit") + 1, 2)
        elif change == "extent":
            # The submitted planes now reach the bottom DLI.
            machine.writeBytes("PlayerGraphicsDriver__objectFirst", (216, 0, 216, 0))
        elif change == "blend":
            machine.writeArrayByte("PlayerGraphicsDriver__submittedBlend", 1, index=2)
        elif change == "capacity":
            machine.writeArrayByte(f"RasterEngine__ownCounts{inactive}", 2, index=2)
        else:
            machine.writeByte(machine.symbol(f"raster_own_tail_{inactive}_1") - 2, 0x18)
        planned = []
        machine.call(
            "PlayerRasterDriver__stage", onEntry={"PlayerRasterDriver__producePlayerRow": lambda: planned.append(True)}
        )
        assert planned
        if change in ("capacity", "target"):
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")

    @MachineTestCase.cases(standard=VideoStandard, swap=(False, True), fault=("count", "order", "address"))
    def testLivePlayerRejectsUnsafeSceneSlots(self, standard, swap, fault):
        machine = self._litBoard(standard)

        def submitPlayer():
            machine.call("FrameDriver__beginPlayerFrame", due=machine.readByte("VBIService__vblankClock") + 1)
            assert machine.cpu.a == 1
            machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=1)
            machine.call("FrameDriver__submitPlayerFrame")
            return machine.cpu.a

        shown = machine.readByte("FrameDriver__shownRaster")
        if swap:
            assert submitPlayer()
            machine.commitFrame()
            shown ^= 1
        assert machine.readByte("FrameDriver__shownRaster") == shown
        inactive = shown ^ 1
        if fault == "count":
            # The lower board band has space for only one scene write.
            machine.writeArrayByte(f"RasterEngine__ownCounts{inactive}", 2, index=2)
        else:
            # Only PF3 can use the fifth slot. Check both bytes of the store address.
            fifth = machine.symbol(f"raster_own_tail_{inactive}_1") - 2
            assert machine.readBytes(fifth, 2) == bytes((0x19, 0xD0))
            if fault == "order":
                machine.writeByte(fifth - 5, 0x19)
                machine.writeByte(fifth, 0x18)
            else:
                machine.writeByte(fifth + 1, 0xD1)

        assert not submitPlayer()
        assert machine.readByte("FrameDriver__playerReady") == 0
        machine.commitFrame()
        assert machine.readByte("FrameDriver__shownRaster") == shown

    def testRasterWindowBoundsAcrossAllLinesAndPositions(self):
        machine = self.createMachine(LadyBugMachine)
        # R5 holds the candidate line and A the hardware X position.
        point = machine.symbol("KernelRegisters__R5")
        for release in (True, False):
            routine = "plan_release" if release else "plan_deadline"
            prefix = "PlayerRasterDriver__window" + ("Release" if release else "Deadline")
            lineAddress = machine.symbol(prefix + "Line")
            cycleAddress = machine.symbol(prefix + "Cycle")
            for prior in ((0 if release else 256 * 114 - 1), 127 * 114 + 55):
                oldLine, oldCycle = divmod(prior, 114)
                for line in range(256):
                    for x in range(256):
                        machine.data[point] = line
                        machine.cpu.a = x
                        machine.data[lineAddress] = oldLine
                        machine.data[cycleAddress] = oldCycle
                        machine.call(routine)
                        if release:
                            candidate = line * 114 + x // 2 + 5
                            overflow = candidate >= 256 * 114
                            assert bool(machine.cpu.p & machine.cpu.CARRY) == overflow, (line, x)
                            bound = prior if overflow else max(prior, candidate)
                        else:
                            bound = min(prior, line * 114 + max(0, x // 2 - 1))
                        assert (machine.data[lineAddress], machine.data[cycleAddress]) == divmod(bound, 114), (
                            routine,
                            line,
                            x,
                        )

    def testReleaseOverflowStopsBeforeReplacementDeadline(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        # Synthetic transition with the last old pixel too late to release this frame.
        machine.writeByte("PlayerGraphicsDriver__objectCount", 2)
        machine.writeBytes("PlayerGraphicsDriver__objectPlayer", (0, 0))
        machine.writeBytes("PlayerGraphicsDriver__objectFirstBand", (0, 1))
        machine.writeByte("PlayerGraphicsDriver__objectEndBand", 1)
        machine.writeByte("PlayerGraphicsDriver__objectX", 255)
        machine.writeByte("PlayerRasterDriver__playerPart", 1)
        machine.writeByte("PlayerRasterDriver__rowOwnCount", 0)
        machine.writeByte("PlayerRasterDriver__playerCount", 1)
        machine.writeByte("plan_registers", 0)
        machine.writeByte("plan_old", 0)
        machine.writeByte("plan_planes", 1)
        machine.writeBytes("PlayerRasterDriver__planeDrawn", (1, 1))
        machine.writeByte("PlayerRasterDriver__planeLastDrawn", 255)
        entered = []
        machine.call(
            "PlayerRasterDriver__prepareRowWindows",
            onEntry={
                "plan_release": lambda: entered.append("release"),
                "plan_deadline": lambda: entered.append("deadline"),
            },
        )
        assert entered == ["release"]
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")

    def testLivePlayerChecksFirstDynamicSlotAfterSceneWrites(self):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginPlayerFrame", due=2)
        assert machine.cpu.a == 1
        machine.writeByte("PlayerRasterDriver__playerPart", 2)
        machine.writeByte("PlayerRasterDriver__rowOwnCount", 1)
        machine.writeByte("PlayerRasterDriver__playerCount", 1)
        # The first dynamic write follows one scene store. Its window
        # can start at line 222 cycle 6 and must finish by cycle 111.
        machine.writeBytes("PlayerRasterDriver__rowReleaseLine", [222, 255])
        machine.writeBytes("PlayerRasterDriver__rowDeadlineLine", [222, 0])
        machine.writeBytes("PlayerRasterDriver__rowDeadlineCycle", [111, 0])
        for release, accepted in ((6, True), (7, False)):
            machine.writeBytes("PlayerRasterDriver__rowReleaseCycle", [release, 0])
            machine.call("PlayerRasterDriver__admit")
            assert machine.cpu.a == accepted

    def testInvalidPlayerOrBandRangeBlocksRasterStaging(self):
        for player, first, end in ((4, 0, 1), (0, 1, 1), (0, 2, 1), (0, 0, 255)):
            with self.subTest(player=player, first=first, end=end):
                machine = self.createMachine(LadyBugMachine)
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
                machine.call("FrameDriver__beginFrame")
                image = machine.readByte("ImageSelectionAssets__LADYBUG_WALK")
                machine.call("PlayerGraphicsDriver__submit", image=image, x=32, line=96)
                assert machine.readByte("PlayerGraphicsDriver__objectCount") == 2
                machine.writeByte("PlayerGraphicsDriver__objectPlayer", player)
                machine.writeByte("PlayerGraphicsDriver__objectFirstBand", first)
                machine.writeByte("PlayerGraphicsDriver__objectEndBand", end)
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                assert machine.readByte("FrameDriver__ready") == 0
                assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")

    @MachineTestCase.cases(delta=(-1, 1))
    def testInvalidBoardBandCountRejectsPlayerSubmission(self, delta):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        count = machine.readByte("PlayerGraphicsDriver__bandCount")
        machine.writeByte("PlayerGraphicsDriver__bandCount", count + delta)
        machine.call("FrameDriver__beginPlayerFrame", due=1)
        assert machine.cpu.a == 1
        machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=0)
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__playerReady") == 0
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__IDLE")

    @MachineTestCase.cases(
        scene=("TITLE", "TITLE_CREDIT", "BOARD", "CARD", "EXTRA", "SPECIAL", "INSTRUCTION"), delta=(-1, 1)
    )
    def testInvalidSceneBandCountBlocksBeforeRasterWrites(self, scene, delta):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        count = machine.readByte("PlayerGraphicsDriver__bandCount")
        machine.writeByte("PlayerGraphicsDriver__bandCount", count + delta)
        banks = {"raster_bank_0": 550, "raster_bank_1": 550}
        before = machine.captureMemory(banks)
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.readByte("FrameDriver__ready") == 0
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.captureMemory(banks) == before

    def testLiveDeadlinesAndCombinedAllowanceAtClockWrap(self):
        # The combined charge must fit strictly below the limit. Playfield wins ties.
        for boardDue, playerDue, charge, boardShown, playerShown in (
            (1, 1, 3499, False, False),
            (0, 1, 3499, True, False),
            (1, 0, 3499, False, True),
            (0, 0, 3499, True, True),
            (0, 0, 3500, True, False),
            (0, 0, 3501, True, False),
        ):
            with self.subTest(boardDue=boardDue, playerDue=playerDue, charge=charge):
                machine = self.createMachine(LadyBugMachine)
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
                machine.call("FrameDriver__beginPlayfieldFrame", due=boardDue)
                machine.call("FrameDriver__submitPlayfieldFrame")
                assert machine.readByte("FrameDriver__ready") == 1
                machine.call("FrameDriver__beginPlayerFrame", due=playerDue)
                machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=0)
                machine.call("FrameDriver__submitPlayerFrame")
                assert machine.cpu.a == 1
                playerCost = machine.readWord("FrameDriver__playerCost")
                machine.writeWord("FrameDriver__queueCost", charge - playerCost)
                machine.writeByte("VBIService__vblankClock", 255)
                raster = machine.readByte("FrameDriver__shownRaster")
                bank = machine.readByte("PlayerGraphicsDriver__shownBank")
                machine.interrupt()
                assert machine.readByte("FrameDriver__ready") == (not boardShown)
                assert machine.readByte("FrameDriver__playerReady") == (not playerShown)
                assert machine.readByte("FrameDriver__shownRaster") == raster ^ playerShown
                assert machine.readByte("PlayerGraphicsDriver__shownBank") == bank ^ playerShown
                assert machine.readByte(0xD407) == (0xD8, 0xF0)[bank ^ playerShown]
                machine.commitFrame()
                assert machine.readByte("FrameDriver__playerReady") == 0
                assert machine.readByte("FrameDriver__shownRaster") == raster ^ 1
                assert machine.readByte("PlayerGraphicsDriver__shownBank") == bank ^ 1
                assert machine.readByte(0xD407) == (0xD8, 0xF0)[bank ^ 1]

    def testCellDrainCompletesOnTheLastStoreForEveryQueueSize(self):
        machine = self.createMachine(LadyBugMachine)
        cells = machine.symbol("GraphicsDriver__screen")
        codes = bytes(range(1, 49))
        machine.writeWords("FrameDriver__cellAddress", tuple(range(cells, cells + len(codes))))
        machine.writeBytes("FrameDriver__cellCode", codes)
        for count in range(len(codes) + 1):
            with self.subTest(count=count):
                machine.writeBytes(cells, bytes(len(codes)))
                machine.writeByte("vbi_index", 7)
                machine.writeByte("FrameDriver__stores", count)
                machine.call("FrameDriver__prepareDrain")
                for start in range(0, max(1, count), 16):
                    machine.call("FrameDriver__drainCellSlice")
                    end = min(start + 16, count)
                    complete = end == count
                    assert machine.cpu.a == complete
                    assert machine.readByte("vbi_index") == (0 if complete else end)
                    assert machine.readByte("FrameDriver__stores") == (0 if complete else count)
                    assert machine.readBytes(cells, len(codes)) == codes[:end].ljust(len(codes), b"\0")

    def testSharedDrainResumesAndKeepsEachPublicationBoundary(self):
        for split in (False, True):
            with self.subTest(split=split):
                machine = self.createMachine(LadyBugMachine)
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
                machine.call("FrameDriver__beginFrame")
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                machine.commitFrame()
                shown = machine.readByte("FrameDriver__shownRaster")

                if split:
                    machine.call("FrameDriver__beginPlayfieldFrame", due=3)
                else:
                    machine.call("FrameDriver__beginFrame")
                # One 40-byte run and 17 screen cells need two slices each.
                glyphs = machine.symbol("GraphicsDriver__workingCharset") + 768
                cells = machine.symbol("GraphicsDriver__screen") + 384
                payload = bytes(range(1, 41))
                codes = bytes(range(80, 97))
                machine.writeBytes(glyphs, bytes(len(payload)))
                machine.writeBytes(cells, bytes(len(codes)))
                machine.writeBytes("KernelRegisters__R4", glyphs.to_bytes(2, "little"))
                machine.cpu.a = len(payload)
                machine.call("FrameDriver__admitRun")
                assert machine.readWord("FrameDriver__runs") == 1
                machine.writeBytes("FrameDriver__payload", payload)
                machine.writeWords("FrameDriver__cellAddress", tuple(range(cells, cells + len(codes))))
                machine.writeBytes("FrameDriver__cellCode", codes)
                machine.writeByte("FrameDriver__stores", len(codes))
                machine.writeWord("FrameDriver__budget", 1600)
                if not split:
                    machine.call("FrameDriver__stagePlayers")
                machine.call("FrameDriver__finalizeCells")
                machine.call("FrameDriver__submitPreparedFrame")
                assert machine.readByte("FrameDriver__ready") == 1

                if split:
                    machine.call("FrameDriver__beginPlayerFrame", due=3)
                    assert machine.cpu.a == 1
                    machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=0)
                    machine.call("FrameDriver__submitPlayerFrame")
                    assert machine.cpu.a == 1

                for copied, stored in ((32, 0), (40, 0), (40, 16), (40, 17)):
                    machine.interrupt()
                    assert machine.readBytes(glyphs, len(payload)) == payload[:copied].ljust(len(payload), b"\0")
                    assert machine.readBytes(cells, len(codes)) == codes[:stored].ljust(len(codes), b"\0")
                    pending = split or stored < len(codes)
                    assert machine.readByte("FrameDriver__ready") == pending
                    assert machine.readByte("FrameDriver__shownRaster") == shown ^ (not pending)

                if split:
                    assert machine.readByte("FrameDriver__playerReady") == 1
                    machine.commitFrame()
                    assert machine.readByte("FrameDriver__shownRaster") == shown ^ 1
                    assert machine.readByte("FrameDriver__playfieldClock") == 6
                    assert machine.readByte("FrameDriver__playerClock") == 6

    @MachineTestCase.cases(split=(False, True))
    def testPaletteBoundsBeforeRasterStaging(self, split):
        count = self.createMachine(LadyBugMachine).symbol("GraphicsDriver__Color__COUNT")
        for color in (*range(16, count + 1), 255):
            machine = self._litBoard(VideoStandard.NTSC)
            before = machine.rasterColors()
            if split:
                machine.call("FrameDriver__beginPlayerFrame", due=1)
                assert machine.cpu.a == 1
            else:
                machine.call("FrameDriver__beginFrame")
            machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=color)
            if split:
                machine.call("FrameDriver__submitPlayerFrame")
            else:
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == (color < count)
            if color >= count:
                assert machine.rasterColors() == before
                assert machine.readByte("FrameDriver__ready") == machine.readByte("FrameDriver__playerReady") == 0

    @MachineTestCase.cases(published=(False, True))
    def testBlockedPlayerSkipsStagingAndRestoresPlayfield(self, published):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginPlayfieldFrame", due=1)
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.readByte("FrameDriver__ready") == 1
        state = machine.readByte("FrameDriver__imageState")
        charge = machine.readWord("FrameDriver__queueCost")
        machine.call("FrameDriver__beginPlayerFrame", due=2)
        assert machine.cpu.a == 1
        image = machine.readByte("ImageSelectionAssets__LADYBUG_WALK")
        machine.call("PlayerGraphicsDriver__submit", image=image, x=32, line=96)
        for _ in range(2):
            machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=0)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        if published:
            machine.commitFrame()
        entered = []
        machine.call(
            "FrameDriver__submitPlayerFrame",
            onEntry={
                "PlayerRasterDriver__stage": lambda: entered.append("raster"),
                "PlayerGraphicsDriver__stageInactiveBank": lambda: entered.append("pixels"),
            },
        )
        assert machine.cpu.a == 0
        assert not entered
        assert machine.readByte("FrameDriver__imageState") == state
        assert (
            machine.readByte("FrameDriver__playerPreparationState") == machine.readByte("FrameDriver__playerReady") == 0
        )
        assert machine.readByte("FrameDriver__ready") == (not published)
        assert machine.readWord("FrameDriver__queueCost") == charge

    def testPlayerWriteLimitsFillEachBankReservation(self):
        machine = self.createMachine(LadyBugMachine)
        capacities = machine.readBytes("PlayerRasterDriver__ROW_STAGING_CAPACITY", 6)
        # Four position/color pairs plus PRIOR. Only the top row sets GRACTL.
        assert capacities == bytes((10, 9, 9, 9, 9, 9))
        for bank, part in product(range(2), range(6)):
            slots = machine.symbol(f"raster_player_slots_{bank}_{part}")
            tail = machine.symbol(f"raster_player_tail_{bank}_{part}")
            # Each load/store pair needs five bytes. DLI rows also need a WSYNC or JMP.
            assert slots + 5 * capacities[part] + (3 if part else 0) == tail

    @MachineTestCase.cases(bank=(0, 1), part=(1, 5))
    def testPlayerEntryBorrowsAcrossBankPages(self, bank, part):
        machine = self.createMachine(LadyBugMachine)
        machine.writeByte("FrameDriver__shownRaster", bank ^ 1)
        machine.writeByte("PlayerGraphicsDriver__bandCount", part + 1)
        machine.writeByte("PlayerRasterDriver__rowOwnCount", 0)
        entry = machine.symbol(f"raster_own_entry_{bank}_{part}") + 1
        jump = machine.symbol(f"raster_own_tail_{bank}_{part}") + 1
        tail = machine.symbol(f"raster_player_tail_{bank}_{part}")
        visible = machine.readBytes(f"raster_bank_{bank ^ 1}", 550)

        # Enter after admission with X = row and A = length. Both rows span a page.
        for count in range(10):
            length = 5 * count + (3 if count else 0)
            start = tail - length
            machine.writeByte("PlayerRasterDriver__playerPart", part)
            machine.writeByte("PlayerRasterDriver__playerCount", count)
            machine.writeByte(start - 1, 0xA5)
            machine.cpu.x = part
            machine.cpu.a = length
            machine.call("row_staging_length")
            assert machine.readPointer(entry) == machine.readPointer(jump) == start
            assert machine.readByte(start - 1) == 0xA5
            assert machine.readBytes(f"raster_bank_{bank ^ 1}", 550) == visible

    @MachineTestCase.cases(bank=(0, 1), occupied=(False, True))
    def testLastSceneRowBypassesOnlyEmptySlots(self, bank, occupied):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
        machine.writeByte("FrameDriver__shownRaster", bank ^ 1)
        machine.call("FrameDriver__beginFrame")
        visible = machine.readBytes(f"raster_bank_{bank ^ 1}", 550)
        entry = machine.symbol(f"raster_own_entry_{bank}_5")
        tail = machine.symbol(f"raster_own_tail_{bank}_5")
        player = machine.symbol(f"raster_player_tail_{bank}_5")
        # The jump operands are in the first page. The player target is not.
        machine.writeArrayByte(f"RasterEngine__ownCounts{bank}", int(occupied), index=5)
        machine.writePointer(entry + 1, tail - 8 if occupied else 0)
        machine.writePointer(tail + 1, 0)
        machine.call("PlayerRasterDriver__stage")
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        assert machine.readPointer(entry + 1) == (tail - 8 if occupied else player)
        assert machine.readPointer(tail + 1) == player
        assert machine.readBytes(f"raster_bank_{bank ^ 1}", 550) == visible

        if not occupied:
            # A bypass can target another page. Its low byte is not a scene slot.
            staged = machine.readBytes(f"raster_bank_{bank}", 550)
            machine.call("ColorDriver__set", part=5, register="GraphicsDriver__ColorRegister__PF0", color=0)
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
            assert machine.readBytes(f"raster_bank_{bank}", 550) == staged
            assert machine.readBytes(f"raster_bank_{bank ^ 1}", 550) == visible

    @MachineTestCase.cases(bank=(0, 1), part=(0, 1, 5))
    def testColorLookupPatchesOnlyTheMatchingImmediate(self, bank, part):
        machine = self.createMachine(LadyBugMachine)
        scene = "CARD" if part == 5 else "BOARD"
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        machine.writeByte("FrameDriver__shownRaster", bank ^ 1)
        machine.call("FrameDriver__beginFrame")
        visible = machine.readBytes(f"raster_bank_{bank ^ 1}", 550)
        tail = machine.symbol(f"raster_own_tail_{bank}_{part}")
        entry = machine.symbol(f"raster_own_entry_{bank}_{part}") + 1
        black = machine.readByte("ColorMap__NTSC")

        # Encode A/X/Y loads, WSYNC and stores independently of the driver's offsets.
        capacity = {0: 6, 1: 5, 5: 1}[part]
        for count in range(capacity + 1):
            for target in range(count + 1):  # One past the end means PF0 is absent.
                row = bytearray()
                values = []
                prefetch = min(3, count) if part else 0
                for index in range(prefetch):
                    values.append(len(row) + 1)
                    row.extend(((0xA9, 0xA2, 0xA0)[index], 255))
                if prefetch:
                    row.extend((0x8D, 0x0A, 0xD4))
                for index in range(count):
                    if index < prefetch:
                        store = (0x8D, 0x8E, 0x8C)[index]
                    else:
                        values.append(len(row) + 1)
                        row.extend((0xA9, 255))
                        store = 0x8D
                    row.extend((store, 0x16 if index == target else 0x17, 0xD0))

                start = tail - len(row)
                machine.writeBytes(entry, start.to_bytes(2, "little"))
                if row:
                    machine.writeBytes(start, row)
                machine.writeArrayByte(f"RasterEngine__ownCounts{bank}", count, index=part)
                machine.writeByte("FrameDriver__imageState", machine.symbol("FrameDriver__State__BUILDING"))
                machine.writeByte("FrameDriver__firstSafeLine", 255)
                machine.call("ColorDriver__set", part=part, register="GraphicsDriver__ColorRegister__PF0", color=0)
                if target == count:
                    assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
                else:
                    row[values[target]] = black
                    assert machine.readByte("FrameDriver__firstSafeLine") == (255 if part else 0)
                    machine.writeByte("FrameDriver__firstSafeLine", 255)
                    machine.call("ColorDriver__set", part=part, register="GraphicsDriver__ColorRegister__PF0", color=0)
                    assert machine.readByte("FrameDriver__firstSafeLine") == 255
                    assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
                if row:
                    assert machine.readBytes(start, len(row)) == row
                assert machine.readBytes(f"raster_bank_{bank ^ 1}", 550) == visible

    def testSplitPlayerRequiresOnePf3WriteBeforeSubmission(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        state = machine.readByte("FrameDriver__imageState")
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 0
        for registers in ((), ("PF1",), ("PF3", "PF3")):
            machine.call("FrameDriver__beginPlayerFrame", due=1)
            assert machine.cpu.a == 1
            for register in registers:
                machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__" + register, color=0)
            machine.call("FrameDriver__submitPlayerFrame")
            assert machine.cpu.a == 0
            assert machine.readByte("FrameDriver__playerReady") == 0
            assert machine.readByte("FrameDriver__playerPreparationState") == 0
            assert machine.readByte("FrameDriver__imageState") == state

    def testSplitPlayerAppliesPf3OnlyAtCommit(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        register = "GraphicsDriver__ColorRegister__PF3"
        before = machine.rasterColors()
        black = machine.readByte("ColorMap__NTSC")
        expected = [
            (bank, part, address, black if part == 1 and address == 0x19 else color)
            for bank, part, address, color in before
        ]
        assert expected != before

        machine.call("FrameDriver__beginPlayerFrame", due=1)
        assert machine.cpu.a == 1
        machine.call("ColorDriver__set", part=1, register=register, color=0)
        machine.call("ColorDriver__set", part=1, register=register, color=0)
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 0
        assert machine.rasterColors() == before

        machine.call("FrameDriver__beginPlayerFrame", due=2)
        assert machine.cpu.a == 1
        machine.call("ColorDriver__set", part=1, register=register, color=0)
        machine.call("FrameDriver__submitPlayerFrame")
        assert machine.cpu.a == 1
        shownRaster = machine.readByte("FrameDriver__shownRaster")
        machine.call("FrameDriver__beginPlayfieldFrame", due=1)
        machine.call("FrameDriver__submitPlayfieldFrame")
        assert machine.readByte("FrameDriver__ready") == 1
        machine.commitFrame()
        assert machine.readByte("FrameDriver__playfieldClock") == 1
        assert machine.readByte("FrameDriver__playerReady") == 1
        assert machine.readByte("FrameDriver__shownRaster") == shownRaster
        assert machine.rasterColors() == before
        machine.commitFrame()
        assert machine.readByte("FrameDriver__playerReady") == 0
        assert machine.readByte("FrameDriver__shownRaster") == shownRaster ^ 1
        assert machine.rasterColors() == expected

    @MachineTestCase.cases(standard=VideoStandard, scene=("TITLE", "BOARD"))
    def testCoordinatedOverlayHandoffWaitsForPublication(self, standard, scene):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        banks = [machine.symbol(f"PlayerGraphicsDriver__pixels{bank}") + 512 for bank in (0, 1)]
        display = machine.symbol("GraphicsDriver__displayList")
        # Include the last mutable mode byte at offset 12 on Title or 25 on Board.
        size = 13 if scene == "TITLE" else 26
        original = machine.readBytes(display, size)
        fields = {"overlay_active": 1, "overlay_front": 1, display: size, banks[0]: 512, banks[1]: 512}
        for visible in (True, True, False, False, True):
            before = machine.captureMemory(fields)
            machine.call("FrameDriver__beginFrame")
            if visible:
                for slot, image in enumerate((6, 21, 24, 48)):
                    machine.call(
                        "SoftSpriteDriver__submit", slot=slot, image=image, x=16 + slot * 32, y=8 * slot, overlay=17
                    )
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a
            assert machine.captureMemory(fields) == before
            machine.commitFrame()
            assert machine.readByte("overlay_active") == visible
            assert (machine.readBytes(display, size) != original) == visible
            pixels = machine.readBytes(banks[0], 512)
            assert any(pixels) == visible
            assert machine.readBytes(banks[1], 512) == pixels

    @MachineTestCase.cases(standard=VideoStandard)
    def testOverlayPublicationAndRetainedPlanes(self, standard):
        for image, planes in ((178, 1), (179, 2)):
            machine = self.createMachine(LadyBugMachine, standard=standard)
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
            machine.call("FrameDriver__beginFrame")
            machine.call("PlayerGraphicsDriver__submit", image=image, x=76, line=104)
            machine.call("PlayerGraphicsDriver__retain")
            banks = [machine.symbol(f"PlayerGraphicsDriver__pixels{bank}") + 512 for bank in (0, 1)]
            retained = machine.readBytes(banks[0], 512)
            assert any(retained[124:138]) and any(retained[380:394]) == (planes == 2)
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            machine.commitFrame()
            mask = bytes(b for b in machine.readBytes("SoftSpriteMasks__PIXELS", 8) for _ in range(2))
            color = machine.readArrayByte("ColorMap__NTSC", index=17)
            for visible in (False, True, False):
                before = machine.readBytes(banks[0], 512)
                machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock"))
                machine.call("PlayerGraphicsDriver__setRetainedVisible", visible=int(visible))
                for slot in range(3):
                    machine.call("SoftSpriteDriver__submit", slot=slot, image=0, x=16 + slot * 32, y=40, overlay=17)
                machine.call("FrameDriver__submitPlayfieldFrame")
                assert machine.cpu.a
                assert all(machine.readBytes(bank, 512) == before for bank in banks)
                machine.interrupt()
                machine.interrupt(True)
                expected = bytearray(retained if visible else bytes(512))
                for lane in range(planes if visible else 0, 2):
                    offset = 256 * lane + 122
                    expected[offset : offset + 16] = mask
                    assert machine.readByte(0xD014 + lane) == color
                # Equal Y can select either lane. Every available player must color a different slot.
                free = range(planes if visible else 0, 2)
                positions = {machine.readByte(0xD002 + lane) for lane in free}
                assert len(positions) == len(free) and positions <= {64, 96, 128}
                assert all(machine.readBytes(bank, 512) == expected for bank in banks)
                machine.interrupt(True)

    def testOverlayEventBanksShareOnePage(self):
        machine = self.createMachine(LadyBugMachine)
        first = machine.symbol("overlay_x2")
        # Two banks of five events per position or color table.
        for index, table in enumerate(("overlay_x2", "overlay_x3", "overlay_c2", "overlay_c3")):
            start = machine.symbol(table)
            assert start == first + index * 10, table
            assert (start + 9) >> 8 == first >> 8, table

    @MachineTestCase.cases(firstImage=(0, 48))
    def testOverlayMaskPagesAndExposedEdges(self, firstImage):
        machine = self._litBoard(VideoStandard.NTSC)
        banks = [machine.symbol(f"PlayerGraphicsDriver__pixels{bank}") + 512 for bank in (0, 1)]
        # Both lanes move by two and four scanlines in either direction.
        # Walk the entire mask sheet, including addresses that carry into the next page.
        # Each Board can cache four species of twelve poses.
        for image in range(firstImage, firstImage + 48):
            y = (40, 41, 43, 42)[image % 4]
            machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock"))
            for slot in range(2):
                machine.call("SoftSpriteDriver__submit", slot=slot, image=image, x=16 + slot * 32, y=y, overlay=17)
            machine.call("FrameDriver__submitPlayfieldFrame")
            assert machine.cpu.a, image
            machine.interrupt()
            plane = bytearray(256)
            line = 42 + 2 * y
            mask = machine.readBytes("SoftSpriteMasks__PIXELS", 8, index=image * 8)
            plane[line : line + 16] = bytes(pixel for pixel in mask for _ in range(2))
            for bank in banks:
                assert machine.readBytes(bank, 512) == plane * 2, image

    @MachineTestCase.cases(scene=("TITLE", "BOARD"))
    def testInactiveSpriteHistoryCannotChangeOverlaySelection(self, scene):
        for missing in range(4):
            plans = []
            for previous in (0, 25):
                machine = self.createMachine(LadyBugMachine)
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
                if scene == "TITLE":
                    machine.call("EasterEggDriver__prepare")
                machine.call("FrameDriver__beginFrame")
                machine.call("SoftSpriteDriver__submit", slot=missing, image=24, x=16, y=previous, overlay=17)
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                machine.commitFrame()

                if scene == "TITLE":
                    machine.call("FrameDriver__beginFrame")
                    machine.call("EasterEggDriver__draw", column=40, pose=0)
                else:
                    machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock"))
                for slot in range(4):
                    if slot != missing:
                        machine.call(
                            "SoftSpriteDriver__submit",
                            slot=slot,
                            image=24,
                            x=16 + 32 * slot,
                            y=8 * slot if scene == "TITLE" else 16,
                            overlay=17 + slot,
                        )
                if scene == "TITLE":
                    machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                else:
                    machine.call("FrameDriver__submitPlayfieldFrame")
                assert machine.cpu.a
                machine.commitFrame()
                lines = machine.readBytes("overlay_shown_line", 4)
                lanes = machine.readBytes("overlay_shown_lane", 4)
                assert not lines[missing]
                assert sum(map(bool, lines)) == (3 if scene == "TITLE" else 2)
                plans.append([(i, line, lanes[i]) for i, line in enumerate(lines) if line])
            assert plans[0] == plans[1], missing

    def testOverlayListChangesOnlyScheduledModeBits(self):
        machine = self.createMachine(LadyBugMachine)
        display = machine.symbol("GraphicsDriver__displayList")
        # The first mode-5 instruction loads a two-byte address. The last
        # playfield row keeps its original interrupt setting in every scene.
        for scene, first, last in (("TITLE", 4, 12), ("TITLE_CREDIT", 4, 12), ("BOARD", 14, 25)):
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
            original = machine.readBytes(display, machine.symbol("__DISPLAY_LIST_SIZE__"))
            offsets = [first, *range(first + 3, last + 1)]
            assert original[first] == 0x45 and all(original[i] == 5 for i in offsets[1:])
            machine.call("FrameDriver__beginFrame")
            machine.call("SoftSpriteDriver__submit", slot=0, image=24, x=16, y=0, overlay=17)
            for bits in range(1 << len(offsets)):
                # Exercise the list writer independently of the event limit.
                # No DLI runs while the synthetic plan is installed.
                machine.call("PlayerGraphicsDriver__planOverlays")
                expected = bytearray(original)
                for row, offset in enumerate(offsets):
                    if bits & (1 << row):
                        expected[offset] |= 0x80
                    machine.writeByte(machine.symbol("overlay_list") + row, expected[offset] & 0xBF)
                machine.call("PlayerGraphicsDriver__commitOverlays")
                assert machine.readBytes(display, len(original)) == expected, (scene, bits)
                machine.call("PlayerGraphicsDriver__stopOverlays")
                assert machine.readBytes(display, len(original)) == original, (scene, bits)
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            machine.commitFrame()

    def testOverlayRetirementClearsOnlyOccupiedSpansBeforeRestoringBody(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("PlayerGraphicsDriver__submit", image=179, x=76, line=104)
        machine.call("PlayerGraphicsDriver__retain")
        banks = [machine.symbol(f"PlayerGraphicsDriver__pixels{bank}") + 512 for bank in (0, 1)]
        body = machine.readBytes(banks[0], 512)
        assert any(body[124:138]) and any(body[380:394])
        # Slot 2 covers the hidden vegetable. Give unused pixels different
        # values in each bank to catch even a single extra clear.
        for lanes in product((None, 0, 1), repeat=4):
            lines = [0 if lane is None else line for lane, line in zip(lanes, (42, 58, 122, 186))]
            machine.writeBytes("overlay_shown_line", bytes(lines))
            machine.writeBytes("overlay_shown_lane", bytes(lane or 0 for lane in lanes))
            machine.writeByte("overlay_visible_planes", 0)
            machine.writeByte("overlay_active", 1)
            for i, bank in enumerate(banks):
                machine.writeBytes(bank, bytes([0xA5 + i]) * 512)
            machine.call("PlayerGraphicsDriver__stopOverlays")
            assert machine.readByte("overlay_active") == 0
            assert machine.readBytes("overlay_shown_line", 4) == bytes(4)
            assert machine.readByte("overlay_visible_planes") == 2
            for i, bank in enumerate(banks):
                expected = bytearray([0xA5 + i]) * 512
                for lane, line in zip(lanes, lines):
                    if lane is not None:
                        start = lane * 256 + line
                        expected[start : start + 16] = bytes(16)
                for start in (124, 380):
                    expected[start : start + 14] = body[start : start + 14]
                assert machine.readBytes(bank, 512) == expected, (lanes, i)

    def testTitleOverlayStopsAtFirstEasterEggLine(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        machine.call("EasterEggDriver__prepare")
        machine.call("FrameDriver__beginFrame")
        machine.call("EasterEggDriver__draw", column=40, pose=0)
        for slot, image in enumerate((48, 6, 21, 24)):
            machine.call("SoftSpriteDriver__submit", slot=slot, image=image, x=16 + slot * 32, y=8 * slot, overlay=17)
        machine.call("PlayerGraphicsDriver__planOverlays")
        assert machine.readBytes("overlay_line", 4) == bytes((36, 52, 68, 84))
        assert machine.readByte("overlay_pending_last") != 0xFF

        # Moving the last mask two scanlines lower would overwrite the green strips.
        for y, blocked in ((25, True), (24, False)):
            machine.call("SoftSpriteDriver__submit", slot=3, image=24, x=112, y=y, overlay=17)
            machine.call("PlayerGraphicsDriver__planOverlays")
            assert (machine.readByte("overlay_pending_last") == 0xFF) == blocked

        # An ordinary P3 image at the same line must retain exclusive ownership.
        source = machine.symbol("PlayerGraphicsDriver__objectSource") + 6
        machine.writeBytes(source, machine.symbol("PlayerSprites__DATA").to_bytes(2, "little"))
        machine.call("PlayerGraphicsDriver__planOverlays")
        assert machine.readByte("overlay_pending_last") == 0xFF

    def testOverlayRowBoundaries(self):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock"))
        for y in range(80):
            # A pair fills both players. Only an aligned pair leaves the next row free.
            following = (y // 8 + 1) * 8
            for slot, top in enumerate((y, y, following)):
                machine.call("SoftSpriteDriver__submit", slot=slot, image=0, x=16 + slot * 32, y=top, overlay=17)
            machine.call("PlayerGraphicsDriver__planOverlays")
            line = 42 + 2 * y
            third = 0 if y % 8 else 42 + 2 * following
            assert machine.readBytes("overlay_line", 4) == bytes((line, line, third, 0)), y
            assert set(machine.readBytes("overlay_lane", 2)) == {0, 1}

    @MachineTestCase.cases(standard=VideoStandard, scene=("TITLE", "BOARD"))
    def testOverlayDispatchResumesDisplayedSceneRow(self, standard, scene):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        machine.call("FrameDriver__beginFrame")
        for slot, image in enumerate((6, 21, 24, 48)):
            machine.call(
                "SoftSpriteDriver__submit", slot=slot, image=image, x=16 + slot * 32, y=8 * slot, overlay=17 + slot
            )
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a

        dispatch = machine.symbol("raster_dli_jump") + 1
        # Title inserts the chain before the prompt. Board inserts it after the header.
        part = 1 if scene == "TITLE" else 2
        machine.interrupt()
        bank = machine.readByte("FrameDriver__shownRaster")
        front = machine.readByte("overlay_front")
        assert machine.readByte("overlay_last") == front + 2
        for frame in range(1 if scene == "TITLE" else 3):
            if frame:
                # A Player-only flip must update the return target even when the plan stays put.
                machine.call("FrameDriver__beginPlayerFrame", due=machine.readByte("VBIService__vblankClock"))
                machine.call("ColorDriver__set", part=1, register="GraphicsDriver__ColorRegister__PF3", color=1)
                machine.call("FrameDriver__submitPlayerFrame")
                assert machine.cpu.a
                machine.interrupt()
                bank ^= 1
                assert machine.readByte("FrameDriver__shownRaster") == bank
                assert machine.readByte("overlay_front") == front
            # Single-line DMA starts player zero four pages above PMBASE.
            assert machine.readByte("PlayerGraphicsDriver__shownBank") == bank
            assert (machine.readByte(0xD407) + 4) * 256 == machine.symbol(f"PlayerGraphicsDriver__pixels{bank}")
            if scene == "BOARD":
                machine.interrupt(True)
            for _ in range(2):
                assert machine.readPointer(dispatch) == machine.symbol("overlay_irq")
                machine.interrupt(True)
            entry = machine.symbol(f"raster_own_entry_{bank}_{part}")
            assert machine.readPointer(dispatch) == machine.readPointer(entry + 1)
            machine.interrupt(True)

    def testOverlayPublicationWithFourChangesThenEmptyLanes(self):
        machine = self.createMachine(LadyBugMachine, standard=VideoStandard.NTSC)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("PlayerGraphicsDriver__submit", image=179, x=76, line=104)
        machine.call("PlayerGraphicsDriver__retain")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        machine.commitFrame()
        for visible in (True, False):
            front = machine.readByte("overlay_front")
            tables = [machine.symbol("overlay_" + field) + front for field in ("x2", "x3", "c2", "c3")]
            before = [machine.readBytes(table, 5) for table in tables]
            machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock"))
            machine.call("PlayerGraphicsDriver__setRetainedVisible", visible=int(visible))
            if visible:
                for slot, y in enumerate((24, 0, 16, 8)):
                    machine.call("SoftSpriteDriver__submit", slot=slot, image=0, x=16 + slot * 32, y=y, overlay=17)
            machine.call("FrameDriver__submitPlayfieldFrame")
            assert machine.cpu.a
            assert machine.readByte("overlay_front") == front
            assert [machine.readBytes(table, 5) for table in tables] == before
            machine.interrupt()
            assert machine.readByte("overlay_front") != front
            assert machine.readByte("overlay_last") - machine.readByte("overlay_front") == (4 if visible else 0)
            display = machine.symbol("GraphicsDriver__displayList")
            changes = [i for i in (14, *range(17, 26)) if machine.readByte(display + i) & 0x80]
            assert changes == ([14, 17, 18, 20] if visible else [])
            machine.interrupt(True)
            if not visible:
                assert machine.readBytes(0xD002, 2) == bytes(2)
                assert machine.readBytes(0xD014, 2) == bytes(2)
            dispatch = machine.symbol("raster_dli_jump") + 1
            for _ in changes:
                assert machine.readPointer(dispatch) == machine.symbol("overlay_irq")
                machine.interrupt(True)
            bank = machine.readByte("FrameDriver__shownRaster")
            assert machine.readPointer(dispatch) == machine.readPointer(
                machine.symbol(f"raster_own_entry_{bank}_2") + 1
            )
            machine.interrupt(True)

    def testOverlayColorRejectedBeforeSlotMutation(self):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginFrame")
        machine.call("SoftSpriteDriver__submit", slot=0, image=0, x=12, y=1, overlay=17)
        fields = {"overlay_color": 7, "overlay_image": 4, "SoftSpriteDriver__state": 12}
        before = machine.captureMemory(fields)
        machine.call(
            "SoftSpriteDriver__submit",
            slot=0,
            image=1,
            x=18,
            y=2,
            overlay=machine.symbol("GraphicsDriver__Color__COUNT"),
        )
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.captureMemory(fields) == before

    def testTileStripRejectsBeforeEitherRunAndFitsLastCell(self):
        machine = self._litBoard(VideoStandard.NTSC)
        machine.call("FrameDriver__beginPlayfieldFrame", due=2)
        shadow = machine.symbol("TileDriver__state")
        screen = machine.readPointer(shadow + 520)
        machine.writeBytes(shadow, bytes(440))
        codes = dict(above=1, left=2, innerLeft=3, center=4, innerRight=5, right=6)
        fields = {
            "TileDriver__state": 440,
            "FrameDriver__imageState": 1,
            "FrameDriver__length": 256,
            "FrameDriver__runs__lo": 1,
            "FrameDriver__runs__hi": 1,
            "FrameDriver__payloadBytes__lo": 1,
            "FrameDriver__payloadBytes__hi": 1,
            "FrameDriver__payload": 256,
        }
        for column, row, used, owned in (
            (1, 0, 0, None),
            (38, 0, 0, None),
            (37, 10, 0, None),
            (37, 9, 251, None),
            (37, 9, 0, 397),
            *((37, 9, 0, cell) for cell in range(435, 440)),
        ):
            machine.writeWord("FrameDriver__payloadBytes", used)
            if owned is not None:
                machine.writeByte(shadow + owned, 40)
            before = machine.captureMemory(fields)
            machine.call("TileDriver__drawStrip", column=column, row=row, **codes)
            assert not machine.cpu.a
            assert machine.captureMemory(fields) == before
            if owned is not None:
                machine.writeByte(shadow + owned, 0)
        machine.writeWord("FrameDriver__payloadBytes", 0)
        visible = machine.readBytes(screen, 440)
        machine.call("TileDriver__drawStrip", column=37, row=9, **codes)
        assert machine.cpu.a and machine.readWord("FrameDriver__runs") == 2
        assert machine.readBytes(screen, 440) == visible
        assert machine.readByte(shadow + 397) == 1
        assert machine.readBytes(shadow + 435, 5) == bytes((2, 3, 4, 5, 6))
        machine.call("FrameDriver__submitPlayfieldFrame")
        machine.commitFrame()
        assert machine.readByte(screen + 397) == 1
        assert machine.readBytes(screen + 435, 5) == bytes((2, 3, 4, 5, 6))

        # Descending addresses force one descriptor per byte, leaving exactly six bytes.
        machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock"))
        for index in range(250):
            machine.writeBytes("KernelRegisters__R4", (screen + 300 - index).to_bytes(2, "little"))
            machine.cpu.a = 1
            machine.call("FrameDriver__admitRun")
            assert not machine.cpu.p & machine.cpu.CARRY
            assert machine.cpu.x == index
        machine.writeBytes("FrameDriver__payload", bytes(range(250)))
        assert machine.readWord("FrameDriver__runs") == 250
        machine.call("TileDriver__drawStrip", column=2, row=0, **codes)
        assert machine.cpu.a and machine.readWord("FrameDriver__payloadBytes") == 256
        assert machine.readWord("FrameDriver__runs") == 252
        assert machine.readBytes("FrameDriver__length", 2, index=250) == bytes((1, 5))
        assert machine.readBytes("FrameDriver__payload", 256) == bytes(range(250)) + bytes(range(1, 7))

        before = machine.captureMemory(fields)
        machine.call("TileDriver__drawStrip", column=10, row=0, **codes)
        assert not machine.cpu.a
        assert machine.captureMemory(fields) == before

    def testSparseBoardGlyphRowsMatchFastComposition(self):
        machine = self._litBoard(VideoStandard.NTSC)
        for code in range(32):
            glyph = machine.readBytes("GraphicsDriver__workingCharset", 8, index=code * 8)
            if code >= 9 and (glyph[2] or glyph[7]):
                continue
            expected = bytearray(8)
            if code:
                expected[0] = glyph[0]
            if 3 <= code < 6:
                expected[5] = 2
            if 6 <= code < 9:
                expected[4] = 128
            assert glyph == expected, code

    def _litBoard(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        machine.commitFrame()
        return machine

    @staticmethod
    def _stageCells(machine, addresses):
        machine.call("FrameDriver__beginPreparation")
        machine.writeByte("FrameDriver__stores", len(addresses))
        machine.writeWord("FrameDriver__queueCost", 0x1FF)
        for index, address in enumerate(addresses):
            machine.writeArrayWord("FrameDriver__cellAddress", address, index=index)
            machine.writeArrayByte("FrameDriver__cellCode", 80 + index, index=index)
