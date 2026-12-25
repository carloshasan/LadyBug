"""PaletteIntegrationTests.py
LadyBug integration tests

Scene loading, PMG submission and View color staging are independent integration contracts.

Ownership: Named contract scenarios, each with fresh state.
Dependencies: Linked artifacts and shared test support.
"""

from hashlib import sha256

from Library.TestKit import VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.Palette import NTSC_SCENES_SHA256, PaletteTestCase


class PaletteIntegrationTests(PaletteTestCase):
    # Keep View color selection and ColorDriver native; drawing is outside this contract.
    requiresCpu = True

    DRAWING_ENTRIES = (
        "BoardRenderer__renderInstructionChanges",
        "BoardRenderer__renderPlayChange",
        "FrameView__prepareHeader",
        "HighScoreRenderer__render",
        "InsectsView__prepare",
        "LadybugView__prepare",
        "LegendRenderer__render",
        "PlayerGraphicsDriver__submit",
        "StatusRenderer__render",
        "TimeBarRenderer__render",
    )

    def testStatusPlayersSwitchOnlyAtFinalDli(self):
        for standard, red, blue, mouth in (
            (VideoStandard.NTSC, 0x46, 0x98, 0xEA),
            (VideoStandard.PAL, 0x36, 0x88, 0xCA),
        ):
            machine = LadyBugMachine.fromArtifacts(self.artifacts, standard=standard)
            pose = machine.readArrayByte("ImageSelectionAssets__LADYBUG_WALK", index=0)
            icons = machine.readBytes("StatusIconsRed__PIXELS", 14)
            for scene in ("CARD", "EXTRA", "SPECIAL", "BOARD"):
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
                # Draw on both banks, then reuse each without the ladybug to clear its old span.
                for frame, bank in enumerate((1, 0, 1, 0)):
                    drawLadybug = frame < 2
                    machine.call("FrameDriver__beginFrame")
                    if drawLadybug:
                        # The bottom-row pose must survive every intermediate playfield interrupt.
                        machine.call("PlayerGraphicsDriver__submit", image=pose, x=32, line=182)
                    machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
                    assert machine.cpu.a == 1
                    machine.interrupt()
                    assert machine.readByte("PlayerGraphicsDriver__shownBank") == bank
                    positions = bytes((80, 80)) if drawLadybug else bytes(2)
                    colors = bytes((red, mouth)) if drawLadybug else bytes(2)
                    statusPart = 2 if scene == "BOARD" else 5
                    assert machine.readByte("PlayerGraphicsDriver__bandCount") == statusPart + 1
                    for part in range(statusPart):
                        assert machine.readBytes(0xD000, 2) == positions, (standard, scene, frame, part)
                        assert machine.readBytes(0xD012, 2) == colors, (standard, scene, frame, part)
                        machine.interrupt(dli=True)
                    assert machine.readBytes(0xD000, 2) == bytes((56, 78))
                    assert machine.readBytes(0xD012, 2) == bytes((red, red))
                    assert machine.readByte(0xD016) == blue
                    players = machine.readBytes(f"PlayerGraphicsDriver__pixels{bank}", 512)
                    assert players[224:231] + players[480:487] == icons, (standard, scene, frame)

            # Instruction also uses the second DLI but has no status players.
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__INSTRUCTION")
            machine.call("FrameDriver__beginFrame")
            machine.call("FrameDriver__submitFrame", minimumRefreshes=0)
            assert machine.cpu.a == 1
            machine.commitFrame()
            assert machine.readBytes(0xD000, 2) == bytes(2)
            assert machine.readBytes(0xD012, 2) == bytes(2)

    def testSceneColorsReachBothRasterBanks(self):
        ntsc, pal = self.ntsc, self.pal
        imageColors = self.imageColors
        sceneReference = {}
        ntscSceneBytes = bytearray()
        translation = dict(zip(ntsc, pal))
        for standard in VideoStandard:
            # Scene loader -> palette lookup -> color writes in both raster banks.
            for scene in ("TITLE", "BOARD", "CARD", "INSTRUCTION", "TITLE_CREDIT"):
                machine = LadyBugMachine.fromArtifacts(self.artifacts, standard=standard)
                assert machine.readBytes(self.sprites.color0, len(imageColors)) == imageColors
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
                colors = machine.rasterColors()
                if standard == VideoStandard.NTSC:
                    sceneReference[scene] = colors
                    ntscSceneBytes.extend(value for record in colors for value in record)
                else:
                    expected = [
                        (bank, part, register, translation[value])
                        for bank, part, register, value in sceneReference[scene]
                    ]
                    assert colors == expected, scene

        assert sha256(ntscSceneBytes).hexdigest() == NTSC_SCENES_SHA256
        self.evidence = dict(scene_bank_cases=20)

    @PaletteTestCase.cases(standard=VideoStandard)
    def testImageColorsReachPmgPlanes(self, standard):
        ntsc, pal = self.ntsc, self.pal
        imageCount = self.sprites.count
        imageColors = self.imageColors
        submittedPlanes = 0
        palette = ntsc if standard == VideoStandard.NTSC else pal
        # Image color indexes -> PMG driver -> hardware values for each plane.
        machine = LadyBugMachine.fromArtifacts(self.artifacts, standard=standard)
        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__BOARD")
        # The first walking pose begins the PMG image-ID range.
        imageFirst = machine.readArrayByte("ImageSelectionAssets__LADYBUG_WALK", index=0)
        machine.call("FrameDriver__beginFrame")
        for imageIndex in range(imageCount):
            machine.call("PlayerGraphicsDriver__clearSubmissions")
            machine.call("PlayerGraphicsDriver__submit", image=imageFirst + imageIndex, x=32, line=96)
            planes = machine.readArrayByte(self.sprites.planes, index=imageIndex)
            assert machine.readByte("PlayerGraphicsDriver__objectCount") == planes, (standard, imageIndex)
            if imageIndex == 0 and standard == VideoStandard.PAL:
                # The walking Ladybug's two PMG planes overlap to form the yellow spots.
                shell, mouth = machine.readBytes("PlayerGraphicsDriver__objectColor", 2)
                assert mouth == 0xCA and (shell | mouth) == 0xFE
            for plane in range(planes):
                index = imageColors[plane * imageCount + imageIndex]
                assert machine.readArrayByte("PlayerGraphicsDriver__objectColor", index=plane) == palette[index], (
                    standard,
                    imageIndex,
                    plane,
                )
                submittedPlanes += 1

        self.evidence = dict(submitted_planes=submittedPlanes)

    @PaletteTestCase.cases(standard=VideoStandard)
    def testViewColorsReachInactiveRasterBank(self, standard):
        ntsc, pal = self.ntsc, self.pal
        dynamicCases = 0
        palette = ntsc if standard == VideoStandard.NTSC else pal
        # View color choice -> ColorDriver -> inactive raster bank. Only
        # subordinate drawing is stubbed; prompt blinking and disc tones stay native.
        for view in ("InstructionView", "PlayView", "TitleView"):
            scene = {"InstructionView": "INSTRUCTION", "PlayView": "BOARD", "TitleView": "TITLE"}[view]
            for case in range(2 if view == "TitleView" else 3):
                # Inspect pristine scene rows before publication installs dynamic raster code.
                machine = LadyBugMachine.fromArtifacts(self.artifacts, standard=standard)
                machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
                machine.call("FrameDriver__beginFrame")
                machine.stub(*self.DRAWING_ENTRIES)
                if view == "TitleView":
                    machine.writeByte("TitleView__data__clock", case << 4)
                    index = (
                        machine.symbol("GraphicsDriver__Color__EMERALD")
                        if case
                        else machine.symbol("GraphicsDriver__Color__BLACK")
                    )
                else:
                    tone = ("RED", "YELLOW", "BLUE")[case]
                    owner = "LadybugView" if view == "PlayView" else view
                    machine.writeByte(owner + "__data__color", "Color__" + tone)
                    index = machine.symbol("GraphicsDriver__Color__" + tone)
                captured = []

                def capture():
                    captured.append(machine.readByte("ColorDriver__set__color"))

                prepare = "prepareCompleteFrame" if view == "PlayView" else "prepare"
                machine.call(f"{view}__{prepare}", onEntry={"ColorDriver__set": capture})
                assert captured == [index], (standard, view, case, captured)
                colors = machine.rasterColors()
                inactive = 1 - machine.readByte("FrameDriver__shownRaster")
                register = machine.symbol(
                    "GraphicsDriver__ColorRegister__PF0"
                    if view == "TitleView"
                    else "GraphicsDriver__ColorRegister__PF3"
                )
                staged = [
                    value
                    for bank, part, colorRegister, value in colors
                    if bank == inactive and part == 1 and colorRegister == register
                ]
                assert staged == [palette[index]], (standard, view, case, staged)

                dynamicCases += 1

        self.evidence = dict(dynamic_view_cases=dynamicCases)
