"""PresentationPacingTests.py
LadyBug unit tests

Verify mode/phase admission, refresh settings and the application's VBI wait.

Ownership: Presentation pacing policy.
Dependencies: native Presentation policy and linked constants.
"""

from Library.TestKit import MachineTestCase
from Tests.LadyBug.Support.VideoStandards import MINIMUM_FRAME_REFRESHES, PLAYFIELD_REFRESHES


class PresentationPacingTests(MachineTestCase):
    # Exercise screen dispatch and pacing with drawing, audio and driver calls stubbed.

    STUB_ENTRIES = (
        "AudioPresenter__enterTitle",
        "AudioPresenter__submitTitleSilence",
        "BoardChangesPresenter__clearChanges",
        "CardPresenter__prepareInputs",
        "CardView__enter",
        "EasterEggPresenter__enter",
        "EasterEggPresenter__submitMusicIfPending",
        "FrameDriver__beginFrame",
        "FrameDriver__finishQueue",
        "FramePresenter__enter",
        "FramePresenter__prepare",
        "GameOverView__prepare",
        "InsectsPresenter__prepareSpecies",
        "InstructionPresenter__prepareEntryInputs",
        "InstructionPresenter__prepareInputs",
        "InstructionView__enter",
        "InstructionView__prepare",
        "PlayPresenter__prepareCompleteInputs",
        "PlayView__enter",
        "PlayView__prepareCompleteFrame",
        "PlayView__prepareFanfareFrame",
        "TitlePresenter__prepareFrame",
        "TitleView__enter",
        "EasterEggView__prepare",
    )

    def testVblankWaitUsesTheCompletedTickAndRereadsTheClock(self):
        actor = self.createMachine()
        actor.writeByte("VBIService__vblankClock", 0)
        checks = 0

        def checkProgress():
            nonlocal checks
            checks += 1
            assert checks < 16, "VBI clock change did not satisfy the wait"

        actor.call("VBIService__waitForClockChange", after=255, beforeStep=checkProgress)

        actor.writeByte("VBIService__vblankClock", 255)
        checks = 0

        def advanceDuringWait():
            checkProgress()
            if checks == 8:
                actor.writeByte("VBIService__vblankClock", 0)

        actor.call("VBIService__waitForClockChange", after=255, beforeStep=advanceDuringWait)
        assert checks >= 8, "Equal clocks must wait for VBI"

    def testModeAndEntryPacing(self):
        # Paced pictures can start on either simulation tick.
        pacingCases = 0
        actor = self.createMachine()
        actor.stub(*self.STUB_ENTRIES)
        play = actor.symbol("Game__Mode__PLAY")
        demo = actor.symbol("Game__Mode__DEMO")
        card = actor.symbol("Game__Mode__CARD")
        for modeName in ("TITLE", "INSTRUCTION", "DEMO", "CARD", "PLAY", "CLEAR", "DEAD", "FANFARE", "OVER"):
            mode = actor.symbol("Game__Mode__" + modeName)
            interval = MINIMUM_FRAME_REFRESHES if mode in (play, demo) else 0
            if modeName in ("INSTRUCTION", "FANFARE"):
                interval = 2
            if modeName == "FANFARE":
                # This table exercises the blinking board before reward entry.
                actor.writeByte("SoundDriver__audioOwner", "SoundDriver__Sound__LETTERS")
            if modeName == "OVER":
                interval = 4
            for phase in (0, 1):
                for entered in (False, True):
                    if mode in (play, demo) and not entered:
                        continue
                    actor.writeByte("World__game__mode", mode)
                    actor.writeWord("Game__clock", phase)
                    actor.writeByte("Presentation__acceptedMode", 255 if entered else mode)
                    actor.writeByte("FrameDriver__ready", 0)
                    actor.writeByte("FrameDriver__imageState", "FrameDriver__State__BUILDING")
                    actor.writeByte("FrameDriver__minimumFrameRefreshes", 255)
                    submissions = []

                    def recordSubmission():
                        submissions.append(True)
                        # Stop at the handoff so a successful Play entry cannot start a live queue.
                        actor.cpu.a = 0

                    actor.call("Presentation__submit", onEntry={"FrameDriver__finishQueue": recordSubmission})
                    if (phase == 0 and interval == 0) or (mode == card and not entered):
                        expected = 255  # Early-out must preserve the previous setting.
                        expectedSubmissions = 0
                    else:
                        expectedSubmissions = 1
                        expected = interval
                    assert actor.readByte("FrameDriver__minimumFrameRefreshes") == expected, (
                        "pacing",
                        mode,
                        phase,
                        entered,
                    )
                    assert len(submissions) == expectedSubmissions, (modeName, phase, entered, submissions)
                    pacingCases += 1

        self.evidence = dict(presenter_pacing_cases=pacingCases)

    @MachineTestCase.cases(mode=("PLAY", "DEMO"))
    def testLivePlaySchedulesTheBoardWhilePlayerPublicationIsPending(self, mode):
        actor = self.createMachine()
        actor.stub("FrameDriver__finishQueue", "PlayView__preparePlayfield")
        actor.writeByte("World__game__mode", "Game__Mode__" + mode)
        actor.writeByte("Presentation__acceptedMode", "Game__Mode__" + mode)
        actor.writeByte("FrameDriver__playerReady", 1)
        actor.writeByte("FrameDriver__minimumFrameRefreshes", 255)
        clock = 254
        firstDue = (clock + PLAYFIELD_REFRESHES) & 255
        actor.writeByte("VBIService__vblankClock", clock)
        actor.writeByte("FrameSchedule__nextPlayfieldFrame", firstDue)
        deadlines = []

        def recordDeadline():
            deadlines.append(actor.readByte("FrameDriver__beginPlayfieldFrame__due"))

        prepared = []
        hooks = {
            "FrameDriver__beginPlayfieldFrame": recordDeadline,
            "PlayView__preparePlayfield": lambda: prepared.append(True),
        }
        actor.writeByte("FrameDriver__imageState", "FrameDriver__State__BLOCKED")
        actor.call("Presentation__submit", onEntry=hooks)
        assert actor.readByte("FrameSchedule__nextPlayfieldFrame") == firstDue
        assert prepared == []

        actor.writeByte("FrameDriver__imageState", "FrameDriver__State__IDLE")
        actor.call("Presentation__submit", onEntry=hooks)
        assert deadlines == [firstDue, firstDue]
        assert prepared == [True]
        assert actor.readByte("FrameSchedule__nextPlayfieldFrame") == (firstDue + PLAYFIELD_REFRESHES) & 255
        assert actor.readByte("FrameDriver__playerReady") == 1
        assert actor.readByte("FrameDriver__minimumFrameRefreshes") == 255

    def testPendingPlayerDefersStatusButKeepsMazeChanges(self):
        actor = self.createMachine()
        actor.stub(
            "FrameView__prepareHeader",
            "BoardRenderer__renderPlayChange",
            "StatusRenderer__render",
            "InsectsView__prepare",
            "TimeBarRenderer__render",
        )
        draws = []
        hooks = {
            "BoardRenderer__renderPlayChange": lambda: draws.append("maze"),
            "StatusRenderer__render": lambda: draws.append("status"),
        }
        actor.writeByte("PlayView__data__changedColumn", 255)
        actor.writeByte("PlayView__data__changedTurnstile", 255)
        actor.writeByte("FrameDriver__playerReady", 1)
        actor.call("PlayView__preparePlayfield", onEntry=hooks)
        assert draws == []

        actor.writeByte("PlayView__data__changedTurnstile", 0)
        actor.call("PlayView__preparePlayfield", onEntry=hooks)
        assert draws == ["maze"]

        actor.writeByte("PlayView__data__changedTurnstile", 255)
        actor.writeByte("FrameDriver__playerReady", 0)
        actor.call("PlayView__preparePlayfield", onEntry=hooks)
        assert draws == ["maze", "status"]

    def testPendingPublicationSkipsPreparationAndSubmission(self):
        actor = self.createMachine()
        actor.stub(*self.STUB_ENTRIES)
        called = []
        actor.writeByte("Game__mode", "Game__Mode__TITLE")
        actor.writeWord("Game__clock", 1)
        actor.writeByte("TitleView__Data__clock", 0x34)
        actor.writeByte("Presentation__acceptedMode", 0xFF)
        actor.writeByte("FrameDriver__ready", 1)
        actor.writeByte("FrameDriver__imageState", "FrameDriver__State__ACCEPTED")
        actor.writeByte("FrameDriver__minimumFrameRefreshes", 0xFF)
        protected = {
            "Presentation__acceptedMode": 1,
            "FrameDriver__ready": 1,
            "FrameDriver__imageState": 1,
            "FrameDriver__minimumFrameRefreshes": 1,
        }
        before = actor.captureMemory(protected)

        actor.call("Presentation__submit", onEntry=dict.fromkeys(self.STUB_ENTRIES, lambda: called.append(True)))
        assert actor.cpu.a == 0
        assert called == [], called
        assert actor.captureMemory(protected) == before
        assert actor.readByte("TitleView__Data__clock") == 0x34
