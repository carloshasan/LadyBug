"""SceneLoaderIntegrationTests.py
LadyBug integration tests

Scene admission must preserve queued/open frames; blocked recovery is a separate scenario.

Ownership: Named contract scenarios, each with fresh state.
Dependencies: Linked artifacts and shared test support.
"""

import re

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class SceneLoaderIntegrationTests(MachineTestCase):
    @MachineTestCase.cases(standard=VideoStandard, scene=("TITLE", "TITLE_CREDIT"))
    def testTitlePreparesAllInsectPoses(self, standard, scene):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        poses = (6, 7, 8, 21, 22, 23, 24, 25, 26, 48, 49, 50)
        cache = machine.symbol("SoftSpriteDriver__cachePixels2")
        machine.writeBytes(cache, bytes([255]) * (24 * len(poses)))
        machine.writeByte("SoftSpriteDriver__prepare__image", 255)
        prepared = []
        machine.call(
            "SceneLoader__loadScene",
            scene="GraphicsDriver__Scene__" + scene,
            onEntry={"cache_prepare_fixed": lambda: prepared.append(machine.cpu.x)},
        )
        assert tuple(prepared) == poses
        assert machine.readByte("SoftSpriteDriver__prepare__image") == 255
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__IDLE")

        # Unshifted poses store two eight-byte columns followed by a blank column.
        for slot, image in enumerate(poses):
            pixels = machine.readBytes("SoftSprites__PIXELS", 16, index=image * 16)
            assert machine.readBytes(cache + slot * 24, 24) == pixels[::2] + pixels[1::2] + bytes(8), image

    @MachineTestCase.cases(standard=VideoStandard)
    def testOccupiedSceneEntriesTargetTheFirstActiveSlot(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        for scene in ("TITLE", "TITLE_CREDIT", "BOARD", "INSTRUCTION", "CARD", "EXTRA", "SPECIAL"):
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__IDLE")
            for bank in (0, 1):
                base = machine.symbol(f"raster_bank_{bank}")
                counts = machine.readBytes(f"RasterEngine__ownCounts{bank}", 6)
                assert counts[0] == 6, scene
                for part, count in enumerate(counts):
                    if not count:
                        continue
                    # Each write takes five bytes. Non-top rows also have a three-byte WSYNC.
                    tail = machine.symbol(f"raster_own_tail_{bank}_{part}")
                    start = tail - 5 * count - (3 if part else 0)
                    operand = base + machine.readArrayByte("RasterEngine__ENTRY_OPERAND", index=part)
                    assert operand == machine.symbol(f"raster_own_entry_{bank}_{part}") + 1
                    assert machine.readPointer(operand) == start, (scene, bank, part)
                    assert start >> 8 == base >> 8

    @MachineTestCase.cases(standard=VideoStandard)
    def testDecodedBandsFitPlayerRasterStorage(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        capacity = machine.symbol("RasterEngine__ROW_COUNT")
        for scene in ("TITLE", "TITLE_CREDIT", "BOARD", "INSTRUCTION", "CARD", "EXTRA", "SPECIAL"):
            # PMG submission marks blend bands before the planner validates the frame.
            machine.writeBytes("PlayerGraphicsDriver__bandOf", bytes([255]) * 256)
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__IDLE")
            count = machine.readByte("PlayerGraphicsDriver__bandCount")
            bands = machine.readBytes("PlayerGraphicsDriver__bandOf", 256)
            assert max(bands) < count <= capacity, scene
            assert bands == bytes(sorted(bands)), scene

    @MachineTestCase.cases(standard=VideoStandard)
    def testSpritesAndRecomposableTilesShareWorkingCharset(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        working = machine.symbol("GraphicsDriver__workingCharset")
        # TileState stores the charset after the map and two bands of geometry.
        charset = machine.address("TileDriver__state", offset=520 + 2 * 7)
        poolCount = charset + 3

        def check(spriteCharset, tileCharset, slots):
            assert machine.readPointer("SoftSpriteDriver__state") == spriteCharset, scene
            assert machine.readPointer(charset) == tileCharset, scene
            assert machine.readByte(poolCount) == slots, scene

        for scene in ("BOARD", "TITLE", "TITLE_CREDIT", "INSTRUCTION", "CARD", "EXTRA", "SPECIAL"):
            name = "GraphicsDriver__Scene__" + scene
            machine.call("SceneLoader__loadScene", scene=name)
            if scene == "BOARD":
                check(working, working, 40)
            elif scene in ("TITLE", "TITLE_CREDIT"):
                check(working, 0, 0)
                machine.call("EasterEggDriver__prepare")
                check(working, working, 36)
                machine.call("SceneLoader__loadScene", scene=name)
                check(working, 0, 0)
            else:
                check(0, working, 88 if scene in ("INSTRUCTION", "CARD") else 0)

    @MachineTestCase.cases(scene=("TITLE", "TITLE_CREDIT", "CARD", "EXTRA", "SPECIAL"), image=(0, 6))
    def testIndividualFixedImagePreparationRequiresInstruction(self, scene, image):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        before = machine.readBytes("SoftSpriteDriver__cachePixels2", 24)
        machine.call("SoftSpriteDriver__prepare", image=image)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readBytes("SoftSpriteDriver__cachePixels2", 24) == before

    @MachineTestCase.cases(invalid=(1, 6, 51, 255))
    def testInstructionAndTitleRestoreTheirOwnPixelsInTheSharedSlot(self, invalid):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        title = machine.readBytes("SoftSpriteDriver__cachePixels2", 24)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__INSTRUCTION")
        machine.call("SoftSpriteDriver__prepare", image=0)
        pixels = machine.readBytes("SoftSprites__PIXELS", 16)
        expected = pixels[::2] + pixels[1::2] + bytes(8)
        assert machine.readBytes("SoftSpriteDriver__cachePixels2", 24) == expected
        machine.call("SoftSpriteDriver__prepare", image=invalid)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readBytes("SoftSpriteDriver__cachePixels2", 24) == expected
        assert title != expected
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        assert machine.readBytes("SoftSpriteDriver__cachePixels2", 24) == title

    def testRewardTilesStaySharedUntilCardReload(self):
        machine = self.createMachine(LadyBugMachine)
        # TileState has a 520-byte map and 17 bytes of geometry including pool_first.
        poolCount = machine.address("TileDriver__state", offset=520 + 17)
        freeCount = poolCount + 1 + 88
        for scene in ("EXTRA", "SPECIAL"):
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
            assert machine.readByte(poolCount) == machine.readByte(freeCount) == 0, scene
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
            assert machine.readByte(poolCount) == machine.readByte(freeCount) == 88, scene

    @MachineTestCase.cases(scene=("EXTRA", "SPECIAL"))
    def testRewardMapChangesCannotReleaseSharedGlyphs(self, scene):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        playfield = machine.symbol("GraphicsDriver__screen") + 320
        charset = machine.readBytes("GraphicsDriver__workingCharset", 1024)

        # Both maps use a shared glyph in Card's writable range at this cell.
        cell = playfield + 7 * 40 + 17
        assert machine.readByte(cell) & 127 >= 40
        machine.call("FrameDriver__beginFrame")
        machine.call("TileDriver__draw", band=0, column=17, row=7, code=0, decalHalf=255)
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        machine.commitFrame()
        assert machine.readByte(cell) == 0

        # A decal on a different cell must still have no glyph to allocate.
        machine.call("FrameDriver__beginFrame")
        machine.call("TileDriver__draw", band=0, column=1, row=0, code=0, decalHalf=0)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readBytes("GraphicsDriver__workingCharset", 1024) == charset

        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("TileDriver__draw", band=0, column=1, row=0, code=0, decalHalf=0)
        assert machine.readByte(playfield + 1) == 40

    @MachineTestCase.cases(standard=VideoStandard, outgoing=("BOARD", "CARD"), incoming=("BOARD", "CARD", "TITLE"))
    def testLastStatusInterruptUsesOutgoingSceneUntilShutdown(self, standard, outgoing, incoming):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + outgoing)
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        machine.interrupt()
        assert machine.readByte("SceneLoader__displayDark") == 0
        for _ in range(machine.readByte("PlayerGraphicsDriver__bandCount") - 2):
            machine.interrupt(True)

        # Leave only the status DLI pending. Seed HPOSP0/1 so a skipped write is visible.
        machine.writeBytes(0xD000, bytes((111, 112)))
        positions = []

        def finishStatus():
            assert machine.readByte(0xD40E) == 0xC0
            resume = machine.cpu.pc
            machine.interrupt(True)
            machine.cpu.pc = resume
            positions.append(machine.readBytes(0xD000, 2))

        machine.call(
            "SceneLoader__loadScene",
            scene="GraphicsDriver__Scene__" + incoming,
            onEntry={"SceneLoader__resetScene": finishStatus},
        )
        assert positions == [bytes((56, 78))]

    def testUnknownScenesLeaveLitBoardUntouched(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        machine.commitFrame()
        assert machine.readByte("SceneLoader__displayDark") == 0
        # Exclude the native call stack and set the argument before each snapshot.
        spans = {0: 0x100, 0x200: 0xFE00}
        for scene in range(machine.symbol("GraphicsDriver__Scene__SPECIAL") + 1, 256):
            machine.writeByte("SceneLoader__loadScene__scene", scene)
            before = machine.captureMemory(spans)
            machine.call("SceneLoader__loadScene")
            assert machine.captureMemory(spans) == before, scene

    @MachineTestCase.cases(standard=VideoStandard)
    def testRejectsPendingEntriesWithoutMutation(self, standard):
        self.evidence = self._checkRejectedEntries(standard)

    @MachineTestCase.cases(standard=VideoStandard)
    def testBoardEntryIgnoresStaleSlotsAndScratch(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        capacity = machine.symbol("FrameDriver__CELL_CAPACITY")
        for field in ("cellAddress__lo", "cellAddress__hi", "cellCode"):
            machine.writeBytes("FrameDriver__" + field, bytes([0xA5]) * capacity)
        machine.writeByte("FrameDriver__stores", capacity)
        machine.writeBytes("KernelScratch__drawing", bytes([0xA5]) * 48)
        slots = machine.symbol("PlayerGraphicsDriver__OBJECT_CAPACITY")
        coverage = 3 * slots + 1
        assert (
            machine.symbol("PlayerGraphicsDriver__retained1") - machine.symbol("PlayerGraphicsDriver__retained0")
            == coverage
        )
        for bank in range(2):
            machine.writeBytes(f"PlayerGraphicsDriver__retained{bank}", bytes([0xA5]) * coverage)
        machine.writeByte("PlayerGraphicsDriver__objectCount", slots)
        machine.writeBytes("PlayerGraphicsDriver__objectColor", bytes([0xA5]) * slots)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        assert machine.readByte("FrameDriver__stores") == machine.readByte("PlayerGraphicsDriver__objectCount") == 0
        screen = machine.readBytes("GraphicsDriver__screen", 1280)
        machine.call("FrameDriver__beginFrame")
        # A one-plane vegetable must leave the unused P3 pixels and color clear.
        image = machine.readByte("ImageSelectionAssets__VEGETABLE")
        machine.call("PlayerGraphicsDriver__submit", image=image, x=76, line=104)
        assert machine.readByte("PlayerGraphicsDriver__objectCount") == 1
        machine.call("PlayerGraphicsDriver__retain")
        assert machine.readByte(0xD015) == 0
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        machine.commitFrame()
        assert machine.readBytes("GraphicsDriver__screen", 1280) == screen
        for bank in range(2):
            pixels = machine.readBytes(f"PlayerGraphicsDriver__pixels{bank}", 1024)
            assert any(pixels[512:768])
            # Only the static status strips survive outside the retained vegetable.
            for page in (0, 256):
                assert not any(pixels[page : page + 224])
                assert any(pixels[page + 224 : page + 231])
                assert not any(pixels[page + 231 : page + 256])
            assert pixels[768:] == bytes(256)

    @MachineTestCase.cases(shown=(0, 1), imageAndPlanes=(("VEGETABLE", 1), ("LADYBUG_WALK", 2)))
    def testRetainingBothBanksPreservesDisplayedBankThroughoutSetup(self, shown, imageAndPlanes):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.writeByte("PlayerGraphicsDriver__shownBank", shown)
        image, planes = imageAndPlanes
        machine.call(
            "PlayerGraphicsDriver__submit", image=machine.readByte("ImageSelectionAssets__" + image), x=76, line=104
        )
        assert machine.readByte("PlayerGraphicsDriver__objectCount") == planes
        displayed = []
        machine.call(
            "PlayerGraphicsDriver__retain",
            onEntry={"pm_selected": lambda: displayed.append(machine.readByte("PlayerGraphicsDriver__shownBank"))},
        )
        assert displayed == [shown, shown]
        assert machine.readByte("PlayerGraphicsDriver__shownBank") == shown
        assert machine.readByte("PlayerGraphicsDriver__objectCount") == 0
        countOffset = 3 * machine.symbol("PlayerGraphicsDriver__OBJECT_CAPACITY")
        for bank in range(2):
            assert machine.readArrayByte(f"PlayerGraphicsDriver__retained{bank}", index=countOffset) == 0
            pixels = machine.readBytes(f"PlayerGraphicsDriver__pixels{bank}", 1024)
            assert any(pixels[512:768])
            assert any(pixels[768:]) == (planes == 2)

    @MachineTestCase.cases(standard=VideoStandard)
    def testOnlyAcceptedSceneLoadReleasesRetainedPlayers(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        image = machine.readByte("ImageSelectionAssets__VEGETABLE")
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("PlayerGraphicsDriver__submit", image=image, x=76, line=104)
        machine.call("PlayerGraphicsDriver__retain")
        machine.call("PlayerGraphicsDriver__setRetainedVisible", visible=1)

        # An open frame rejects Card entry. P2/P3 must remain reserved across publication.
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        machine.commitFrame()
        assert machine.readBytes(0xD002, 2) == bytes((124, 124))
        machine.call("FrameDriver__beginFrame")
        for x in (32, 40, 48):
            machine.call("PlayerGraphicsDriver__submit", image=image, x=x, line=8)
        assert machine.readByte("PlayerGraphicsDriver__objectCount") == 2
        assert machine.readBytes("PlayerGraphicsDriver__objectPlayer", 2) == bytes((0, 1))
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")

        # Reload without retaining an image. Check all four positions before the status DLI.
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        for x in (32, 40, 48, 56):
            machine.call("PlayerGraphicsDriver__submit", image=image, x=x, line=8)
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        machine.interrupt()
        assert machine.readBytes(0xD000, 4) == bytes((80, 88, 96, 104))

        # Descriptor space remains, but the fifth overlapping image has no physical player.
        machine.call("FrameDriver__beginFrame")
        for x in (32, 40, 48, 56, 64):
            machine.call("PlayerGraphicsDriver__submit", image=image, x=x, line=8)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readByte("PlayerGraphicsDriver__objectCount") == 4
        assert machine.readBytes("PlayerGraphicsDriver__objectPlayer", 4) == bytes((0, 1, 2, 3))

    def testSceneRecoveryClearsCountsAndPreservesTransferStorage(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("FrameDriver__beginPlayfieldFrame", due=7)
        assert machine.cpu.a == 1
        machine.writeByte("FrameDriver__imageState", "FrameDriver__State__BLOCKED")
        machine.writeWord("FrameDriver__runs", 1)
        machine.writeWord("FrameDriver__payloadBytes", 40)
        machine.writeByte("FrameDriver__stores", 17)
        machine.writeByte("FrameDriver__pendingFlags", 128)
        start = machine.symbol("FrameDriver__payload")
        end = machine.symbol("FrameDriver__length") + 256
        assert end - start == 4 * 256
        sentinel = bytes([0xA5]) * (end - start)
        machine.writeBytes(start, sentinel)
        observed = []

        def checkQueue():
            assert machine.readByte(0xD40E) == 0x40
            assert machine.readByte(0xD400) == 0
            assert machine.readByte("SceneLoader__displayDark") == 1
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
            for field in (
                "ready",
                "playerReady",
                "playerPreparationState",
                "splitPublication",
                "pendingFlags",
                "stores",
            ):
                assert machine.readByte("FrameDriver__" + field) == 0, field
            assert machine.readWord("FrameDriver__runs") == 0
            assert machine.readWord("FrameDriver__payloadBytes") == 0
            observed.append(True)

        machine.call(
            "SceneLoader__loadScene",
            scene="GraphicsDriver__Scene__BOARD",
            onEntry={"SceneLoader__decodeResources": checkQueue},
        )
        assert observed == [True]
        assert machine.readBytes(start, len(sentinel)) == sentinel

    def testRejectsPendingPalPlayerWithoutMutation(self):
        self.evidence = self._checkRejectedEntries(VideoStandard.PAL, playerOnly=True)

    @MachineTestCase.cases(standard=VideoStandard)
    def testRejectsOpenEntriesWithoutMutation(self, standard):
        self.evidence = self._checkRejectedEntries(standard, building=True)

    @MachineTestCase.cases(standard=VideoStandard)
    def testBlockedEntriesRecover(self, standard):
        fixture, scenes, credit = self._queuedPicture(standard)
        card = fixture.symbol("GraphicsDriver__Scene__CARD")
        bases = {
            credit: fixture.symbol("GraphicsDriver__Scene__TITLE"),
            fixture.symbol("GraphicsDriver__Scene__EXTRA"): card,
            fixture.symbol("GraphicsDriver__Scene__SPECIAL"): card,
        }
        for scene in scenes:
            with self.subTest(scene=scene):
                machine, _, _ = self._queuedPicture(standard)
                reference = self.createMachine(LadyBugMachine, standard=standard)
                reference.call("SceneLoader__loadScene", scene=scene)
                # Stale cell lists must be ignored on the first publication after a reload.
                state = machine.symbol("SoftSpriteDriver__state")
                machine.writeBytes(state, bytes([0xA5]) * (machine.symbol("SoftSpriteDriver__cachePixels0") - state))
                # Poison the fully decoded charset so retained Title pixels cannot pass.
                expectedCharset = reference.readBytes("GraphicsDriver__workingCharset", 1024)
                machine.writeBytes("GraphicsDriver__workingCharset", (value ^ 0xFF for value in expectedCharset))
                machine.writeByte("FrameDriver__ready", 0)
                machine.writeByte("FrameDriver__imageState", "FrameDriver__State__BLOCKED")
                dispatch = machine.symbol("raster_dli_jump") + 1
                machine.writePointer(dispatch, 0xFFFF)
                machine.writeByte("PlayerGraphicsDriver__shownBank", 1)
                machine.writeByte(0xD407, 0xF0)
                machine.writePointer(0xD402, 0)
                machine.call("SceneLoader__loadScene", scene=scene)
                assert machine.readPointer(dispatch) == machine.symbol("raster_own_entry_0_1")
                assert machine.readPointer(0xD402) == machine.symbol("GraphicsDriver__displayList")
                assert machine.readByte("PlayerGraphicsDriver__shownBank") == 0
                assert machine.readByte(0xD407) == machine.readByte("PlayerGraphicsDriver__pages") == 0xD8
                assert machine.readByte(0xD40E) == 0xC0
                assert machine.readByte(0xD400) == 0
                assert machine.readByte("FrameDriver__ready") == 0
                assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__IDLE")
                assert machine.readByte("SceneLoader__displayDark") == 1
                assert machine.readByte("SceneLoader__baseScene") == bases.get(scene, scene)
                for name, size in (
                    ("GraphicsDriver__workingCharset", 1024),
                    ("GraphicsDriver__screen", 1280),
                    (
                        "GraphicsDriver__displayList",
                        (38 if scene in (machine.symbol("GraphicsDriver__Scene__TITLE"), credit) else 46),
                    ),
                ):
                    assert machine.readBytes(name, size) == reference.readBytes(name, size), name
                assert machine.rasterColors() == reference.rasterColors()
                machine.call("FrameDriver__beginFrame")
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                assert machine.readByte("FrameDriver__ready") == 1
                assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__ACCEPTED")
                machine.commitFrame()
                assert machine.readByte("SceneLoader__displayDark") == 0
                assert machine.readBytes("GraphicsDriver__screen", 1280) == reference.readBytes(
                    "GraphicsDriver__screen", 1280
                )
        self.evidence = dict(blocked_recoveries=len(scenes))

    def _checkRejectedEntries(self, standard, building=False, playerOnly=False):
        machine, scenes, credit = self._queuedPicture(standard)
        if building:
            machine.writeByte("FrameDriver__ready", 0)
            machine.call("FrameDriver__beginFrame")
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        if playerOnly:
            machine.writeByte("FrameDriver__ready", 0)
            machine.writeByte("FrameDriver__playerReady", 1)
        # Exclude only stack bytes written by native calls/returns.
        preserved = {0: 0x100, 0x200: 0xFE00}
        cycles = []
        for scene in scenes:
            with self.subTest(scene=scene):
                machine.writeByte("SceneLoader__loadScene__scene", scene)
                before = machine.captureMemory(preserved)
                cycles.append(machine.call("SceneLoader__loadScene"))
                assert machine.captureMemory(preserved) == before, "entry mutated memory"
        return dict(rejected=len(scenes), call_cycles=dict(min=min(cycles), max=max(cycles)))

    def _queuedPicture(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        names = machine.symbols
        # Publish the first real picture, then queue another while the scene is lit.
        machine.writeWord("Game__clock", 1)
        machine.call("Presentation__submit")
        assert machine.readByte("FrameDriver__ready") == 1
        machine.commitFrame()
        machine.writeWord("Game__clock", 3)
        machine.call("Presentation__submit")
        assert machine.readByte("FrameDriver__ready") == 1
        assert machine.readByte("SceneLoader__displayDark") == 0
        scenes = sorted({value for name, value in names.items() if re.fullmatch(r"GraphicsDriver__Scene__\w+", name)})
        credit = machine.symbol("GraphicsDriver__Scene__TITLE_CREDIT")
        scenes.remove(credit)
        scenes.insert(0, credit)

        return machine, scenes, credit
