"""PresentationIntegrationTests.py
LadyBug integration tests

Verify actor-entry retries and acknowledgement after accepted frames.

Ownership: Presentation lifecycle contracts.
Dependencies: native reward sequences and isolated presenter calls with drawing/frame leaves stubbed.
"""

import itertools

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.VideoStandards import EXTRA_WALK, PLAYFIELD_REFRESHES, SPECIAL_HEARTS


class PresentationIntegrationTests(MachineTestCase):
    @MachineTestCase.cases(standard=VideoStandard, word=("EXTRA", "SPECIAL"))
    def testEarlyLettersCompletionStartsSilentPause(self, standard, word):
        machine = self._startFanfareBoard(standard, word)
        letters = machine.symbol("SoundDriver__Sound__LETTERS")
        publications = []

        def publish():
            pc = machine.cpu.pc
            machine.commitFrame()
            machine.cpu.pc = pc
            publications.append(tick)

        # Stop both voices after ten refreshes. Tick zero is the first silent refresh.
        for tick in range(-10, 61):
            if tick == 0:
                machine.call("SoundDriver__submit", sound="SoundDriver__Sound__SILENCE")
                assert machine.cpu.a == 1
            machine.interrupt()
            owners = machine.readBytes("SoundDriver__audioOwner", 4)
            assert owners == (bytes([letters, letters, 255, 255]) if tick < 0 else bytes([255] * 4)), tick
            machine.advanceGame(ticks=1)
            machine.call("Presentation__step", clock=machine.readByte("VBIService__vblankClock"))
            machine.call("Presentation__submit", onEntry={"VBIService__waitForClockChange": publish})
            if tick < 60:
                assert machine.readByte("SceneLoader__baseScene") == machine.symbol(
                    "GraphicsDriver__Scene__BOARD"
                ), tick

        assert publications == [60]
        assert machine.readByte("SceneLoader__displayDark") == 0
        playfield = machine.address("GraphicsDriver__screen", offset=8 * 40)
        assert machine.readBytes(playfield, 11 * 40) == machine.tileMapBytes(word.title()), word

    @MachineTestCase.cases(standard=VideoStandard, word=("EXTRA", "SPECIAL"))
    def testContinuousAudioCannotSuppressReward(self, standard, word):
        machine = self._startFanfareBoard(standard, word)
        publications = []

        def publish():
            self._assertStatusIconsClear(machine)
            pc = machine.cpu.pc
            machine.commitFrame()
            machine.cpu.pc = pc
            publications.append(tick)
            # Keep the queue occupied even inside the synchronous SPECIAL handoff.
            machine.writeByte("SoundDriver__soundId", "SoundDriver__Sound__FLOWER")
            machine.writeByte("SoundDriver__audioState", "SoundDriver__State__READY")

        for tick in range(1, 130):
            machine.interrupt()
            machine.advanceGame(ticks=1)
            machine.call("Presentation__step", clock=machine.readByte("VBIService__vblankClock"))
            # Bypass gameplay filtering to simulate an independent source of sound.
            machine.call("SoundDriver__submit", sound="SoundDriver__Sound__FLOWER")
            assert machine.cpu.a == 1
            machine.call("Presentation__submit", onEntry={"VBIService__waitForClockChange": publish})
        assert publications == [129]
        assert machine.readByte("SceneLoader__displayDark") == 0
        playfield = machine.address("GraphicsDriver__screen", offset=8 * 40)
        assert machine.readBytes(playfield, 11 * 40) == machine.tileMapBytes(word.title()), word

        # Require the last step and continued animation despite failed music and pickup requests.
        extra = word == "EXTRA"
        end = (19, 182) if extra else (28, 38)
        images = set()
        duration = 505 if extra else 510
        for _ in range(duration - publications[0] - 1):
            pose = self._refreshReward(machine)
            if pose and pose[:2] == end:
                images.add(pose[2])
            machine.advanceGame(ticks=1)
            machine.call("Presentation__step", clock=machine.readByte("VBIService__vblankClock"))
            machine.call("SoundDriver__submit", sound="SoundDriver__Sound__FLOWER")
            assert machine.cpu.a == 1
            machine.call("Presentation__submit")
        assert len(images) >= 2
        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__FANFARE")
        machine.advanceGame(ticks=1)
        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CARD")
        assert machine.readByte("Game__level") == 2

    @MachineTestCase.cases(standard=VideoStandard, busy=(False, True))
    def testExtraWalkFollowsMusic(self, standard, busy):
        machine = self._enterReward(standard, "EXTRA", busy)
        music = machine.symbol("SoundDriver__Sound__FANFARE")
        milestones = {0: 1, 34: 24, 113: 76, 137: 92, 300: 201, 347: 232}
        poses = []
        images = []
        for tick in range(360):
            pose = self._refreshReward(machine)
            if pose:
                poses.append(pose[:2])
                images.append(pose[2])
            assert machine.readBytes("SoundDriver__audioOwner", 2) == bytes(
                [music if tick < 255 else 255, music if tick < 347 else 255]
            )
            if tick in milestones:
                assert machine.readByte("FrameDriver__ready") == 0
                assert len(poses) == milestones[tick], tick
            machine.advanceGame(ticks=1)
            machine.call("Presentation__step", clock=machine.readByte("VBIService__vblankClock"))
            machine.call("Presentation__submit")
            assert machine.readByte("SoundDriver__audioState") == 0

        assert tuple(poses[:232]) == EXTRA_WALK
        assert poses[232:] and all(p == (19, 182) for p in poses[232:])
        # Ladybug faces the next movement at each corner and stays facing down at the end.
        stride = machine.symbol("ImageSelectionAssets__LADYBUG_STRIDE")
        for index, ((x, _), (nextX, _)) in enumerate(zip(EXTRA_WALK, poses[1:])):
            direction = "RIGHT" if nextX > x else "LEFT" if nextX < x else "DOWN"
            phase = (1, 2, 2, 3, 3, 0, 0, 1)[index % 8]
            slot = machine.symbol("Dir__" + direction) * stride + phase
            assert images[index] == machine.readArrayByte("ImageSelectionAssets__LADYBUG_WALK", index=slot), index + 1
        # The last walking pose and three stationary poses complete one mouth cycle.
        down = machine.readBytes(
            "ImageSelectionAssets__LADYBUG_WALK", stride, index=machine.symbol("Dir__DOWN") * stride
        )
        assert images[231:] == [down[phase] for phase in (1, 2, 3, 0)]
        machine.advanceGame(ticks=505 - 68 - 60 - 14 - 360)
        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CARD")
        assert machine.readByte("Game__level") == 2

    @MachineTestCase.cases(standard=VideoStandard, busy=(False, True))
    def testSpecialWeddingAndCoinPickup(self, standard, busy):
        machine = self._enterReward(standard, "SPECIAL", busy)
        music = machine.symbol("SoundDriver__Sound__SPECIAL")
        flower = machine.symbol("SoundDriver__Sound__FLOWER")
        playfield = machine.address("GraphicsDriver__screen", offset=8 * 40)
        expected = bytearray(machine.readBytes(playfield, 11 * 40))
        assert expected[47:49] == bytes([7, 8])
        assert expected[297:303] == bytes([62, 63, 0, 0, 64, 65])
        poses = []
        images = []
        clock = machine.readByte("VBIService__vblankClock")
        for tick in range(380):
            # A busy queue delays music one refresh relative to the first picture.
            pictureTick = tick + int(busy)
            pose = self._refreshReward(machine)
            if pose:
                if 50 <= len(poses) < 74:
                    assert pictureTick == 202 + 3 * (len(poses) - 50)
                poses.append(pose[:2])
                images.append(pose[2])

            # The entire map must remain unchanged between published patches.
            if pictureTick == 68:
                expected[297:303] = bytes([35, 36, 37, 38, 39, 40])
                expected[337:343] = bytes([171, 172, 45, 174, 175, 48])
                expected[377:383] = bytes([49, 50, 179, 180, 53, 54])
            elif pictureTick in SPECIAL_HEARTS:
                cell = SPECIAL_HEARTS[pictureTick]
                expected[cell : cell + 2] = bytes([138, 139])
            elif pictureTick == 271:
                expected[47:49] = bytes(2)
            assert machine.readBytes(playfield, len(expected)) == expected, pictureTick
            owners = machine.readBytes("SoundDriver__audioOwner", 4)
            assert owners[0] == (music if tick < 271 else 255)
            assert owners[3] == (flower if 271 <= pictureTick < 278 else 255)
            # In the busy case, catch up two ticks after the couple appears.
            if busy and pictureTick == 68:
                continue
            while clock != machine.readByte("VBIService__vblankClock"):
                clock = (clock + 1) & 255
                machine.advanceGame(ticks=1)
                machine.call("Presentation__step", clock=clock)
            machine.call("Presentation__submit")
            assert machine.readByte("SoundDriver__audioState") == (
                machine.symbol("SoundDriver__State__READY") if pictureTick == 270 else 0
            )

        assert machine.readByte("FrameDriver__ready") == 1  # Pose 102 awaits publication.
        for stationary in (images[:50], images[73:]):
            assert len(set(stationary)) == 3
            assert all(a != b for a, b in zip(stationary, stationary[1:]))
        assert images[50:74] == images[2:26]
        assert poses[:50] == [(28, 86)] * 50
        assert poses[50:74] == [(28, y) for y in range(84, 37, -2)]
        assert len(poses) == 101 and all(p == (28, 38) for p in poses[74:])
        machine.advanceGame(ticks=510 - 68 - 60 - 380)
        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CARD")
        assert machine.readByte("Game__level") == 2

    def testOnlyTitleAndWaitingInsectsUseHalfSpeedPhases(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("World__titleScreen__start")
        phases = bytes([3, 8, 15, 255])
        machine.writeBytes("World__insects__body__anim", phases)
        machine.writeByte("Game__mode", "Game__Mode__TITLE")
        machine.call("InsectsPresenter__prepare")
        assert machine.readBytes("InsectsView__data__phases", 4) == bytes([1, 4, 7, 127])

        for mode in ("PLAY", "DEMO"):
            machine.writeByte("Game__mode", "Game__Mode__" + mode)
            machine.writeArrayByte("World__insects__state", "Insect__State__WAITING", index=2)
            machine.call("InsectsPresenter__prepare")
            assert machine.readBytes("InsectsView__data__phases", 4) == bytes([3, 8, 7, 255])
            machine.writeArrayByte("World__insects__state", "Insect__State__ACTIVE", index=2)
            machine.call("InsectsPresenter__prepare")
            assert machine.readBytes("InsectsView__data__phases", 4) == phases
            assert machine.readBytes("World__insects__body__anim", 4) == phases
            assert machine.readBytes("InsectsView__data__visible", 4) == bytes([1, 1, 1, 1])

            machine.writeArrayByte("World__insects__state", "Insect__State__FREE", index=2)
            machine.call("InsectsPresenter__prepare")
            assert machine.readBytes("InsectsView__data__visible", 4) == bytes([1, 1, 0, 1])

    def testHeaderDrawsOnlyChangedCellsInDisplayOrder(self):
        machine = self.createMachine(LadyBugMachine)
        machine.stub("TileDriver__draw")
        drawn = []

        def recordTile():
            drawn.append((machine.readByte("TileDriver__draw__column"), machine.readByte("TileDriver__draw__code")))

        def render(masks):
            drawn.clear()
            machine.writeBytes("FrameView__headerMasks", bytes(masks))
            machine.call("HeaderRenderer__render", onEntry={"TileDriver__draw": recordTile})

        render((1, 0, 15))
        # A blue heart raises the multiplier from 3 to 5.
        render((1, 0, 63))
        assert drawn == [(33, 72), (34, 77), (35, 78)]
        render((1, 0, 63))
        assert drawn == []
        render((0, 1, 15))
        assert drawn == [(3, 142), (4, 15), (17, 60), (18, 61), (33, 36), (34, 41), (35, 42)]

    def testSevenDigitScoresAndLiveCarry(self):
        machine = self.createMachine(LadyBugMachine)
        machine.stub("TextDriver__draw")
        field = {}

        def draw():
            x = machine.readByte("TextDriver__draw__x")
            field[x] = chr(machine.readByte("TextDriver__draw__character"))

        def score():
            return "".join(field.get(x, " ") for x in range(109, 146, 6))

        drawing = {"TextDriver__draw": draw}
        for points in (0, 10, 1_234_560, 9_999_990, 999_990):
            machine.writeScore(points, high=True)
            machine.writeScore(0)
            machine.call("InstructionPresenter__prepareEntryInputs")
            field.clear()
            machine.call("HighScoreRenderer__render", onEntry=drawing)
            assert score() == f"{points:7d}"

            machine.writeScore(points)
            machine.writeScore(0, high=True)
            machine.call("FramePresenter__prepare")
            machine.call("FrameView__reset")
            field.clear()
            machine.call("StatusRenderer__render", onEntry=drawing)
            assert score() == f"{points:7d}"

        # Lives take priority over a simultaneous carry through all six changing digits.
        machine.call("World__score__addUnmultipliedUnits", amount=1)
        machine.call("FramePresenter__prepare")
        machine.writeByte("FrameView__data__lives", 4)
        machine.call("StatusRenderer__render", onEntry=drawing)
        assert field[21] == "4" and score() == " 999990"
        for digits in range(1, 7):
            machine.call("StatusRenderer__render", onEntry=drawing)
            assert score() == "1" + "0" * (digits - 1) + "9" * (6 - digits) + "0"

    def testBoardEntrySeparatesPart99FromSevenDigitScore(self):
        machine = self.createMachine(LadyBugMachine)
        machine.startPlay(level=99)
        machine.writeScore(9_999_990)
        renders = []
        machine.call(
            "PlayPresenter__submitBoard",
            entering=True,
            onEntry={"StatusRenderer__render": lambda: renders.append(True)},
        )
        assert machine.cpu.a == 1
        assert len(renders) == 1

        # Read the six bitmap lines at the address following the text shadow.
        base = machine.readPointer(machine.symbol("TextDriver__state") + 240)
        pixels = machine.readBytes(base + 7 * 40, 6 * 40)
        # The lives label shares a byte with the right pixel of both green spots.
        for row in (1, 3):
            assert pixels[row * 40 + 2] & 3 == 3
            assert pixels[row * 40 + 3] & 0xC0 == 0xC0
        # Lives, four-digit value, PART, two level digits and the maximum score.
        for first, last, ink in ((15, 25, 2), (37, 59, 3), (66, 88, 1), (92, 102, 1), (109, 149, 2)):
            for x in range(first, last + 1):
                colors = {(b >> (6 - 2 * (x % 4))) & 3 for b in pixels[x // 4 :: 40]} - {0}
                assert colors <= {ink}
                if x in (first, last):
                    assert colors == {ink}
        for start, end in ((26, 31), (60, 66), (89, 92), (103, 109)):
            for x in range(start, end):
                assert not any(b & (0xC0 >> (2 * (x % 4))) for b in pixels[x // 4 :: 40])

    @MachineTestCase.cases(standard=VideoStandard, mode=("CARD", "PLAY"), level=(254, 255))
    def testNextLevelCheatResetsPresentationOnlyOnJump(self, standard, mode, level):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        if mode == "PLAY":
            machine.startPlay(level=level)
        else:
            machine.call("World__game__startGame", level=level)
        current = machine.symbol("Game__Mode__" + mode)
        machine.writeByte("Presentation__acceptedMode", current)
        machine.writeByte("InputDriver__key", "InputDriver__KeyCode__N")
        machine.call("LadyBugApplication__step", clock=1)

        assert machine.readByte("World__cheats__cheated") == 1
        assert machine.readByte("Game__level") == 255
        if level == 254:
            assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CARD")
            assert machine.readByte("Presentation__acceptedMode") == 255
        else:
            assert machine.readByte("Game__mode") == current
            assert machine.readByte("Presentation__acceptedMode") == current

    @MachineTestCase.cases(standard=VideoStandard)
    def testTitleEntryIgnoresPreviousEasterEggInterval(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.writeByte("EasterEggPresenter__minimumRefreshes", 4 if standard == VideoStandard.PAL else 5)
        machine.writeByte("EasterEggPresenter__deck", 0x22)  # Ordinary title, then Easter egg.
        machine.writeWord("Game__clock", 2)
        machine.call("TitlePresenter__submit", entering=True)
        assert machine.cpu.a == 0
        assert machine.readByte("EasterEggPresenter__deck") == 0x22

        machine.writeWord("Game__clock", 3)
        machine.call("TitlePresenter__submit", entering=True)
        assert machine.cpu.a == 1
        assert machine.readByte("EasterEggPresenter__deck") == 0x11
        assert machine.readByte("FrameDriver__minimumFrameRefreshes") == 0

    @MachineTestCase.cases(mode=("TITLE", "OVER"))
    def testInactiveBoardClearsOnlyOnAcceptedEntry(self, mode):
        machine = self.createMachine(LadyBugMachine)
        machine.writeByte("Presentation__acceptedMode", "Game__Mode__DEAD")
        machine.writeByte("Game__mode", "Game__Mode__" + mode)
        machine.writeWord("Game__clock", 1)
        machine.writeByte("EasterEggPresenter__deck", 8)
        machine.stub("FrameDriver__finishQueue", "VBIService__waitForVBlank")
        clears = []
        observe = {
            "BoardChangesPresenter__clearChanges": lambda: clears.append(True),
            "VBIService__waitForVBlank": lambda: machine.writeByte("FrameDriver__ready", 0),
        }
        for accepted in (False, True, True):
            self._refreshWithSubmission(machine, accepted=accepted, onEntry=observe)
            assert len(clears) == int(accepted)

    @MachineTestCase.cases(offset=(0, 1))
    def testInstructionWalkAndMouthStayInStepThroughPickups(self, offset):
        machine = self.createMachine(LadyBugMachine)
        machine.call("World__game__enter", mode="Game__Mode__INSTRUCTION")
        machine.call("World__instructionScreen__start")
        machine.stub(
            "InstructionView__enter", "InstructionView__prepare", "FrameDriver__beginFrame", "FrameDriver__submitFrame"
        )
        machine.writeByte("FrameDriver__ready", 0)
        poses = []

        def recordPose():
            poses.append((machine.readByte("LadybugView__data__x"), machine.readWord("LadybugView__data__phase")))

        def submit(entering, accepted=True):
            def finish():
                machine.cpu.a = int(accepted)

            machine.call(
                "InstructionPresenter__submit",
                entering=entering,
                onEntry={"InstructionView__prepare": recordPose, "FrameDriver__submitFrame": finish},
            )
            assert machine.cpu.a == accepted

        submit(True)
        assert poses[0] == (0, 0)
        submit(False, accepted=False)
        assert poses.pop() == (0, 1)
        previousLane = 0
        count = 0
        for tick in range(1, machine.readWord("World__game__wait") + 1):
            machine.call("World__instructionScreen__step", clock=tick)
            if tick % 2 != offset:
                continue
            submit(False)
            x, phase = poses[-1]
            lane = machine.readByte("World__instructionScreen__row")
            coreX = machine.readByte("World__ladybug__body__x")
            assert x == coreX
            if previousLane == lane:
                assert x - poses[-2][0] in (0, 1)
            previousLane = lane
            if not machine.readByte("LadybugView__data__alive"):
                assert x == 108 and phase == machine.readWord("World__ladybug__deathAnim")
                break
            assert phase - poses[-2][1] == 1
            if machine.readByte("World__instructionScreen__pauseFrames") and poses[-2][0] != x:
                count += 1
        else:
            raise AssertionError("Instruction walk did not reach the skull")
        assert count == 15

    def testInstructionLegendUpdatesDiscPointsAndFinishesBothRowsDuringEachHeartPause(self):
        machine = self.createMachine(LadyBugMachine)
        machine.stub("GlyphDriver__draw", "GlyphDriver__drawDecal")
        machine.writeByte("FrameView__data__multiplier", 1)
        machine.writeByte("InstructionView__data__color", "Color__BLUE")
        machine.call("LegendRenderer__reset")
        machine.call("LegendRenderer__render")
        glyphs = []

        def record():
            glyphs.append(
                (machine.readByte("GlyphDriver__draw__line"), machine.readByte("GlyphDriver__draw__character"))
            )

        def render():
            glyphs.clear()
            machine.call("LegendRenderer__render", onEntry={"GlyphDriver__draw": record})
            return glyphs

        for color, digit in (("RED", "8"), ("YELLOW", "3"), ("BLUE", "1")):
            machine.writeByte("InstructionView__data__color", "Color__" + color)
            assert render() == [(74, ord(digit))]
            assert not render()

        for multiplier in (2, 3, 5):
            machine.writeByte("FrameView__data__multiplier", multiplier)
            assert not render()  # Contact picture is reserved for the pickup and header.
            for line in machine.readBytes("InstructionView__Layout__LEGEND_TEXT_LINE", 2):
                text = ("x" if multiplier == 2 else "") + str(multiplier)
                assert render() == [(line, ord(character)) for character in text]
            assert not render()

    @MachineTestCase.cases(orientation=("HORIZONTAL", "VERTICAL"), pickup=("NONE", "FLOWER"))
    def testPlainBoardTilesUseSharedGlyphs(self, orientation, pickup):
        machine = self.createMachine(LadyBugMachine)
        gate = machine.symbol("Turnstile__Orientation__" + orientation)
        kind = machine.symbol("Pickup__" + pickup)
        machine.writeBytes("PlayView__data__orientations", bytes([gate]) * machine.symbol("Turnstile__COUNT"))
        machine.writeBytes("World__pickups__grid", bytes([kind]) * machine.symbol("Maze__CELLS"))
        machine.writeByte("PlayView__data__nestDecalID", "Pickup__NONE")
        machine.stub("TileDriver__draw")
        drawn = []

        def recordTile():
            column = machine.readByte("TileDriver__draw__column")
            row = machine.readByte("TileDriver__draw__row")
            code = machine.readByte("TileDriver__draw__code")
            assert machine.readByte("TileDriver__draw__band") == 0
            assert machine.readByte("TileDriver__draw__decalHalf") == 255
            # PF3 changes color. Glyphs 40 and above belong to the pool or software sprites.
            assert (code & 127) < 40, (column, row, code)
            drawn.append((column, row))

        machine.call("BoardRenderer__renderPlayBoard", onEntry={"TileDriver__draw": recordTile})
        assert len(drawn) == 374
        assert set(drawn) == {(column, row) for row in range(11) for column in range(3, 37)}

    @MachineTestCase.cases(standard=VideoStandard)
    def testInstructionDrawReadsRetainedRowsAndLivePickupGrid(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("World__pickups__clear")
        machine.call("World__pickups__put", cx=0, cy=0, pickup="Pickup__HEART")
        machine.call("World__pickups__put", cx=10, cy=10, pickup="Pickup__LETTER_A")
        machine.call("World__boardChanges__clear")
        machine.call("World__boardChanges__cell", cx=0, cy=0)
        machine.call("World__boardChanges__cell", cx=10, cy=10)
        machine.call("BoardChangesPresenter__captureChanges")
        machine.call("World__boardChanges__clear")
        machine.call("World__boardChanges__cell", cx=5, cy=5)
        machine.stub("TileDriver__draw")
        drawn = []

        def recordTile():
            drawn.append(
                tuple(
                    machine.readByte("TileDriver__draw__" + field) for field in ("column", "row", "code", "decalHalf")
                )
            )

        protected = {
            "World__pickups__grid": machine.symbol("Maze__CELLS"),
            "BoardChangesPresenter__rows__lo": machine.symbol("Maze__ROWS"),
            "BoardChangesPresenter__rows__hi": machine.symbol("Maze__ROWS"),
        }
        before = machine.captureMemory(protected)
        # The heart and A keep their original artwork as pickup IDs change.
        expected = [(4, 0, 1, 2), (5, 0, 1, 3), (34, 10, 0, 30), (35, 10, 0, 31)]
        for operation in ("renderInstructionPickups", "renderInstructionChanges"):
            drawn.clear()
            machine.call("BoardRenderer__" + operation, onEntry={"TileDriver__draw": recordTile})
            assert drawn == expected
            assert machine.captureMemory(protected) == before

        machine.call("World__pickups__clear")
        drawn.clear()
        machine.call("BoardRenderer__renderInstructionPickups", onEntry={"TileDriver__draw": recordTile})
        assert drawn == []
        machine.call("BoardRenderer__renderInstructionChanges", onEntry={"TileDriver__draw": recordTile})
        assert drawn == [(4, 0, 1, 255), (5, 0, 1, 255), (34, 10, 0, 255), (35, 10, 0, 255)]

    @MachineTestCase.cases(standard=VideoStandard)
    def testActorEntryRetries(self, standard):
        self.evidence = dict(actor_entries=self._actorEntries(standard))

    @MachineTestCase.cases(standard=VideoStandard)
    def testRejectedFramesRetainChangesUntilEachAcceptedPicture(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.startPlay()
        machine.writeByte("Presentation__acceptedMode", "Game__Mode__PLAY")
        machine.writeWord("Game__clock", 1)
        machine.writeByte("PlayView__data__nestDecalID", "Pickup__NONE")
        machine.writeByte("World__timeBar__ticks", 13)
        machine.writeByte("TimeBarRenderer__acceptedProgress", 10)
        machine.call("BoardChangesPresenter__clearChanges")
        machine.call("World__boardChanges__clear")
        machine.call("World__boardChanges__cell", cx=1, cy=2)
        machine.call("World__boardChanges__turnstile", k=0)
        machine.call("Presentation__step", clock=1)
        machine.stub("FrameDriver__finishQueue", "PlayView__preparePlayfield")
        # A sealed player bank must not block board preparation or acknowledgement.
        machine.writeByte("FrameDriver__playerReady", 1)

        # Rejection retains the first change; the next capture adds another of each kind.
        for attempt, (accepted, rowMask, gates, progress) in enumerate(
            (
                (False, 0b0010, (1, 0, 0), 10),
                (True, 0b1010, (0, 2, 8), 11),
                (True, 0b1010, (0, 0, 8), 12),
                (True, 0b1010, (0, 0, 0), 13),
                (True, 0b1000, (0, 0, 0), 13),
                (True, 0, (0, 0, 0), 13),
            )
        ):
            if attempt == 1:
                machine.call("World__boardChanges__clear")
                machine.call("World__boardChanges__cell", cx=3, cy=2)
                machine.call("World__boardChanges__turnstile", k=9)
                machine.call("World__boardChanges__turnstile", k=19)
                machine.call("Presentation__step", clock=2)
                assert machine.readArrayWord("BoardChangesPresenter__rows", index=2) == 0b1010
                assert machine.readBytes("BoardChangesPresenter__turnstiles", 3) == bytes((1, 2, 8))
            clock = machine.readByte("VBIService__vblankClock")
            machine.writeByte("FrameSchedule__nextPlayfieldFrame", (clock + PLAYFIELD_REFRESHES) & 255)
            self._refreshWithSubmission(machine, accepted=accepted)
            rows = machine.readWords("BoardChangesPresenter__rows", machine.symbol("Maze__ROWS"))
            assert rows == (0, 0, rowMask) + (0,) * (len(rows) - 3), (standard, attempt, rows)
            assert machine.readBytes("BoardChangesPresenter__turnstiles", 3) == bytes(gates), (standard, attempt)
            assert machine.readByte("TimeBarRenderer__acceptedProgress") == progress, (standard, attempt)

    @MachineTestCase.cases(standard=VideoStandard)
    def testFrozenBoardPublishesOnlyVisibleInsectMasks(self, standard):
        for mode in ("CLEAR", "EXTRA", "SPECIAL"):
            machine = self.createMachine(LadyBugMachine, standard=standard)
            machine.startPlay()
            for slot in range(4):
                machine.poseInsect(slot, slot + 2, slot * 2)
            machine.call("PlayPresenter__submitBoard", entering=1)
            machine.commitFrame()
            lines = bytes((42, 74, 106, 138))
            assert machine.readBytes("overlay_shown_line", 4) == lines
            assert machine.readByte("overlay_last") - machine.readByte("overlay_front") == 2
            machine.writeWord("Game__clock", 3)
            if mode == "CLEAR":
                machine.writeByte("Game__mode", "Game__Mode__CLEAR")
            else:
                machine.writeByte("Game__mode", "Game__Mode__FANFARE")
                machine.writeByte("Game__fanfareWord", int(mode == "EXTRA"))
                machine.writeBytes("World__insects__state", bytes(4))
            machine.call("PlayPresenter__submitBoard", entering=1)
            assert machine.cpu.a
            assert machine.readBytes("overlay_shown_line", 4) == lines
            machine.interrupt()
            machine.commitFrame()
            assert machine.readBytes("overlay_shown_line", 4) == (lines if mode == "CLEAR" else bytes(4))
            display = machine.readBytes("GraphicsDriver__displayList", 27)
            assert [i for i in range(17, 26) if display[i] & 128] == ([19, 21] if mode == "CLEAR" else [])

    def testGateLookupsMatchTurnstileJunctions(self):
        machine = self.createMachine(LadyBugMachine)
        columns = machine.symbol("Maze__COLUMNS")
        rows = machine.symbol("Maze__ROWS")
        empty = machine.symbol("Maze__NO_TURNSTILE")
        count = machine.symbol("Turnstile__COUNT")
        xs = machine.readBytes("Turnstile__JX", count)
        ys = machine.readBytes("Turnstile__JY", count)
        lanes = bytearray([empty]) * (columns * rows)
        gutters = bytearray([empty]) * ((columns + 1) * (rows + 1))

        # Each junction touches two lanes across the row and two gutters down the column.
        for gate, (x, y) in enumerate(zip(xs, ys)):
            assert x < columns - 1 and y < rows - 1, (gate, x, y)
            for offset in (0, 1):
                lane = (y + 1) * columns + x + offset
                gutter = (y + offset) * (columns + 1) + x + 1
                assert lanes[lane] == empty and gutters[gutter] == empty, (gate, x, y)
                lanes[lane] = gutters[gutter] = gate

        self.assertEqual(machine.readBytes("PlayAssets__LANE_GATE", len(lanes)), lanes)
        self.assertEqual(machine.readBytes("PlayAssets__GUTTER_GATE", len(gutters)), gutters)

    @MachineTestCase.cases(orientation=("HORIZONTAL", "VERTICAL"), left=("NONE", "FLOWER"), right=("NONE", "FLOWER"))
    def testTurnStripsMatchIndividualDrawing(self, orientation, left, right):
        individual = self.createMachine(LadyBugMachine)
        live = self.createMachine(LadyBugMachine)
        count = live.symbol("Turnstile__COUNT")
        gate = live.symbol("Turnstile__Orientation__" + orientation)
        # Alternating cells exercise every plain pickup pair in both gate orientations.
        cells = live.symbol("Maze__CELLS")
        pickups = bytes((live.symbol("Pickup__" + left), live.symbol("Pickup__" + right)))
        for machine in (individual, live):
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
            machine.call("FrameDriver__beginFrame")
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            machine.commitFrame()
            machine.writeBytes("PlayView__data__orientations", bytes([gate]) * count)
            machine.writeBytes("World__pickups__grid", (pickups * cells)[:cells])
            machine.writeBytes("TileDriver__state", bytes(440))

        individual.call("FrameDriver__beginFrame")
        live.call("FrameDriver__beginPlayfieldFrame", due=live.readByte("VBIService__vblankClock"))
        assert not individual.readByte("FrameDriver__splitPublication")
        for index in range(count):
            for machine in (individual, live):
                machine.writeByte("PlayView__data__changedTurnstile", index)
                machine.call("BoardRenderer__renderPlayChange")
            assert live.readWord("FrameDriver__payloadBytes") == 6 * (index + 1)
            # The strip accepts only shared Board glyphs. Prove this at the sole producer.
            codes = live.readBytes("FrameDriver__payload", 6, index=6 * index)
            assert all((code & 127) < 40 for code in codes), (index, codes)
            assert live.readBytes(live.symbol("FrameDriver__length") + 2 * index, 2) == bytes((1, 5))
            assert live.readBytes("TileDriver__state", 440) == individual.readBytes("TileDriver__state", 440), index

    def testLiveGateChangesRefreshAllPreparedOrientations(self):
        machine = self.createMachine(LadyBugMachine)
        machine.startPlay()
        machine.call("PlayPresenter__submitBoard", entering=1)
        assert machine.cpu.a == 1
        machine.commitFrame()
        machine.call("World__boardChanges__clear")
        count = machine.symbol("Turnstile__COUNT")
        initial = machine.readBytes("World__turnstiles__orientation", count)
        assert machine.readBytes("PlayView__data__orientations", count) == initial
        machine.call("World__paths__flipTurnstile", k=19)
        machine.call("World__paths__flipTurnstile", k=2)
        machine.call("BoardChangesPresenter__captureChanges")
        current = machine.readBytes("World__turnstiles__orientation", count)
        assert current[2] != initial[2] and current[19] != initial[19]
        now = machine.readByte("VBIService__vblankClock")
        machine.writeByte("FrameSchedule__nextPlayfieldFrame", now + PLAYFIELD_REFRESHES)
        for selected in (2, 19, 255):
            machine.call("PlayPresenter__submitPlayfieldFrame")
            assert machine.cpu.a == 1
            assert machine.readByte("PlayView__data__changedTurnstile") == selected
            assert machine.readBytes("PlayView__data__orientations", count) == current
            machine.interrupt()
            machine.commitFrame()

    @MachineTestCase.cases(mode=("PLAY", "DEMO"))
    def testCatchUpRetainsTheFirstPlayerSampleAcrossClockWrap(self, mode):
        machine = self.createMachine(LadyBugMachine)
        machine.startPlay()
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.writeByte("Game__mode", "Game__Mode__" + mode)
        machine.writeByte("Presentation__acceptedMode", "Game__Mode__" + mode)
        first = machine.readByte("World__ladybug__body__x")
        machine.call("Presentation__step", clock=255)
        assert machine.readByte("FrameDriver__playerReady") == 1

        # The next outstanding tick changes the actor before the board submission.
        machine.writeByte("World__ladybug__body__x", first + 1)
        machine.call("Presentation__step", clock=0)
        assert machine.readByte("LadybugView__data__x") == first
        assert machine.readByte("LadybugPresenter__queuedSample") == 255
        assert machine.readByte("FrameDriver__playerDue") == 0

    @MachineTestCase.cases(mode=("PLAY", "DEMO"))
    def testFirstLiveTickAfterEntryResynchronization(self, mode):
        machine = self.createMachine(LadyBugMachine)
        machine.startPlay()
        machine.writeByte("Game__mode", "Game__Mode__" + mode)
        machine.stub("VBIService__waitForVBlank")
        machine.call(
            "Presentation__submit",
            onEntry={"VBIService__waitForVBlank": lambda: machine.writeByte("FrameDriver__ready", 0)},
        )
        assert machine.cpu.a == 1
        # VBI between entry acknowledgement and the application's clock read.
        machine.interrupt()
        first = machine.readByte("VBIService__vblankClock") + 1
        machine.writeByte("World__ladybug__body__x", machine.readByte("World__ladybug__body__x") + 1)
        machine.call("Presentation__step", clock=first)
        assert machine.readByte("FrameDriver__playerReady") == 1
        assert machine.readByte("LadybugPresenter__queuedSample") == first
        assert machine.readByte("FrameDriver__playerDue") == first + 1

    def testBottomRowImagesAvoidStatusIcons(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.call("FrameDriver__beginFrame")
        bottom = (machine.symbol("Maze__ROWS") - 1) << machine.symbol("Maze__CELL_H_SHIFT")
        machine.writeByte("LadybugView__data__y", bottom)
        machine.writeByte("LadybugView__data__alive", 1)
        machine.writeByte("LadybugView__data__popup", 0)
        phases = machine.symbol("ImageSelectionAssets__LADYBUG_PHASE_SIZE")
        for direction, phase in itertools.product(range(5), range(phases)):
            machine.writeByte("LadybugView__data__direction", direction)
            machine.writeWord("LadybugView__data__phase", phase)
            machine.call("PlayerGraphicsDriver__clearSubmissions")
            machine.call("LadybugView__prepare")
            self._assertStatusIconsClear(machine)

        # The ghost rises from the death position. Check each image at its lowest possible placement.
        machine.writeByte("LadybugView__data__alive", 0)
        machine.writeByte("LadybugView__data__ghostY", 0)
        count = machine.symbol("ImageSelectionAssets__LADYBUG_DEATH_FRAMES")
        for phase in machine.readBytes("ImageSelectionAssets__LADYBUG_DEATH_START_FRAMES", count):
            machine.writeWord("LadybugView__data__phase", phase)
            machine.call("PlayerGraphicsDriver__clearSubmissions")
            machine.call("LadybugView__prepare")
            self._assertStatusIconsClear(machine)

        machine.writeByte("LadybugView__data__alive", 1)
        machine.writeByte("LadybugView__data__popup", 1)
        for color, multiplier in itertools.product(range(3), (1, 2, 3, 5)):
            machine.writeByte("LadybugView__data__color", color)
            machine.writeByte("LadybugView__data__multiplier", multiplier)
            machine.call("PlayerGraphicsDriver__clearSubmissions")
            machine.call("LadybugView__prepare")
            self._assertStatusIconsClear(machine)

    @MachineTestCase.cases(standard=VideoStandard, scene=("CARD", "EXTRA", "SPECIAL"))
    def testCardSceneEntryRedrawsHeaderAndStatus(self, standard, scene):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("World__game__startGame", level=1)
        count = machine.symbol("Pickups__DEALT_SIZE")
        assert machine.symbol("CardView__Layout__LETTERS") == count
        dealt = machine.readBytes("World__pickups__dealt", count)
        machine.call("CardPresenter__prepareInputs")
        assert machine.readBytes("CardView__data__letters", count) == dealt
        machine.writeByte("FrameView__data__special", 127)
        machine.writeByte("FrameView__data__extra", 31)

        # Reloading replaces screen memory even when every frame input stays the same.
        headers = []
        statuses = []
        for _ in range(2):
            if scene == "CARD":
                machine.call("CardView__enter")
            else:
                machine.call("RewardView__enter", word="Letters__Word__" + scene)
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == 1
            machine.commitFrame()
            headers.append(machine.readBytes("GraphicsDriver__screen", 2 * 40))
            statuses.append(machine.readBytes("GraphicsDriver__screen", 6 * 40, index=26 * 40))

        assert headers[0] != machine.tileMapBytes("Header")
        assert headers[1] == headers[0]
        # The PART label must be present even on the first entry. Static icons alone are insufficient.
        assert any(statuses[0][row * 40 + column] for row in range(6) for column in range(17, 22))
        assert statuses[1] == statuses[0]

    def testCardHeadingAndVegetableValuePositions(self):
        machine = self.createMachine(LadyBugMachine)
        machine.stub("GlyphDriver__draw", "GlyphDriver__drawDecal", "PlayerGraphicsDriver__submit")

        def record():
            line = machine.readByte("GlyphDriver__draw__line")
            if line in rows:
                rows[line].append(
                    (machine.readByte("GlyphDriver__draw__x"), machine.readByte("GlyphDriver__draw__character"))
                )

        for level in (1, 9, 10, 18, 19, 99, 100, 255):
            machine.call("World__game__startGame", level=level)
            machine.call("CardPresenter__prepareInputs")
            rows = {10: [], 26: []}
            machine.call("CardRenderer__render", onEntry={"GlyphDriver__draw": record})
            part = 62 if level < 10 else 59
            heading = f"PART {min(level, 99)}"
            value = str(1000 + 500 * (min(level, 18) - 1))
            assert rows[10] == [(part + 6 * i, ord(c)) for i, c in enumerate(heading) if c != " "]
            assert rows[26] == [(74 + 6 * i, ord(c)) for i, c in enumerate(value)]

    def testBoardVegetableRestoresAtItsEntryPosition(self):
        for level in range(1, 19):
            machine = self.createMachine(LadyBugMachine)
            machine.startPlay(level=level)
            machine.call("PlayPresenter__submitBoard", entering=1)
            assert machine.cpu.a
            banks = [machine.symbol(f"PlayerGraphicsDriver__pixels{bank}") + 512 for bank in (0, 1)]
            # Read the artwork independently of the driver's staging and restore offsets.
            retained = bytearray(512)
            image = machine.readArrayByte("ImageSelectionAssets__VEGETABLE", index=level - 1)
            if image != 255:
                for plane in (0, 1):
                    low = machine.readArrayByte(f"PlayerSprites__LOW{plane}", index=image - 144)
                    high = machine.readArrayByte(f"PlayerSprites__HIGH{plane}", index=image - 144)
                    if low or high:
                        start = plane * 256 + 124
                        retained[start : start + 14] = machine.readBytes(low + 256 * high, 14)
            assert all(machine.readBytes(bank, 512) == retained for bank in banks), level
            machine.commitFrame()
            for visible in (False, True, False):
                machine.call("FrameDriver__beginPlayfieldFrame", due=machine.readByte("VBIService__vblankClock"))
                machine.call("PlayerGraphicsDriver__setRetainedVisible", visible=int(visible))
                machine.call("FrameDriver__submitPlayfieldFrame")
                assert machine.cpu.a
                machine.commitFrame()
                expected = retained if visible else bytes(512)
                assert all(machine.readBytes(bank, 512) == expected for bank in banks), (level, visible)

    def testCardVegetablesAvoidStatusIcons(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("World__game__startGame", level=1)
        machine.call("CardPresenter__prepareInputs")
        for kind in range(machine.symbol("Vegetable__KIND_COUNT")):
            machine.writeByte("CardView__data__kind", kind)
            machine.call("CardView__enter")
            count = machine.readByte("PlayerGraphicsDriver__objectCount")
            if machine.readArrayByte("ImageSelectionAssets__VEGETABLE", index=kind) == 255:
                assert count == 0
            else:
                assert count > 0
                # The first color band ends before scanline 106, well above the status icons.
                for index in range(count):
                    first = machine.readPointer(machine.address("PlayerGraphicsDriver__objectFirst", offset=2 * index))
                    length = machine.readPointer(
                        machine.address("PlayerGraphicsDriver__objectLength", offset=2 * index)
                    )
                    assert 36 <= first < first + length <= 106, (kind, index, first, length)
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == 1
            machine.commitFrame()

    @MachineTestCase.cases(standard=VideoStandard)
    def testBlueHeartPopupUsesAwardedMultiplier(self, standard):
        for before, after, image in ((1, 2, 173), (2, 3, 174), (3, 5, 175), (5, 5, 176)):
            machine = self.createMachine(LadyBugMachine, standard=standard)
            machine.prepareBoard(ladybugCell=(0, 0), pickups={(0, 0): "Pickup__HEART", (10, 9): "Pickup__FLOWER"})
            machine.writeByte("World__score__multiplier", before)
            machine.writeWord("World__colorCycle__elapsed", 179)

            def publish():
                pc = machine.cpu.pc
                machine.commitFrame()
                machine.cpu.pc = pc

            machine.call("Presentation__submit", onEntry={"VBIService__waitForClockChange": publish})
            assert machine.cpu.a == 1
            # Miss the pickup sample, then reject the first attempt by omitting PF3.
            machine.writeByte("FrameDriver__playerReady", 1)
            machine.advanceGame(ticks=1)
            machine.call("Presentation__step", clock=1)
            machine.writeByte("FrameDriver__playerReady", 0)
            machine.stub("ColorDriver__set")
            machine.advanceGame(ticks=1)
            machine.call("Presentation__step", clock=2)
            assert machine.readByte("FrameDriver__playerReady") == 0
            machine.clearStubs()
            machine.advanceGame(ticks=1)
            machine.call("Presentation__step", clock=3)
            assert machine.readByte("FrameDriver__playerReady") == 1
            assert machine.readByte("PlayerGraphicsDriver__submit__image") == image
            assert machine.readScore() == 100 * before
            machine.call("FramePresenter__prepare")
            assert machine.readByte("FrameView__data__multiplier") == after

    def testStationaryLadybugTracksPopupChanges(self):
        machine = self.createMachine(LadyBugMachine)
        machine.startPlay()
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        for sample, pause, multiplier, awarded in (
            (1, 0, 1, 1),
            (2, 30, 2, 1),
            (3, 0, 2, 2),
            (4, 30, 2, 2),
            (5, 0, 2, 2),
        ):
            machine.writeByte("World__board__pauseFrames", pause)
            machine.writeByte("World__score__multiplier", multiplier)
            machine.call("LadybugPresenter__submitPlayerFrame", sample=sample)
            assert machine.readByte("FrameDriver__playerReady") == 1
            assert machine.readByte("LadybugView__data__popup") == bool(pause)
            if pause:
                assert machine.readByte("LadybugView__data__multiplier") == awarded
            machine.writeByte("VBIService__vblankClock", sample)
            machine.commitFrame()
            assert machine.readByte("FrameDriver__playerReady") == 0

        # A direction reset or animation change can select another walk image at the same position.
        machine.writeByte("World__ladybug__body__anim", 3)
        machine.call("LadybugPresenter__submitPlayerFrame", sample=6)
        assert machine.readByte("FrameDriver__playerReady") == 1
        assert machine.readWord("LadybugView__data__phase") == 3

    def testRejectedLadybugPoseIsRetriedWithoutMovement(self):
        machine = self.createMachine(LadyBugMachine)
        machine.startPlay()
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        # Omit PF3 staging so the frame driver rejects this player transaction.
        machine.stub("ColorDriver__set")
        machine.call("LadybugPresenter__submitPlayerFrame", sample=10)
        assert machine.readByte("FrameDriver__playerReady") == 0

        machine.clearStubs()

        def observeSubmission():
            assert machine.readByte("LadybugPresenter__queuedSample") == 11
            assert machine.readByte("LadybugView__data__x") == machine.readByte("World__ladybug__body__x")

        machine.call(
            "LadybugPresenter__submitPlayerFrame",
            sample=11,
            onEntry={"FrameDriver__submitPlayerFrame": observeSubmission},
        )
        assert machine.readByte("FrameDriver__playerReady") == 1
        assert machine.readByte("FrameDriver__playerDue") == 12
        machine.writeByte("VBIService__vblankClock", 11)
        machine.commitFrame()
        machine.call("LadybugPresenter__submitPlayerFrame", sample=12)
        assert machine.readByte("FrameDriver__playerReady") == 0

    @staticmethod
    def _assertStatusIconsClear(machine):
        # The player driver records physical scanlines as contiguous 16-bit words.
        count = machine.readByte("PlayerGraphicsDriver__objectCount")
        assert count > 0
        for index in range(count):
            player = machine.readArrayByte("PlayerGraphicsDriver__objectPlayer", index=index)
            if player < 2:
                first = machine.readPointer(machine.address("PlayerGraphicsDriver__objectFirst", offset=2 * index))
                length = machine.readPointer(machine.address("PlayerGraphicsDriver__objectLength", offset=2 * index))
                assert first + length <= 224 or first >= 231, (player, first, length)

    def _startFanfareBoard(self, standard, word):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.startPlay()
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.writeByte("Presentation__acceptedMode", "Game__Mode__PLAY")
        machine.interrupt()  # Release startup silence before submitting LETTERS.
        machine.writeByte("VBIService__vblankClock", 230)
        machine.call("World__game__cheat", command="Cheats__Command__" + word)
        machine.call("Presentation__step", clock=230)
        machine.call("Presentation__submit")
        return machine

    def _enterReward(self, standard, word, busy):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        extra = word == "EXTRA"
        machine.prepareBoard(
            ladybugCell=(0, 0), pickups={(0, 0): "Pickup__LETTER_" + word[-1], (10, 10): "Pickup__FLOWER"}
        )
        machine.writeArrayByte("World__letters__masks", 15 if extra else 63, index=int(extra))
        machine.writeWord("World__colorCycle__elapsed", 31 if extra else 0)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        machine.writeByte("Presentation__acceptedMode", "Game__Mode__PLAY")
        # Start early enough for the silent pause to cross clock wrap naturally.
        machine.writeByte("VBIService__vblankClock", 172)
        machine.advanceGame(ticks=1)
        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__FANFARE")
        # Startup silence still owns the queue when the last letter is collected.
        machine.call("Presentation__step", clock=1)
        assert machine.readWord("AudioPresenter__pending") == machine.symbol("Sfx__" + word)
        machine.call("Presentation__submit")
        machine.interrupt()
        machine.advanceGame(ticks=1)
        machine.call("Presentation__step", clock=2)
        assert machine.readByte("SoundDriver__soundId") == machine.symbol("SoundDriver__Sound__LETTERS")
        machine.call("Presentation__submit")
        letters = machine.symbol("SoundDriver__Sound__LETTERS")
        # FLOWER can play over music. Even a continuous gameplay cue must not delay the reward.
        noise = machine.symbol("Sfx__FLOWER") if busy else 0
        for tick in range(67):
            machine.interrupt()
            assert machine.readBytes("SoundDriver__audioOwner", 2) == bytes([letters, letters])
            assert machine.readByte("SceneLoader__baseScene") == machine.symbol("GraphicsDriver__Scene__BOARD")
            machine.advanceGame(ticks=1)
            machine.writeWord("Game__sfx", machine.readWord("Game__sfx") | noise)
            machine.call("Presentation__step", clock=tick + 3)
            machine.call("Presentation__submit")
            assert machine.readByte("SoundDriver__audioState") == 0

        # Keep the blinking board visible in silence, even across clock wrap.
        for tick in range(60):
            machine.interrupt()
            machine.advanceGame(ticks=1)
            machine.writeWord("Game__sfx", machine.readWord("Game__sfx") | noise)
            machine.call("Presentation__step", clock=tick + 70)
            machine.call("Presentation__submit")
            assert machine.readBytes("SoundDriver__audioOwner", 2) == bytes([255, 255])
            assert machine.readByte("SoundDriver__audioState") == 0
            assert machine.readByte("SceneLoader__baseScene") == machine.symbol("GraphicsDriver__Scene__BOARD")
            assert machine.readByte("SceneLoader__displayDark") == 0
        machine.interrupt()
        # Hold the graphics queue busy for one attempt. Reward music cannot enter the queue while the display is dark.
        machine.writeByte("FrameDriver__playerReady", 1)
        machine.call("Presentation__submit")
        assert machine.readByte("SceneLoader__baseScene") == machine.symbol("GraphicsDriver__Scene__BOARD")
        machine.writeByte("FrameDriver__playerReady", 0)
        publications = []

        def occupyAudio():
            machine.writeByte("SoundDriver__soundId", "SoundDriver__Sound__SILENCE")
            machine.writeByte("SoundDriver__audioState", "SoundDriver__State__READY")

        def publish():
            assert machine.readByte("SceneLoader__displayDark") == 1
            assert machine.readByte("SoundDriver__audioState") == 0
            self._assertStatusIconsClear(machine)
            pc = machine.cpu.pc
            machine.commitFrame()
            machine.cpu.pc = pc
            publications.append(machine.readByte("SceneLoader__displayDark"))
            if busy and not extra:
                occupyAudio()

        cycles = machine.call("Presentation__submit", onEntry={"VBIService__waitForClockChange": publish})
        assert publications == [0]
        assert machine.cpu.a == 0
        assert machine.readByte("SceneLoader__baseScene") == machine.symbol("GraphicsDriver__Scene__CARD")
        playfield = machine.address("GraphicsDriver__screen", offset=8 * 40)
        assert machine.readBytes(playfield, 11 * 40) == machine.tileMapBytes(word.title()), word
        music = machine.symbol("SoundDriver__Sound__FANFARE" if extra else "SoundDriver__Sound__SPECIAL")
        # The scene publication above is the first of 15 stationary refreshes.
        introTicks = 14 if extra else 0
        poses = []
        if extra:
            poses.append(
                tuple(machine.readByte("PlayerGraphicsDriver__submit__" + field) for field in ("x", "line", "image"))
            )
        for tick in range(introTicks):
            pose = self._refreshReward(machine)
            if pose:
                poses.append(pose)
            machine.advanceGame(ticks=1)
            assert machine.readBytes("SoundDriver__audioOwner", 4) == bytes([255] * 4)
            if busy and tick == introTicks - 1:
                occupyAudio()
            machine.call("RewardPresenter__submit", entering=0)
            if tick == introTicks - 1:
                # The presenter reports picture acceptance, including the first walk step.
                assert machine.cpu.a == int(not busy)
        if busy:
            assert machine.readByte("SoundDriver__soundId") == machine.symbol("SoundDriver__Sound__SILENCE")
            pose = self._refreshReward(machine)
            assert pose is None

            def unexpectedRedraw():
                raise AssertionError("Retrying music must leave the visible reward intact")

            machine.call("RewardPresenter__submit", entering=0, onEntry={"RewardView__enter": unexpectedRedraw})
            assert machine.cpu.a == int(extra)  # SPECIAL retries music alone.
        assert machine.readByte("SoundDriver__soundId") == music
        assert machine.readByte("SoundDriver__audioState") == machine.symbol("SoundDriver__State__READY")
        if extra:
            stride = machine.symbol("ImageSelectionAssets__LADYBUG_STRIDE")
            down = machine.readBytes(
                "ImageSelectionAssets__LADYBUG_WALK", stride, index=machine.symbol("Dir__DOWN") * stride
            )
            assert poses == [(76, 40, down[phase]) for phase in (1, 2, 3, 0)]
            assert machine.readByte("FrameDriver__ready") == 1
        self.evidence = dict(entryCyclesWithPublication=cycles, musicRefreshes=347 if extra else 271)
        return machine

    def _refreshReward(self, machine):
        # Only a bank swap publishes the submitted pose. Inspect it before the next preparation.
        previous = machine.readByte("PlayerGraphicsDriver__shownBank")
        machine.interrupt()
        bank = machine.readByte("PlayerGraphicsDriver__shownBank")
        if bank == previous:
            return None
        self._assertStatusIconsClear(machine)
        assert machine.readByte("FrameDriver__ready") == 0
        x = machine.readByte("PlayerGraphicsDriver__submit__x")
        line = machine.readByte("PlayerGraphicsDriver__submit__line")
        image = machine.readByte("PlayerGraphicsDriver__submit__image")
        top = line + machine.readByte("PlayerGraphicsDriver__firstLine")
        slots = machine.symbol("PlayerGraphicsDriver__OBJECT_CAPACITY")
        assert machine.readArrayByte(f"PlayerGraphicsDriver__retained{bank}", index=slots) == top
        blend = machine.readBytes("PlayerGraphicsDriver__submittedBlend", 6)
        for band, end in enumerate((106, 154, 186, 222), start=1):
            if top < end:
                assert blend[band], (top, band)
                if top + 16 <= end:
                    break
        return x, line, image

    def _actorEntries(self, standard):
        """Visible slots retain their poses on both rejected and accepted entry attempts."""
        machine = self.createMachine(LadyBugMachine, standard=standard)
        leaves = (
            "PlayView__enter",
            "PlayView__prepareCompleteFrame",
            "FrameDriver__beginFrame",
            "FrameDriver__finishQueue",
            "VBIService__waitForVBlank",
            "AudioPresenter__submitPendingCue",
        )
        machine.stub(*leaves)
        cases = 0
        insectCount = machine.symbol("Insect__COUNT")
        speciesCount = machine.symbol("Insect__SPECIES_COUNT")
        seenSpecies = set()
        for mode, direction, firstSpecies in itertools.product(
            ("PLAY", "DEMO"), ("UP", "DOWN", "LEFT", "RIGHT"), range(0, speciesCount, insectCount)
        ):
            machine.writeByte("Presentation__acceptedMode", "Game__Mode__CARD")
            machine.writeByte("Game__mode", "Game__Mode__" + mode)
            machine.writeWord("Game__clock", 1)
            for accepted in (False, True):
                for slot in range(machine.symbol("Insect__COUNT")):
                    machine.writeArrayByte("World__insects__state", "Insect__State__ACTIVE", index=slot)
                    machine.writeArrayByte("World__insects__body__dir", "Dir__" + direction, index=slot)
                    machine.writeArrayByte("World__insects__species", (firstSpecies + slot) % speciesCount, index=slot)
                seenSpecies.update((firstSpecies + slot) % speciesCount for slot in range(insectCount))
                # The Playfield schedule cannot start until the entry picture is accepted.
                machine.writeByte("VBIService__vblankClock", 0)
                machine.writeByte("FrameSchedule__nextPlayfieldFrame", 0)
                composed = []

                def observeEntry():
                    # The stubbed PlayView.enter normally opens the coordinated frame.
                    machine.writeByte("FrameDriver__imageState", "FrameDriver__State__BUILDING")
                    machine.writeByte("FrameDriver__splitPublication", 0)
                    composed.append(True)
                    shift = machine.symbol("InsectsView__Data__DIRECTION_BITS")
                    for slot in range(machine.symbol("Insect__COUNT")):
                        packed = machine.readArrayByte("InsectsView__data__speciesDirections", index=slot)
                        assert packed & ((1 << shift) - 1) == machine.symbol("Dir__" + direction)
                        assert packed >> shift == machine.readArrayByte("World__insects__species", index=slot)

                self._refreshWithSubmission(
                    machine,
                    accepted=accepted,
                    onEntry={
                        "PlayView__enter": observeEntry,
                        "VBIService__waitForVBlank": lambda: machine.writeByte("FrameDriver__ready", 0),
                    },
                )
                assert len(composed) == 1
                # Entry submits the first board update, leaving the second deadline scheduled.
                nextBoard = 2 * PLAYFIELD_REFRESHES if accepted else 0
                assert machine.readByte("FrameSchedule__nextPlayfieldFrame") == nextBoard
                expected = mode if accepted else "CARD"
                assert machine.readByte("Presentation__acceptedMode") == machine.symbol("Game__Mode__" + expected)
                cases += 1
        assert seenSpecies == set(range(speciesCount)), seenSpecies
        return dict(cases=cases, species=len(seenSpecies))

    def _refreshWithSubmission(self, machine, *, accepted, onEntry=None):
        """Supply a simulated submission result; callers own stubs and observations."""
        machine.writeByte("FrameDriver__ready", 0)
        machine.writeByte("FrameDriver__imageState", "FrameDriver__State__IDLE")

        def submit():
            machine.cpu.a = int(accepted)
            state = "ACCEPTED" if accepted else "BLOCKED"
            machine.writeByte("FrameDriver__imageState", "FrameDriver__State__" + state)
            machine.writeByte("FrameDriver__ready", int(accepted))

        machine.call("Presentation__submit", onEntry={**(onEntry or {}), "FrameDriver__finishQueue": submit})
