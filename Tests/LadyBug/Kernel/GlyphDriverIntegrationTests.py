"""GlyphDriverIntegrationTests.py
LadyBug integration tests

Check glyph mask lifetime and preservation of software-image caches.

Native 6502 calls with seeded cache bytes. Covers
selected characters, shifts and row crossings, not physical video timing.

Ownership: Lady Bug glyph masks regression checks.
Dependencies: Existing build output and the native/emulator test helpers.
"""

import re
from itertools import product

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class GlyphDriverIntegrationTests(MachineTestCase):
    @staticmethod
    def _paint(machine, column, ink, row=0):
        machine.writeBytes("TileDriver__glyphScratch", bytes((ink, 255)) * 8)
        machine.call("TileDriver__compose", column=column, row=row, pf3=0)

    @staticmethod
    def _publish(machine):
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        machine.commitFrame()

    @MachineTestCase.cases(phase=("idle", "blocked", "sealed", "split", "player", "board"))
    def testEasterEggRequiresCoordinatedTitle(self, phase):
        machine = self.createMachine(LadyBugMachine)
        board = phase in ("player", "board")
        machine.call(
            "SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD" if board else "GraphicsDriver__Scene__TITLE"
        )
        if not board:
            machine.call("EasterEggDriver__prepare")
        if phase == "split":
            machine.call("FrameDriver__beginPlayfieldFrame", due=1)
        elif phase == "player":
            machine.call("FrameDriver__beginPlayerFrame", due=1)
        elif phase != "idle":
            machine.call("FrameDriver__beginFrame")
            image = machine.readByte("ImageSelectionAssets__LADYBUG_WALK")
            machine.call("PlayerGraphicsDriver__submit", image=image, x=14, line=158)
            if phase == "blocked":
                machine.call("SoftSpriteDriver__submit", slot=4, image=6, x=0, y=0)
            elif phase == "sealed":
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                assert machine.readByte("FrameDriver__ready") == 1

        def state():
            return (
                machine.readByte("FrameDriver__imageState"),
                machine.readWord("FrameDriver__budget"),
                machine.readByte("FrameDriver__ready"),
                machine.readByte("PlayerGraphicsDriver__objectCount"),
                machine.readWord("FrameDriver__payloadBytes"),
            )

        before = state()
        entered = []
        machine.call(
            "EasterEggDriver__draw",
            column=0,
            pose=0,
            onEntry={
                "PlayerGraphicsDriver__clearSubmissions": lambda: entered.append("clear"),
                "egg_submit_green_players": lambda: entered.append("players"),
                "tile_operation": lambda: entered.append("tile"),
            },
        )
        assert not entered
        assert state() == before

    @MachineTestCase.cases(standard=VideoStandard)
    def testEasterEggReplacesPlayersWithFourOrderedStrips(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        machine.call("EasterEggDriver__prepare")
        green = machine.readArrayByte("ColorMap__NTSC", index=machine.symbol("GraphicsDriver__Color__GREEN"))
        source = machine.symbol("SoftSpriteDriver__cachePixels4")
        for column, pose in product((0, 62, 126), range(3)):
            machine.call("FrameDriver__beginFrame")
            image = machine.readByte("ImageSelectionAssets__LADYBUG_WALK")
            machine.call("PlayerGraphicsDriver__submit", image=image, x=14, line=158)
            assert machine.readByte("PlayerGraphicsDriver__objectCount") == 2
            machine.call("EasterEggDriver__draw", column=column, pose=pose)
            assert machine.readByte("PlayerGraphicsDriver__objectCount") == 4
            assert machine.readBytes("PlayerGraphicsDriver__objectPlayer", 4) == bytes(range(4))
            assert machine.readBytes("PlayerGraphicsDriver__objectX", 4) == bytes(range(48 + column, 80 + column, 8))
            assert machine.readBytes("PlayerGraphicsDriver__objectColor", 4) == bytes([green]) * 4
            self._publish(machine)
            bank = machine.readByte("PlayerGraphicsDriver__shownBank")
            pixels = machine.symbol(f"PlayerGraphicsDriver__pixels{bank}")
            for strip in range(4):
                expected = machine.readBytes(source + 256 * pose + 64 * strip, 64)
                assert machine.readBytes(pixels + 256 * strip + 100, 64) == expected

    def testEasterEggStopsAtFirstFailedTile(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        machine.call("EasterEggDriver__prepare")
        machine.call("FrameDriver__beginFrame")
        machine.call("TileDriver__disableGlyphPool")
        tiles = []
        machine.call("EasterEggDriver__draw", column=0, pose=0, onEntry={"tile_operation": lambda: tiles.append(True)})
        assert machine.readWord("FrameDriver__budget") == 6000
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert len(tiles) == 1

    @MachineTestCase.cases(standard=VideoStandard)
    def testBusyFontDrawCannotReuseGlyphAfterVbi(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("GlyphDriver__draw", character=65, x=0, line=0, ink=1)
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.readByte("FrameDriver__ready") == 1

        # Publish as the busy guard returns. A prior glyph still occupies scratch.
        def publish():
            pc = machine.cpu.pc
            machine.interrupt()
            machine.cpu.pc = pc

        cells = []
        machine.call(
            "GlyphDriver__draw",
            character=66,
            x=4,
            line=0,
            ink=1,
            onEntry={"frame_return": publish, "GlyphDriver__prepareCell": lambda: cells.append(True)},
        )
        assert machine.readByte("FrameDriver__ready") == 0
        assert not cells
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__ACCEPTED")

    @MachineTestCase.cases(decal=(False, True))
    def testGlyphStopsPreparingCellsAfterRejectedComposition(self, decal):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("TileDriver__disableGlyphPool")
        calls = []
        observe = {
            "GlyphDriver__prepareCell": lambda: calls.append("prepare"),
            "TileDriver__compose": lambda: calls.append("compose"),
        }
        # Both placements span multiple rows and columns. The first cell needs a slot.
        if decal:
            machine.call("GlyphDriver__drawDecal", leftHalf=0, rightHalf=1, x=1, line=5, onEntry=observe)
        else:
            machine.call("GlyphDriver__draw", character=65, x=1, line=5, ink=1, onEntry=observe)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert calls == ["prepare", "compose"]
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 0 and machine.readByte("FrameDriver__ready") == 0

    @MachineTestCase.cases(characterAndInk=((255, 1), (65, 255)))
    def testInvalidFontDrawStopsBeforeComposition(self, characterAndInk):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("GlyphDriver__draw", character=65, x=0, line=0, ink=1)
        composed = []
        character, ink = characterAndInk
        machine.call(
            "GlyphDriver__draw",
            character=character,
            x=4,
            line=0,
            ink=ink,
            onEntry={"GlyphDriver__drawGlyph": lambda: composed.append(True)},
        )
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert not composed

    @MachineTestCase.cases(split=(False, True))
    def testTileOverflowStopsDependentWork(self, split):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("SoftSpriteDriver__prepare", image=0)
        machine.call("FrameDriver__beginFrame")
        for column in range(33):
            self._paint(machine, column, 1)
        self._publish(machine)

        # Repainting the 33rd visible glyph exceeds the 256-byte payload.
        if split:
            machine.call("FrameDriver__beginPlayfieldFrame", due=2)
        else:
            machine.call("FrameDriver__beginFrame")
        for column in range(33):
            self._paint(machine, column, 2)
        for slot in range(4):
            machine.call("SoftSpriteDriver__submit", slot=slot, image=0, x=24 * slot + 1, y=1)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        entered = []
        observe = {
            "PlayerRasterDriver__stage": lambda: entered.append("raster"),
            "SoftSpriteDriver__compose": lambda: entered.append("sprites"),
            "FrameDriver__finalizeCells": lambda: entered.append("cells"),
        }
        if split:
            machine.call("FrameDriver__submitPlayfieldFrame", onEntry=observe)
        else:
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0, onEntry=observe)
        assert machine.cpu.a == 0
        assert machine.readWord("FrameDriver__payloadBytes") == 256
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readByte("FrameDriver__ready") == 0
        assert machine.readByte("FrameDriver__stores") == 0
        assert not entered

    @MachineTestCase.cases(split=(False, True), shift=(0, 1))
    def testSpritesReadPendingBackgroundBeforePublication(self, split, shift):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("SoftSpriteDriver__prepare", image=0)
        screen = machine.symbol("GraphicsDriver__screen") + 320
        charset = machine.symbol("GraphicsDriver__workingCharset")

        def pixels(column):
            return machine.readBytes(charset + 8 * (machine.readByte(screen + column) & 127), 8)

        machine.call("FrameDriver__beginFrame")
        self._paint(machine, 0, 1)
        self._paint(machine, 4, 2)
        self._paint(machine, 8, 1)
        self._publish(machine)
        original = machine.readByte(screen)

        # The first insect must skip an unrelated pending glyph to find its new background.
        if split:
            machine.call("FrameDriver__beginPlayfieldFrame", due=2)
        else:
            machine.call("FrameDriver__beginFrame")
        self._paint(machine, 8, 3)
        self._paint(machine, 0, 2)
        for slot in range(2):
            machine.call("SoftSpriteDriver__submit", slot=slot, image=0, x=16 * slot + shift, y=shift)
        if split:
            machine.call("FrameDriver__submitPlayfieldFrame")
        else:
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        assert pixels(0) == bytes([1] * 8)
        assert pixels(8) == bytes([1] * 8)
        machine.commitFrame()
        assert pixels(0) == pixels(4) != bytes([2] * 8)
        assert pixels(8) == bytes([3] * 8)

        # Restoring the tile codes must not resend the previous frame's glyph pixels.
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        assert machine.readWord("FrameDriver__payloadBytes") == 0
        machine.commitFrame()
        assert machine.readByte(screen) == original
        assert pixels(0) == bytes([2] * 8)

    def testReleaseKeepsLiveSlotsAndRecoversOnlyTheOwningCell(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        screen = machine.symbol("GraphicsDriver__screen") + 320
        machine.call("FrameDriver__beginFrame")
        for column in range(6):
            self._paint(machine, column, 1)
        self._publish(machine)
        codes = machine.readBytes(screen, 6)

        machine.call("FrameDriver__beginFrame")
        # Keep two live slots, then recover the middle, last and first releases.
        for column, code in enumerate((codes[0], codes[1] | 128, 0, 0, 0, 0)):
            machine.call("TileDriver__draw", band=0, column=column, row=0, code=code, decalHalf=255)
        for column in (3, 5, 2):
            self._paint(machine, column, 2)
        self._publish(machine)
        assert machine.readBytes(screen, 6) == bytes((codes[0], codes[1] | 128, codes[2], codes[3], 0, codes[5]))

        machine.call("FrameDriver__beginFrame")
        for column in (6, 7, 8):
            self._paint(machine, column, 3)
        self._publish(machine)
        assert machine.readByte(screen + 6) == codes[4]
        assert len({code & 127 for code in machine.readBytes(screen, 9) if code}) == 8

    def testFullPendingGlyphPoolCompactsAcrossBothPageBoundaries(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__INSTRUCTION")
        machine.call("FrameDriver__beginFrame")

        def paint(cell, ink):
            row, column = divmod(cell, 40)
            self._paint(machine, column, ink, row)

        # Dark setup can write the full pool without the live queue's 256-byte limit.
        for cell in range(88):
            paint(cell, 1)
        codes = machine.readBytes("TileDriver__state", 88)
        assert len(set(codes)) == 88
        charset = machine.symbol("GraphicsDriver__workingCharset")
        for cell in range(88):
            paint(cell, cell + 2)
        cancelled = (0, 23, 55, 87)
        for cell in cancelled:
            paint(cell, 1)
        for code in codes:
            assert machine.readBytes(charset + 8 * code, 8) == bytes([1] * 8)
        self._publish(machine)
        for cell, code in enumerate(codes):
            ink = 1 if cell in cancelled else cell + 2
            assert machine.readBytes(charset + 8 * code, 8) == bytes([ink] * 8)

    def testPendingGlyphCancellationPreservesOtherChangesInOrder(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")

        machine.call("FrameDriver__beginFrame")
        for column in range(3):
            self._paint(machine, column, 1)
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        machine.commitFrame()
        codes = machine.readBytes(machine.symbol("GraphicsDriver__screen") + 320, 3)
        assert len(set(codes)) == 3
        glyphs = [machine.symbol("GraphicsDriver__workingCharset") + 8 * code for code in codes]

        machine.call("FrameDriver__beginFrame")
        for column in range(3):
            self._paint(machine, column, column + 2)
        self._paint(machine, 0, 2)  # Unchanged pending glyph.
        self._paint(machine, 1, 1)  # Cancel the middle change.
        self._paint(machine, 0, 5)  # Replace the first change after the third.
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        assert machine.readWord("FrameDriver__payloadBytes") == 16
        assert machine.readBytes("FrameDriver__payload", 16) == bytes([4] * 8 + [5] * 8)
        for address in glyphs:
            assert machine.readBytes(address, 8) == bytes([1] * 8)
        machine.commitFrame()
        for address, ink in zip(glyphs, (5, 1, 4)):
            assert machine.readBytes(address, 8) == bytes([ink] * 8)

    @MachineTestCase.cases(standard=VideoStandard)
    def testMixedTransfersKeepTheirOwnDestinations(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        # Allocate first so repainting this glyph requires a deferred charset transfer.
        self._paint(machine, 5, 1)
        self._publish(machine)

        cells = machine.symbol("GraphicsDriver__screen") + 320
        glyph = machine.symbol("GraphicsDriver__workingCharset") + 8 * (machine.readByte(cells + 5) & 127)
        bitmap = machine.readPointer(machine.symbol("TextDriver__state") + 240) + 7 * 40
        original = machine.readBytes(bitmap, 240)
        code = machine.readByte(cells + 3)
        machine.call("FrameDriver__beginFrame")
        machine.call("TextDriver__draw", character=65, x=0, line=7, ink=3)
        machine.call("TileDriver__draw", band=0, column=3, row=0, code=code ^ 128, decalHalf=255)
        self._paint(machine, 5, 170)
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 1
        expected = machine.readBytes("TextDriver__state", 240)
        assert expected != original
        assert machine.readBytes(bitmap, 240) == original
        assert machine.readByte(cells + 3) == code
        assert machine.readBytes(glyph, 8) == bytes([1]) * 8

        machine.commitFrame()
        assert machine.readBytes(bitmap, 240) == expected
        assert machine.readByte(cells + 3) == code ^ 128
        assert machine.readBytes(glyph, 8) == bytes([170]) * 8

    @MachineTestCase.cases(path=("direct", "queued", "rejectThird"))
    def testBitmapRowsCrossFontPageAndPreserveAcceptedShadow(self, path):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        if path != "direct":
            self._publish(machine)
            machine.call("FrameDriver__beginFrame")

        # Give A six distinct rows across a page regardless of linked font placement.
        glyph = (machine.symbol("BitmapFont__PIXELS") | 255) - 4
        machine.writeByte(machine.symbol("BitmapFont__LOW") + 65 - 32, glyph & 255)
        machine.writeByte(machine.symbol("BitmapFont__HIGH") + 65 - 32, glyph >> 8)
        pixels = bytes(range(1, 13))
        machine.writeBytes(glyph, pixels)
        shadow = machine.symbol("TextDriver__state")
        screen = machine.readPointer(shadow + 240) + 7 * 40
        machine.writeBytes(shadow, bytes(240))
        machine.writeBytes(screen, bytes(240))
        if path == "rejectThird":
            machine.writeWord("FrameDriver__payloadBytes", 252)

        machine.call("TextDriver__draw", character=65, x=0, line=7, ink=3)
        expected = bytearray(240)
        for row in range(2 if path == "rejectThird" else 6):
            expected[row * 40 : row * 40 + 2] = pixels[row * 2 : row * 2 + 2]
        assert machine.readBytes(shadow, 240) == expected
        if path == "rejectThird":
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
            assert machine.readBytes(machine.symbol("FrameDriver__payload") + 252, 4) == pixels[:4]
            assert machine.readBytes(screen, 240) == bytes(240)
            return

        machine.call("TextDriver__draw", character=65, x=0, line=7, ink=3)
        assert machine.readWord("FrameDriver__payloadBytes") == (12 if path == "queued" else 0)
        if path == "queued":
            assert machine.readBytes(screen, 240) == bytes(240)
            self._publish(machine)
        assert machine.readBytes(screen, 240) == expected

    @MachineTestCase.cases(placement=((156, 7, 0), (0, 6, 0), (0, 8, 0), (155, 7, 255)))
    def testBitmapTextRejectsInvalidGeometryAndInsufficientSpaceBeforeChangingShadow(self, placement):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        self._publish(machine)
        machine.call("FrameDriver__beginFrame")
        machine.writeBytes("TextDriver__state", bytes(240))
        before = machine.readBytes("GraphicsDriver__screen", 1280)
        x, line, used = placement
        machine.writeWord("FrameDriver__payloadBytes", used)
        machine.call("TextDriver__draw", character=65, x=x, line=line, ink=3)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert machine.readWord("FrameDriver__payloadBytes") == used
        assert machine.readBytes("TextDriver__state", 240) == bytes(240)
        assert machine.readBytes("GraphicsDriver__screen", 1280) == before

    @MachineTestCase.cases(queued=(False, True), text=(False, True))
    def testScreenBoundsProtectAdjacentMemory(self, queued, text):
        # Last valid bitmap base accounts for seven leading lines and six font rows.
        screen = self.artifacts.symbols["GraphicsDriver__screen"]
        end = screen + 1280
        last = end - 13 * 40 if text else end - 1
        for base in (screen - 1, screen, last, last + 1):
            machine = self.createMachine(LadyBugMachine)
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
            if queued:
                machine.call("FrameDriver__beginFrame")
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                machine.commitFrame()
                machine.call("FrameDriver__beginFrame")

            # The loaded address follows the driver's shadow in each record.
            state = machine.symbol("TextDriver__state" if text else "TileDriver__state")
            size = 240 if text else 520
            machine.writeBytes(state + size, base.to_bytes(2, "little"))
            machine.writeBytes(state, bytes(size))
            before = machine.readBytes(screen - 1, 1282)
            if text:
                machine.call("TextDriver__draw", character=65, x=155, line=7, ink=3)
            else:
                machine.call("TileDriver__draw", band=0, column=0, row=0, code=3, decalHalf=255)

            if base < screen or base > last:
                assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
                assert machine.readWord("FrameDriver__runs") == 0
                assert machine.readBytes(state, size) == bytes(size)
                assert machine.readBytes(screen - 1, 1282) == before
                continue

            assert machine.readBytes(state, size) != bytes(size)
            if text:
                used = machine.readWord("FrameDriver__payloadBytes")
                assert (used > 0) == queued
                machine.call("TextDriver__draw", character=65, x=155, line=7, ink=3)
                assert machine.readWord("FrameDriver__payloadBytes") == used
            if queued:
                assert machine.readBytes(screen - 1, 1282) == before
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                assert machine.cpu.a == 1
                machine.commitFrame()
            if text:
                for row in range(6):
                    offset = row * 40 + 38
                    assert machine.readBytes(base + 280 + offset, 2) == machine.readBytes(state + offset, 2)
            else:
                assert machine.readByte(base) == 3
            assert machine.readByte(end) == before[-1]

    @MachineTestCase.cases(standard=VideoStandard, scene=("TITLE", "TITLE_CREDIT"))
    def testEasterEggGlyphPoolIsLimitedToIdleTitleGlyphs(self, standard, scene):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        title = "GraphicsDriver__Scene__" + scene
        blocked = machine.symbol("FrameDriver__State__BLOCKED")
        machine.call("SceneLoader__loadScene", scene=title)
        machine.call("EasterEggDriver__prepare")

        # The saved logo follows both sprite planes and covers Title rows 4–7.
        background = machine.address("SoftSpriteDriver__cachePixels4", offset=1536)
        assert machine.readBytes(background, 4 * 40) == machine.tileMapBytes("Title")[4 * 40 : 8 * 40]

        # Allocate every idle glyph between the logo and the insect banks.
        machine.call("FrameDriver__beginFrame")
        for column in range(36):
            self._paint(machine, column, 3)
        self._publish(machine)
        screen = machine.address("GraphicsDriver__screen", offset=8 * 40)
        codes = machine.readBytes(screen, 36)
        assert sorted(code & 127 for code in codes) == list(range(44, 80))

        machine.call("FrameDriver__beginFrame")
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        self._paint(machine, 36, 3)
        assert machine.readByte("FrameDriver__imageState") == blocked

        # Refill first so exhaustion cannot hide a pool left enabled on ordinary Title.
        machine.call("SceneLoader__loadScene", scene=title)
        machine.call("EasterEggDriver__prepare")
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        machine.call("FrameDriver__beginFrame")
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        self._paint(machine, 0, 3)
        assert machine.readByte("FrameDriver__imageState") == blocked

    @MachineTestCase.cases(standard=VideoStandard)
    def testEasterEggPreservesLogoUntilEachCoordinatedPublication(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        interval = 4 if standard == VideoStandard.PAL else 5
        machine.writeByte("EasterEggPresenter__deck", 0x21)  # Easter egg, then ordinary title.
        machine.advanceGame(ticks=1)
        machine.call("TitlePresenter__submit", entering=True)
        assert machine.cpu.a == 1
        machine.commitFrame()

        # The four logo rows start at row 4. Compare against the unshifted
        # artwork and original logo, independently of glyph allocation order.
        cache = machine.symbol("SoftSpriteDriver__cachePixels4")
        white = machine.readBytes(cache + 768, 768)
        logo = machine.readBytes(cache + 1536, 160)
        screen = machine.readPointer(machine.symbol("TileDriver__state") + 520) + 160
        charset = machine.symbol("GraphicsDriver__workingCharset")

        def pixels(codes):
            return [machine.readBytes(charset + 8 * (code & 127), 8) for code in codes]

        background = pixels(logo)
        # The Easter egg shares the 450-tick title. Its three walking poses
        # begin at offsets 0, 7 and 14 of each 22-refresh stride.
        for elapsed in range(0, 450, interval):
            if elapsed:
                machine.advanceGame(ticks=interval)
                machine.call("TitlePresenter__submit", entering=False)
                assert machine.cpu.a == 1
                for _ in range(interval - 1):
                    machine.interrupt()
                    assert machine.readByte("FrameDriver__ready") == 1
                assert machine.readBytes(screen, 160) == codes
                assert pixels(codes) == shown
                machine.commitFrame()
            assert machine.readByte("FrameDriver__minimumFrameRefreshes") == interval
            codes = machine.readBytes(screen, 160)
            shown = pixels(codes)
            strides, phase = divmod(elapsed, 22)
            pose = min(phase // 7, 2)
            x = 126 - 6 * strides - 2 * pose
            assert machine.readByte("EasterEggDriver__draw__column") == x
            assert machine.readByte("EasterEggDriver__draw__pose") == pose
            expected = list(map(bytearray, background))
            covered = set()
            for y in range(32):
                for dx in range(32):
                    ink = white[256 * pose + 8 * y + dx // 4] >> (6 - 2 * (dx % 4)) & 3
                    if ink:
                        cell = 40 * (y // 8) + (x + dx) // 4
                        covered.add(cell)
                        shift = 6 - 2 * ((x + dx) % 4)
                        row = expected[cell][y % 8]
                        expected[cell][y % 8] = (row & ~(3 << shift)) | (ink << shift)
            assert shown == expected, elapsed
            for cell, code in enumerate(codes):
                if cell in covered:
                    assert 128 + 44 <= code < 128 + 80
                else:
                    assert code == logo[cell]

        assert 0 < x <= 6
        machine.call("EasterEggPresenter__enter")
        assert machine.readByte("EasterEggPresenter__minimumRefreshes") == 0

    @staticmethod
    def _overlay(background, foreground):
        # Select the foreground only for nontransparent two-bit pixels.
        return sum((foreground & pair) or (background & pair) for pair in (3, 12, 48, 192))

    def testDecalMasksPreserveTransparentPixels(self):
        machine = self.createMachine(LadyBugMachine)
        masks = machine.readBytes("TileDriver__BACKGROUND_MASK", 256)
        for foreground, mask in enumerate(masks):
            for background in range(256):
                assert (background & mask) | foreground == self._overlay(background, foreground)

    def testDecalCoverageFollowsShiftedPixelsAcrossBothBoundaries(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
        halves = []
        for index in (0, 1):
            address = machine.readArrayByte("Decals__HALF_LOW", index=index)
            address |= machine.readArrayByte("Decals__HALF_HIGH", index=index) << 8
            halves.append(machine.readBytes(address, 8))
        for x in range(4):
            machine.call("FrameDriver__beginFrame")
            planes = []
            machine.call(
                "GlyphDriver__drawDecal",
                leftHalf=0,
                rightHalf=1,
                x=x,
                line=5,
                onEntry={
                    "GlyphDriver__drawGlyph": lambda: planes.append(machine.readBytes("KernelScratch__drawing", 48))
                },
            )
            ink = b"".join(((left * 256 + right) << (8 - 2 * x)).to_bytes(3, "big") for left, right in zip(*halves))
            mask = bytes(sum(pair for pair in (3, 12, 48, 192) if byte & pair) for byte in ink)
            assert planes == [ink + mask]

    def testPackedDecalsBlendBeforePublicationWithoutBorrowingGlyphScratch(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        charset = machine.symbol("GraphicsDriver__workingCharset")
        cell = machine.symbol("GraphicsDriver__screen") + 320 + 5 * 40 + 19
        base = bytes((0, 85, 170, 255, 27, 228, 57, 147))
        machine.writeBytes(charset + 8, base)
        scratch = bytes(range(16))
        machine.writeBytes("TileDriver__glyphScratch", scratch)
        for decal in range(100):
            source = machine.readArrayByte("Decals__HALF_LOW", index=decal)
            source |= machine.readArrayByte("Decals__HALF_HIGH", index=decal) << 8
            art = machine.readBytes(source, 8)
            expected = bytes(self._overlay(b, a) for b, a in zip(base, art))
            machine.call("FrameDriver__beginFrame")
            if decal == 1:
                # Reclaim the same visible slot during this frame.
                machine.call("TileDriver__draw", band=0, column=19, row=5, code=1, decalHalf=255)
            machine.call("TileDriver__draw", band=0, column=19, row=5, code=1, decalHalf=decal)
            assert machine.readBytes("TileDriver__glyphScratch", 16) == scratch
            if decal:
                assert machine.readBytes(visible, 8) == previous
            self._publish(machine)
            code = machine.readByte(cell)
            assert code >> 7 == bool(machine.readByte(source + 8))
            visible = charset + 8 * (code & 127)
            assert machine.readBytes(visible, 8) == expected, decal
            previous = expected

    @MachineTestCase.cases(standard=VideoStandard)
    def testBlankBoardDecalPreservesVisibleGlyphUntilCommit(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        machine.commitFrame()
        charset = machine.symbol("GraphicsDriver__workingCharset")
        cell = machine.symbol("GraphicsDriver__screen") + 320 + 5 * 40 + 19
        # Direct decal copies rely on board character zero being blank.
        assert machine.readBytes(charset, 8) == bytes(8)
        for decal in (0, 1):
            code = machine.readByte(cell)
            visible = charset + 8 * (code & 127)
            before = machine.readBytes(visible, 8)
            source = machine.readArrayByte("Decals__HALF_LOW", index=decal)
            source |= machine.readArrayByte("Decals__HALF_HIGH", index=decal) << 8
            expected = machine.readBytes(source, 8)
            assert expected != before
            machine.call("FrameDriver__beginFrame")
            machine.call("TileDriver__draw", band=0, column=19, row=5, code=0, decalHalf=decal)
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == 1
            assert machine.readByte(cell) == code
            assert machine.readBytes(visible, 8) == before
            machine.commitFrame()
            updated = machine.readByte(cell)
            assert updated >> 7 == bool(machine.readByte(source + 8))
            assert machine.readBytes(charset + 8 * (updated & 127), 8) == expected

    @MachineTestCase.cases(scene=("INSTRUCTION", "CARD", "EXTRA", "SPECIAL"))
    def testDisabledSpritesRejectEvenTheTopRowAfterBoard(self, scene):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        machine.call("FrameDriver__beginFrame")
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        slots = self._spriteSlots(machine)
        # An aligned, mapped pose would otherwise pass the fixed-image checks.
        machine.call("SoftSpriteDriver__submit", slot=0, image=6, x=8, y=0)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert self._spriteSlots(machine) == slots
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == machine.readByte("FrameDriver__ready") == 0

    @MachineTestCase.cases(scene=("TITLE", "TITLE_CREDIT"))
    def testTitleRejectsInstructionImageBeforeChangingSlots(self, scene):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        machine.call("FrameDriver__beginFrame")
        machine.call("SoftSpriteDriver__submit", slot=0, image=6, x=8, y=8)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        slots = self._spriteSlots(machine)
        machine.call("SoftSpriteDriver__submit", slot=3, image=0, x=32, y=0)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert self._spriteSlots(machine) == slots
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == machine.readByte("FrameDriver__ready") == 0

    @MachineTestCase.cases(scene=("TITLE", "BOARD"), standard=VideoStandard)
    def testSpriteSelectionKeepsTheRequestedSlot(self, scene, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        machine.call("FrameDriver__beginFrame")
        # The slot, image and cache index differ. Submit out of order to expose a misplaced active bit.
        active = machine.symbol("SoftSpriteDriver__state") + 3
        images = bytearray([0xFF] * 4)
        colors = bytearray([0xA5] * 7)
        machine.writeBytes("overlay_image", bytes(images))
        machine.writeBytes("overlay_color", bytes(colors))
        mask = 0
        for slot, image in ((3, 6), (1, 21), (0, 24), (2, 48)):
            color = 17 + slot
            machine.call("SoftSpriteDriver__submit", slot=slot, image=image, x=8 + 24 * slot, y=1 + slot, overlay=color)
            images[slot] = image
            colors[1 + slot] = machine.readArrayByte("ColorMap__NTSC", index=color)
            assert machine.readBytes("overlay_image", 4) == images
            assert machine.readBytes("overlay_color", 7) == colors
            mask |= 1 << slot
            assert machine.readByte(active) == mask
        assert machine.readBytes(active + 1, 8) == bytes((8, 32, 56, 80, 1, 2, 3, 4))

    @MachineTestCase.cases(scene=("TITLE", "TITLE_CREDIT", "BOARD"))
    def testSpriteViewportEndsAtLastCompleteGlyph(self, scene):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
        machine.call("FrameDriver__beginFrame")
        last = 80 if scene == "BOARD" else 56
        machine.call("SoftSpriteDriver__submit", slot=0, image=6, x=8, y=last)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
        slots = self._spriteSlots(machine)
        machine.call("SoftSpriteDriver__submit", slot=1, image=6, x=8, y=last + 1)
        assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
        assert self._spriteSlots(machine) == slots

    @MachineTestCase.cases(x=(151, 152, 153))
    def testSpriteFitsLastTwoColumnsAtBottomEdge(self, x):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("SoftSpriteDriver__prepare", image=0)
        machine.call("FrameDriver__beginFrame")
        machine.call("SoftSpriteDriver__submit", slot=0, image=0, x=x, y=80)
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        if x > 152:
            assert machine.cpu.a == machine.readByte("FrameDriver__ready") == 0
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
            return
        assert machine.cpu.a == 1
        screen = machine.symbol("GraphicsDriver__screen") + 320
        end = screen + 11 * 40
        count = machine.readByte("FrameDriver__stores")
        addresses = machine.readWords("FrameDriver__cellAddress", count)
        assert list(addresses) == list(range(end - (3 if x == 151 else 2), end))
        machine.commitFrame()

    def testCacheCopyBranchStaysOnPage(self):
        machine = self.createMachine(LadyBugMachine)
        loop = machine.symbol("cache_store_pixels")
        end = machine.symbol("cache_store_done")
        # A taken BPL compares its target with the PC after the instruction.
        assert 0 < end - loop <= 128
        assert machine.readBytes(end - 2, 2) == bytes((0x10, (loop - end) & 255))
        assert loop >> 8 == end >> 8

    @MachineTestCase.cases(first=(0, 48))
    def testBoardCacheMatchesEverySourceAlignment(self, first):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        for image in range(first, first + 48, 12):
            machine.call("SoftSpriteDriver__prepare", image=image)

        # Compute each alignment directly from the original 16-bit rows.
        for pose in range(48):
            image = first + pose
            assert machine.readArrayByte("SoftSpriteDriver__poseIndex", index=image) == pose
            source = machine.readBytes("SoftSprites__PIXELS", 16, index=image * 16)
            rows = [int.from_bytes(source[i : i + 2], "big") for i in range(0, 16, 2)]
            for shift in range(4):
                slot = 4 * pose + shift
                address = machine.readArrayByte("shift_address_low", index=slot)
                address |= machine.readArrayByte("shift_address_high", index=slot) << 8
                aligned = [(row << (8 - 2 * shift)).to_bytes(3, "big") for row in rows]
                expected = bytes(row[column] for column in range(3) for row in aligned)
                assert machine.readBytes(address, 24) == expected, (image, shift)

    def testAnyBoardPoseLoadsItsWholeSpecies(self):
        # Request species out of order so image IDs differ from cache slots.
        for first, offset in product((0, 48), range(12)):
            machine = self.createMachine(LadyBugMachine)
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
            directory = bytearray([255] * 96)
            for slot, base in enumerate((first + 36, first, first + 24, first + 12)):
                machine.call("SoftSpriteDriver__prepare", image=base + offset)
                directory[base : base + 12] = bytes(range(slot * 12, slot * 12 + 12))
                assert machine.readBytes("SoftSpriteDriver__poseIndex", 96) == directory, (base, offset)

            # A full cache still accepts every pose without allocating another bank.
            machine.call("FrameDriver__beginFrame")
            for image in range(first, first + 48):
                machine.call("SoftSpriteDriver__submit", slot=0, image=image, x=0, y=0)
                assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
                for part in ("Low", "High"):
                    expected = machine.readArrayByte("shift_address_" + part.lower(), index=4 * directory[image])
                    assert machine.readByte("SoftSpriteDriver__selectedPixel" + part) == expected, image
            assert machine.readBytes("SoftSpriteDriver__poseIndex", 96) == directory

    def testBoardPreparationLeavesSlotsAloneAndRetainsCachedPoses(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.writeByte("SoftSpriteDriver__submit__image", 42)
        machine.writeByte("SoftSpriteDriver__submit__slot", 3)
        slots = self._spriteSlots(machine)
        # Repeated images share a species bank. Include both ends of the directory.
        for image in (0, 11, 12, 24, 95, 0):
            machine.call("SoftSpriteDriver__prepare", image=image)
        assert self._spriteSlots(machine) == slots
        assert machine.readByte("SoftSpriteDriver__submit__image") == 42
        assert machine.readByte("SoftSpriteDriver__submit__slot") == 3
        directory = machine.readBytes("SoftSpriteDriver__poseIndex", 96)
        assert sorted(pose for pose in directory if pose != 255) == list(range(48))
        assert [directory[i] for i in (0, 11, 12, 24, 95)] == [0, 11, 12, 24, 47]
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        assert machine.readBytes("SoftSpriteDriver__poseIndex", 96) == directory

    def testInvalidBoardImageIsRejectedBeforeCacheAccess(self):
        for image in (96, 144, 255):
            machine = self.createMachine(LadyBugMachine)
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
            slots = self._spriteSlots(machine)
            directory = machine.readBytes("SoftSpriteDriver__poseIndex", 96)
            machine.call("SoftSpriteDriver__prepare", image=image)
            assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BLOCKED")
            assert machine.readByte("SoftSpriteDriver__cacheState") == 1
            assert machine.readBytes("SoftSpriteDriver__poseIndex", 96) == directory
            assert self._spriteSlots(machine) == slots

    def testFullCacheRejectsFifthSpeciesWithoutActivatingSlot(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        for image in (0, 12, 24, 36):
            machine.call("SoftSpriteDriver__prepare", image=image)
        machine.call("SoftSpriteDriver__submit", slot=0, image=36, x=22, y=17)
        assert machine.readArrayByte("SoftSpriteDriver__state", index=3) == 1
        slots = self._spriteSlots(machine)
        machine.call("SoftSpriteDriver__submit", slot=2, image=48, x=64, y=37)
        assert self._spriteSlots(machine) == slots
        machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
        assert machine.cpu.a == 0
        assert machine.readByte("FrameDriver__ready") == 0

    @MachineTestCase.cases(split=(False, True))
    def testAllNewAndVacatedSpriteCellsFitOneQueue(self, split):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("SoftSpriteDriver__prepare", image=0)
        machine.call("FrameDriver__beginFrame")
        self._publish(machine)
        screen = machine.symbol("GraphicsDriver__screen") + 320
        background = machine.readBytes(screen, 440)
        old = set()
        for row in (0, 8, 0):
            # The previous cell list must survive unrelated workspace users between frames.
            machine.writeBytes("KernelScratch__drawing", bytes([0xA5]) * 48)
            # A stale count must be cleared before drawing starts.
            machine.writeByte("FrameDriver__stores", 17)
            if split:
                machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock") + 1)
            else:
                machine.call("FrameDriver__beginFrame")
            assert machine.readByte("FrameDriver__stores") == 0
            for slot in range(4):
                machine.call("SoftSpriteDriver__submit", slot=slot, image=0, x=slot * 24 + 1, y=row * 8 + 1)
            if split:
                machine.call("FrameDriver__submitPlayfieldFrame")
            else:
                machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == 1
            new = {screen + (row + dy) * 40 + slot * 6 + dx for slot, dy, dx in product(range(4), range(2), range(3))}
            count = machine.readByte("FrameDriver__stores")
            assert count == 24 + len(old)
            addresses = machine.readWords("FrameDriver__cellAddress", count)
            assert set(addresses[:24]) == new
            assert set(addresses[24:]) == old
            # Publication must no longer need the temporary list.
            machine.writeBytes("KernelScratch__drawing", bytes([0xFF]) * 48)
            machine.commitFrame()
            for address in old:
                assert machine.readByte(address) == background[address - screen]
            old = new

    def testSpritePixelsOverEverySharedBoardGlyph(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("SoftSpriteDriver__prepare", image=0)
        screen = machine.symbol("GraphicsDriver__screen") + 320
        charset = machine.symbol("GraphicsDriver__workingCharset")

        def pixels(data):
            return [(byte >> shift) & 3 for byte in data for shift in (6, 4, 2, 0)]

        sprite = pixels(machine.readBytes("SoftSprites__PIXELS", 16))
        for code in range(40):
            tile = pixels(machine.readBytes(charset + 8 * code, 8))
            for x, y in ((0, 0), (1, 3), (3, 7)):
                machine.call("FrameDriver__beginFrame")
                for row, column in product(range(2), range(3)):
                    machine.call("TileDriver__draw", band=0, column=column, row=row, code=code | 128, decalHalf=255)
                machine.call("SoftSpriteDriver__submit", slot=0, image=0, x=x, y=y)
                self._publish(machine)
                # Compute each output pixel independently of packed masks and tile classification.
                for row, column in product(range(2), range(3)):
                    displayed = machine.readByte(screen + 40 * row + column)
                    assert displayed & 128
                    actual = pixels(machine.readBytes(charset + 8 * (displayed & 127), 8))
                    expected = tile.copy()
                    for offset in range(32):
                        sy = 8 * row + offset // 4 - y
                        sx = 4 * column + offset % 4 - x
                        if 0 <= sy < 8 and 0 <= sx < 8:
                            expected[offset] = sprite[8 * sy + sx] or tile[offset]
                    assert actual == expected, (code, x, y, row, column)

    @MachineTestCase.cases(standard=VideoStandard, firstCell=(127, 255, 397), blank=(False, True))
    def testSoftwareSpritesCrossCellBoundariesAndRestoreBackground(self, standard, firstCell, blank):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        images = (0, 3)
        pixels = []
        for image in images:
            machine.call("SoftSpriteDriver__prepare", image=image)
            source = machine.readBytes("SoftSprites__PIXELS", 16, index=image * 16)
            pixels.append(tuple((byte >> shift) & 3 for byte in source for shift in (6, 4, 2, 0)))

        # At cell 255 the next column and the lower row both carry into the high byte.
        # Starting at 397 puts the last cell of the overlap area at the Board limit, 439.
        firstRow, firstColumn = divmod(firstCell, 40)
        screen = machine.symbol("GraphicsDriver__screen") + 320
        charset = machine.symbol("GraphicsDriver__workingCharset")
        cells = tuple(
            screen + row * 40 + column
            for row in range(firstRow, firstRow + 2)
            for column in range(firstColumn, firstColumn + 3)
        )

        def submitAndCommit():
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.readByte("FrameDriver__ready") == 1
            count = machine.readByte("FrameDriver__stores")
            addresses = machine.readWords("FrameDriver__cellAddress", count)
            assert len(set(addresses)) == count
            codes = machine.readBytes("FrameDriver__cellCode", count)
            machine.commitFrame()
            return dict(zip(addresses, codes))

        def readPixels():
            glyphs = [machine.readBytes(charset + 8 * (machine.readByte(cell) & 127), 8) for cell in cells]
            return [
                (glyphs[(row // 8) * 3 + column // 4][row % 8] >> (6 - 2 * (column % 4))) & 3
                for row in range(16)
                for column in range(12)
            ]

        machine.call("FrameDriver__beginFrame")
        # Include blank glyph zero with PF3 set. Overlaps must preserve the first sprite.
        code = 128 if blank else machine.readByte(cells[0]) | 128
        for cell in cells if blank else cells[:1]:
            row, column = divmod(cell - screen, 40)
            machine.call("TileDriver__draw", band=0, column=column, row=row, code=code, decalHalf=255)
        submitAndCommit()
        backgroundCodes = {cell: machine.readByte(cell) for cell in cells}
        assert backgroundCodes[cells[0]] == code
        background = readPixels()
        if blank:
            assert not any(background)
            # Poison both sprite banks so untouched rows cannot pass by starting clear.
            first = machine.readByte(machine.symbol("SoftSpriteDriver__state") + 2)
            machine.writeBytes(charset + 8 * first, bytes([0xAA]) * (8 * (128 - first)))
        checkedPF3 = False
        touched = set()
        for horizontal, vertical in product(range(4), range(8)):
            expected = background.copy()
            machine.call("FrameDriver__beginFrame")
            for slot, image in enumerate(images):
                x = horizontal + slot
                y = vertical + slot
                machine.call(
                    "SoftSpriteDriver__submit", slot=slot, image=image, x=firstColumn * 4 + x, y=firstRow * 8 + y
                )
                for offset, pixel in enumerate(pixels[slot]):
                    if pixel != 0:
                        row, column = divmod(offset, 8)
                        expected[(y + row) * 12 + x + column] = pixel
            assert expected != background
            staged = submitAndCommit()
            assert staged.keys() <= backgroundCodes.keys()
            touched.update(staged)
            for address, code in staged.items():
                assert (code & 128) == (backgroundCodes[address] & 128)
                checkedPF3 |= (code & 128) != 0
            assert readPixels() == expected, (standard, horizontal, vertical)
            machine.call("FrameDriver__beginFrame")
            restored = submitAndCommit()
            assert restored == {address: backgroundCodes[address] for address in staged}
            assert readPixels() == background, (standard, horizontal, vertical)
        assert checkedPF3
        assert cells[-1] in touched

    def testGlyphProducersUseFixedOrInkAlignedMasks(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__CARD")
        machine.call("FrameDriver__beginFrame")
        layouts = []

        def recordLayout():
            layouts.append((machine.readByte("GlyphDriver__width"), machine.readByte("GlyphDriver__maskStride")))

        observe = {"GlyphDriver__drawGlyph": recordLayout}
        machine.call("GlyphDriver__draw", character=65, x=1, line=5, ink=1, onEntry=observe)
        machine.call("GlyphDriver__drawDecal", leftHalf=0, rightHalf=1, x=21, line=5, onEntry=observe)
        assert layouts == [(2, 0), (3, 3)]

    @MachineTestCase.cases(fill=(0, 0x55, 0xFF))
    def testCellPreparationClipsFontAndDecalRows(self, fill):
        machine = self.createMachine(LadyBugMachine)
        start = machine.symbol("KernelScratch__drawing")
        ink = bytes(range(1, 25))
        masks = bytes([0xF0, 0, 0x03, 0, 0xFF, 0x0C] * 4)
        machine.writeBytes(start, ink + masks)
        machine.writeWord("GlyphDriver__bits", start)
        machine.writeWord("GlyphDriver__mask", start + len(ink))
        machine.writeByte("GlyphDriver__fill", fill)
        for width, height, stride in ((2, 6, 0), (3, 8, 3)):
            machine.writeByte("GlyphDriver__width", width)
            machine.writeByte("GlyphDriver__height", height)
            machine.writeByte("GlyphDriver__maskStride", stride)
            for line, column, row in product(range(8), range(width), (0, 1)):
                machine.writeByte("GlyphDriver__line", line)
                expected = bytearray(16)
                for y in range(height):
                    position = line + y - row * 8
                    mask = masks[y * stride + column]
                    if 0 <= position < 8 and mask:
                        expected[2 * position] = ink[y * width + column] & fill
                        expected[2 * position + 1] = mask
                machine.call("GlyphDriver__prepareCell", row=row, column=column)
                assert machine.cpu.a == any(expected)
                assert machine.readBytes("TileDriver__glyphScratch", 16) == expected

    @MachineTestCase.cases(standard=VideoStandard)
    def testComposedGlyphMasks(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        workspace = machine.symbol("KernelScratch__drawing")
        cacheNames = {name for name in machine.symbols if re.fullmatch(r"SoftSpriteDriver__cachePixels\d+", name)}
        assert cacheNames == {f"SoftSpriteDriver__cachePixels{bank}" for bank in range(5)}
        # Caches are contiguous; use the linked end of the last cache.
        boundaries = [machine.symbol(f"SoftSpriteDriver__cachePixels{bank}") for bank in range(5)]
        boundaries.append(machine.symbol("SoftSpriteDriver__cacheEnd"))
        assert all(a < b for a, b in zip(boundaries, boundaries[1:])), "Invalid linked cache bounds"
        spans = {start: end - start for start, end in zip(boundaries, boundaries[1:])}
        cases = 0
        compositions = 0
        for character in (50, 65, 87, 120):
            for shift in range(4):
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__INSTRUCTION")
                machine.call("FrameDriver__beginFrame")
                for start, size in spans.items():
                    machine.data[start : start + size] = bytes((index * 37 + 13) & 255 for index in range(size))
                before = machine.captureMemory(spans)
                # Five two-bit pixels, left aligned in two four-pixel cells.
                mask = ((1 << 10) - 1) << (6 - shift * 2)
                expected = bytes((mask >> 8, mask & 0xFF))
                checked = 0

                def observe():
                    nonlocal checked
                    assert machine.readWord("GlyphDriver__mask") == workspace
                    assert machine.readBytes("KernelScratch__drawing", 2) == expected
                    checked += 1

                machine.call(
                    "GlyphDriver__draw",
                    character=character,
                    x=4 + shift,
                    line=8 + shift,
                    ink=1,
                    onEntry={"TileDriver__compose": observe},
                )
                assert machine.readByte("FrameDriver__imageState") == machine.symbol("FrameDriver__State__BUILDING")
                assert checked > 0
                assert machine.readBytes("KernelScratch__drawing", 2) == expected
                assert machine.captureMemory(spans) == before, (standard, character, shift, "glyph changed image cache")
                cases += 1
                compositions += checked
        self.evidence = dict(
            cases=cases,
            compositions=compositions,
            limitations="Selected native glyph calls; no physical video certification.",
        )

    @staticmethod
    def _spriteSlots(machine):
        # SoftSpriteState starts with the charset word and first glyph, then active and four X/Y pairs.
        return machine.captureMemory(
            {
                machine.symbol("SoftSpriteDriver__state") + 3: 9,
                "SoftSpriteDriver__selectedPixelLow": 4,
                "SoftSpriteDriver__selectedPixelHigh": 4,
                "overlay_color": 7,
                "overlay_image": 4,
            }
        )
