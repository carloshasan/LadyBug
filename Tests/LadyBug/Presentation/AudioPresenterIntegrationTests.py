"""AudioPresenterIntegrationTests.py
LadyBug integration tests

Verify title ordering and gameplay cue retention through the real sound queue.

Ownership: AudioPresenter queue/retry contracts and title music ordering.
Dependencies: Native presenter and sound driver calls.
"""

import json
from pathlib import Path

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class AudioPresenterIntegrationTests(MachineTestCase):
    def testIdleRequiresAnEmptyQueueAndAllChannelsReleased(self):
        machine = self.createMachine(LadyBugMachine)
        # Startup SILENCE is queued even though no channel is playing.
        machine.call("SoundDriver__isIdle")
        assert machine.cpu.a == 0
        machine.interrupt()
        machine.call("SoundDriver__isIdle")
        assert machine.cpu.a == 1

        # A cue retained in presentation has not reached the driver yet.
        machine.call("AudioPresenter__captureCues", mode="Game__Mode__FANFARE", cues="Sfx__EXTRA")
        machine.call("AudioPresenter__isGameplayAudioIdle")
        assert machine.cpu.a == 0
        machine.call("AudioPresenter__submitPendingCue")
        machine.call("SoundDriver__isIdle")
        assert machine.cpu.a == 0
        machine.interrupt()
        for channel in range(4):
            owners = bytearray([255] * 4)
            owners[channel] = machine.symbol("SoundDriver__Sound__FLOWER")
            machine.writeBytes("SoundDriver__audioOwner", owners)
            machine.call("SoundDriver__isIdle")
            assert machine.cpu.a == 0, channel
        machine.writeBytes("SoundDriver__audioOwner", bytes([255] * 4))
        machine.call("AudioPresenter__isGameplayAudioIdle")
        assert machine.cpu.a == 1

    def testBankPlaybackMatchesEveryAuthoredTick(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SoundDriver__commit")
        source = Path(__file__).parents[3] / "Resources/LadyBug/Audio/SoundBank.json"
        sounds = json.loads(source.read_text())
        cycles = []
        for name, sound in sounds.items():
            soundId, channels = sound["id"], sound["channels"]
            # Expand durations independently of the linked pointer and countdown format.
            tracks = [
                [
                    (frequency, control, left)
                    for ticks, frequency, control in channels.get(str(channel), [])
                    for left in reversed(range(ticks))
                ]
                for channel in range(1, 5)
            ]
            machine.call("SoundDriver__submit", sound=soundId)
            assert machine.cpu.a == 1
            for tick in range(max(map(len, tracks)) + 1):
                cycles.append(machine.call("SoundDriver__commit"))
                for channel, track in enumerate(tracks):
                    registers = machine.readBytes(0xD200 + 2 * channel, 2)
                    owner = machine.readArrayByte("SoundDriver__audioOwner", index=channel)
                    remaining = machine.readArrayByte("SoundDriver__audioDuration", index=channel)
                    if tick < len(track):
                        assert owner == soundId, (name, channel, tick)
                        assert (*registers, remaining) == track[tick], (name, channel, tick)
                    else:
                        assert (owner, registers[1], remaining) == (255, 0, 0), (name, channel, tick)
        self.evidence = dict(sounds=len(sounds), ticks=len(cycles), totalCycles=sum(cycles), peakCycles=max(cycles))

    @MachineTestCase.cases(channel=range(4))
    def testSoundRecordsCrossPagesAndEndOnTheExactTick(self, channel):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SoundDriver__commit")
        # Borrow an idle screen page. First advance crosses a page boundary.
        start = machine.symbol("GraphicsDriver__screen") + 254
        machine.writeBytes(start, (1, 42, 161, 2, 70, 164, 0, 255, 255))
        pointer = machine.symbol("SoundDriver__audioPointerBytes") + 2 * channel
        machine.writeBytes(pointer, start.to_bytes(2, "little"))
        machine.writeArrayByte("SoundDriver__audioOwner", 0, index=channel)
        for frequency, control, remaining, advance in (
            (42, 161, 0, 3),
            (70, 164, 1, 6),
            (70, 164, 0, 6),
            (70, 0, 0, None),
        ):
            machine.call("SoundDriver__commit")
            assert machine.readBytes(0xD200 + 2 * channel, 2) == bytes((frequency, control))
            assert machine.readArrayByte("SoundDriver__audioDuration", index=channel) == remaining
            if advance is not None:
                assert machine.readPointer(pointer) == start + advance
            else:
                assert machine.readByte(pointer + 1) == 0
                assert machine.readArrayByte("SoundDriver__audioOwner", index=channel) == machine.symbol(
                    "SoundDriver__AUDIO_NONE"
                )

    def testFlowerOverlaysOnlyTheFourthChannelDuringMusic(self):
        machine = self.createMachine(LadyBugMachine)
        machine.interrupt()
        music = machine.symbol("SoundDriver__Sound__LEVEL_START")
        flower = machine.symbol("SoundDriver__Sound__FLOWER")
        machine.call("SoundDriver__submit", sound=music)
        machine.interrupt()
        cursors = machine.readBytes("SoundDriver__audioPointerBytes", 6)
        registers = machine.readBytes(0xD200, 6)
        remaining = machine.readBytes("SoundDriver__audioDuration", 3)
        assert min(remaining) > 1

        machine.call("SoundDriver__submit", sound=flower)
        machine.interrupt()
        assert machine.readBytes("SoundDriver__audioOwner", 4) == bytes([music, music, music, flower])
        assert machine.readBytes("SoundDriver__audioPointerBytes", 6) == cursors
        assert machine.readBytes(0xD200, 6) == registers
        assert machine.readBytes("SoundDriver__audioDuration", 3) == bytes(ticks - 1 for ticks in remaining)

    def testVbiAdmitsAgainstPlayingChannels(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SoundDriver__commit")
        idle = machine.symbol("SoundDriver__AUDIO_NONE")
        pickup = machine.symbol("SoundDriver__Sound__PICKUP")
        levelStart = machine.symbol("SoundDriver__Sound__LEVEL_START")
        flower = machine.symbol("SoundDriver__Sound__FLOWER")
        for sound, owners in (
            ("PICKUP", (pickup, pickup, idle, idle)),
            ("TICK", (pickup, pickup, idle, idle)),
            ("TURNSTILE", (pickup, pickup, idle, idle)),
            ("LEVEL_START", (levelStart, levelStart, levelStart, idle)),
            ("WARNING", (levelStart, levelStart, levelStart, idle)),
            ("FLOWER", (levelStart, levelStart, levelStart, flower)),
            ("SILENCE", (idle, idle, idle, idle)),
        ):
            machine.call("SoundDriver__submit", sound="SoundDriver__Sound__" + sound)
            assert machine.cpu.a == 1
            machine.call("SoundDriver__commit")
            assert machine.readBytes("SoundDriver__audioOwner", 4) == bytes(owners), sound
            assert machine.readByte("SoundDriver__audioState") == machine.symbol("SoundDriver__State__IDLE")
        assert machine.readBytes(0xD200, 8)[1::2] == bytes(4)

    @MachineTestCase.cases(standard=VideoStandard, busy=(False, True), multiplier=(1, 5))
    def testBlueHeartPlaysOnePickup(self, standard, busy, multiplier):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.prepareBoard(ladybugCell=(0, 0), pickups={(0, 0): "Pickup__HEART", (10, 9): "Pickup__FLOWER"})
        machine.writeWord("World__colorCycle__elapsed", 179)
        machine.writeByte("World__score__multiplier", multiplier)
        cues = machine.symbol("Sfx__HEART")
        if multiplier == 1:
            cues |= machine.symbol("Sfx__MULTIPLIER")
        # Leave startup SILENCE queued to exercise the busy retry.
        if not busy:
            machine.call("SoundDriver__commit")
        requests = []
        for tick in range(3):
            machine.advanceGame(ticks=1)
            if tick == 0:
                assert machine.readWord("Game__sfx") == cues
            machine.call("Presentation__step", clock=tick + 1)
            if machine.readByte("SoundDriver__audioState") == machine.symbol("SoundDriver__State__READY"):
                requests.append(machine.readByte("SoundDriver__soundId"))
            machine.call("SoundDriver__commit")
        expected = [machine.symbol("SoundDriver__Sound__SILENCE")] if busy else []
        assert requests == expected + [machine.symbol("SoundDriver__Sound__PICKUP")]
        assert machine.readWord("AudioPresenter__pending") == 0

    @MachineTestCase.cases(standard=VideoStandard)
    def testGameplayCuesRetainPriorityAndCoalesceWhileBusy(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SoundDriver__commit")
        machine.stub("LadybugPresenter__submitPlayerFrame")
        machine.writeByte("Game__mode", "Game__Mode__PLAY")
        machine.writeByte("Presentation__acceptedMode", "Game__Mode__PLAY")
        death = machine.symbol("Sfx__DEATH")
        flower = machine.symbol("Sfx__FLOWER")
        idle = machine.symbol("SoundDriver__State__IDLE")
        ready = machine.symbol("SoundDriver__State__READY")

        # Reject invalid IDs before taking ownership. Busy requests must preserve the accepted cue.
        machine.call("SoundDriver__submit", sound=255)
        assert machine.cpu.a == 0
        assert machine.readByte("SoundDriver__audioState") == idle
        machine.call("SoundDriver__submit", sound="SoundDriver__Sound__SILENCE")
        assert machine.cpu.a == 1
        machine.writeWord("Game__sfx", death | flower)
        machine.call("Presentation__step", clock=1)
        machine.writeWord("Game__sfx", flower)
        machine.call("Presentation__step", clock=1)
        assert machine.readWord("AudioPresenter__pending") == death | flower
        assert machine.readByte("SoundDriver__soundId") == machine.symbol("SoundDriver__Sound__SILENCE")
        machine.call("SoundDriver__commit")

        # Queue one cue at a time, death first, without duplicating repeated flowers.
        for cue, sound, remaining in ((death, "DEAD", flower), (flower, "FLOWER", 0)):
            machine.writeWord("Game__sfx", 0)
            machine.call("Presentation__step", clock=1)
            assert machine.readByte("SoundDriver__audioState") == ready
            assert machine.readByte("SoundDriver__soundId") == machine.symbol("SoundDriver__Sound__" + sound)
            assert machine.readWord("AudioPresenter__pending") == remaining
            if cue == death:
                machine.writeWord("Game__sfx", flower)
                machine.call("Presentation__step", clock=1)
                assert machine.readWord("AudioPresenter__pending") == flower
                assert machine.readByte("SoundDriver__soundId") == machine.symbol("SoundDriver__Sound__DEAD")
            machine.call("SoundDriver__commit")
            assert machine.readByte("SoundDriver__audioState") == idle
        machine.writeWord("Game__sfx", 0)
        machine.call("Presentation__step", clock=1)
        assert machine.readByte("SoundDriver__audioState") == idle
        assert machine.readWord("AudioPresenter__pending") == 0

    @MachineTestCase.cases(mode=("CARD", "PLAY"))
    def testBusyEntryCueRetriesAfterPublication(self, mode):
        machine = self.createMachine(LadyBugMachine)
        machine.stub("LadybugPresenter__submitPlayerFrame")
        cue = "LEVEL_CARD" if mode == "CARD" else "LEVEL_START"
        machine.writeByte("Game__mode", "Game__Mode__" + mode)
        machine.writeWord("Game__sfx", machine.symbol("Sfx__" + cue))
        machine.call("SoundDriver__commit")
        machine.call("Presentation__step", clock=1)
        assert machine.readByte("SoundDriver__audioState") == machine.symbol("SoundDriver__State__IDLE")
        machine.writeByte("Presentation__acceptedMode", "Game__Mode__" + mode)
        machine.call("SoundDriver__submit", sound="SoundDriver__Sound__SILENCE")
        machine.call("AudioPresenter__submitPendingCue")
        assert machine.readWord("AudioPresenter__pending") == machine.symbol("Sfx__" + cue)
        machine.call("SoundDriver__commit")
        machine.writeWord("Game__sfx", machine.symbol("Sfx__FLOWER"))
        machine.call("Presentation__step", clock=2)
        assert machine.readByte("SoundDriver__audioState") == machine.symbol("SoundDriver__State__READY")
        assert machine.readByte("SoundDriver__soundId") == machine.symbol("SoundDriver__Sound__" + cue)
        assert machine.readWord("AudioPresenter__pending") == machine.symbol("Sfx__FLOWER")

    @MachineTestCase.cases(
        standard=VideoStandard,
        mode=("TITLE", "INSTRUCTION", "DEMO", "CARD", "PLAY", "CLEAR", "DEAD", "FANFARE", "OVER"),
    )
    def testModeFiltersPendingAndNewCues(self, standard, mode):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("SoundDriver__commit")
        # Keep one reward cue in each group so FANFARE must filter both.
        retained = machine.symbol("Sfx__LEVEL_START") | machine.symbol("Sfx__EXTRA")
        incoming = machine.symbol("Sfx__FLOWER") | machine.symbol("Sfx__SPECIAL")
        machine.call("AudioPresenter__captureCues", mode="Game__Mode__PLAY", cues=retained)
        assert machine.readWord("AudioPresenter__pending") == retained
        machine.call("AudioPresenter__captureCues", mode="Game__Mode__" + mode, cues=incoming)

        expected = 0
        if mode in ("CARD", "PLAY", "CLEAR", "DEAD"):
            expected = retained | incoming
        elif mode == "FANFARE":
            expected = machine.symbol("Sfx__EXTRA") | machine.symbol("Sfx__SPECIAL")
        assert machine.cpu.a == bool(expected & machine.symbol("Sfx__LEVEL_START"))
        assert machine.readWord("AudioPresenter__pending") == expected
        if expected == 0:
            machine.call("AudioPresenter__submitPendingCue")
            assert machine.readByte("SoundDriver__audioState") == machine.symbol("SoundDriver__State__IDLE")

    def testPlainTitleDropsPreviousEasterEggMusic(self):
        machine = self.createMachine(LadyBugMachine)
        machine.call("SoundDriver__commit")
        machine.writeByte("EasterEggPresenter__musicPending", 1)
        machine.writeByte("EasterEggPresenter__deck", 0x22)
        machine.call("EasterEggPresenter__enter")
        assert machine.readByte("EasterEggPresenter__minimumRefreshes") == 0
        assert machine.readByte("EasterEggPresenter__musicPending") == 0
        machine.call("EasterEggPresenter__submitMusicIfPending")
        assert machine.readByte("SoundDriver__audioState") == machine.symbol("SoundDriver__State__IDLE")

    @MachineTestCase.cases(standard=VideoStandard)
    def testTitleAudioOrdering(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        silence = machine.symbol("SoundDriver__Sound__SILENCE")
        special = machine.symbol("SoundDriver__Sound__SPECIAL")
        assert machine.readByte("SoundDriver__soundId") == silence
        assert machine.readByte("SoundDriver__audioState") == 2
        machine.call("SoundDriver__commit")
        machine.writeByte("SoundDriver__audioState", 2)
        machine.writeByte("SoundDriver__soundId", special)
        machine.call("AudioPresenter__enterTitle")
        assert machine.readByte("AudioPresenter__silencePending") == 1
        machine.call("SoundDriver__commit")
        assert machine.readByte("SoundDriver__audioOwner") == special
        machine.writeByte("EasterEggPresenter__minimumRefreshes", 5)
        machine.writeByte("EasterEggPresenter__musicPending", 1)
        machine.call("EasterEggPresenter__submitMusicIfPending")
        assert machine.readByte("SoundDriver__audioState") == 0
        assert machine.readByte("EasterEggPresenter__musicPending") == 1
        machine.call("AudioPresenter__submitTitleSilence")
        assert machine.readByte("SoundDriver__audioState") == 2
        assert machine.readByte("SoundDriver__soundId") == silence
        assert machine.readByte("AudioPresenter__silencePending") == 0
        machine.call("EasterEggPresenter__submitMusicIfPending")
        assert machine.readByte("EasterEggPresenter__musicPending") == 1
        machine.call("SoundDriver__commit")
        machine.call("EasterEggPresenter__submitMusicIfPending")
        vegetable = machine.symbol("SoundDriver__Sound__VEGETABLE")
        assert machine.readByte("SoundDriver__soundId") == vegetable
        assert machine.readByte("EasterEggPresenter__musicPending") == 0
        machine.call("SoundDriver__commit")
        assert machine.readByte("SoundDriver__audioOwner") == vegetable
        for _ in range(20):
            machine.call("AudioPresenter__submitTitleSilence")
            assert machine.readByte("SoundDriver__audioState") == 0
        machine.writeByte("AudioPresenter__silencePending", 1)
        machine.call("AudioPresenter__captureCues", mode="Game__Mode__PLAY", cues=0)
        assert machine.readByte("SoundDriver__audioState") == 0
