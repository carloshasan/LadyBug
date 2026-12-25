"""CadenceIntegrationTests.py
LadyBug integration tests

Measure transitions, gameplay and reward publications in headless Atari800.

Select --test CadenceIntegrationTests.testNtscCadence or the corresponding PAL method.
Requires an existing artifact bundle, Atari800,
py65 and POSIX terminals. Boots the normal XEX, starts via latched input, selects
a level or triggers X and P through monitor data writes. No game code is
patched. Samples interrupt completion and selected raster deadlines.
This selected workload is not exhaustive or physical-hardware certification.

Ownership: Lady Bug game cadence regression checks.
Dependencies: Existing build output and the native/emulator test helpers.
"""

import re
import unittest
from collections import Counter
from hashlib import sha256
from itertools import groupby
from math import ceil

from Library.TestKit import EmulatorTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.VideoStandards import EXTRA_WALK, PLAYER_REFRESHES, PLAYFIELD_REFRESHES, SPECIAL_HEARTS

# Published level 19 plans captured on 6ab60552. Exclude stale lanes and unused event slots.
OVERLAY_SHA256 = {
    VideoStandard.NTSC: "d6aeec0ae354f224a1e7117099a68873eebd0a6699d0c234dba6ce33c7460a4f",
    VideoStandard.PAL: "9b8ff9851d56a69acc96daa24b217c532e58bd936865238d8c3635bc487683db",
}


class CadenceIntegrationTests(EmulatorTestCase):
    requiresCpu = True

    @staticmethod
    def configureArguments(parser):
        parser.add_argument(
            "--refreshes", type=int, default=3000, metavar="N", help="Measure N Play refreshes (default: %(default)s)"
        )
        parser.add_argument(
            "--level", type=int, default=19, metavar="N", help="Select the Play cadence level (default: %(default)s)"
        )

    def testNtscCadence(self):
        self._measure(VideoStandard.NTSC)

    def testPalCadence(self):
        self._measure(VideoStandard.PAL)

    def testNtscDemo(self):
        self._measureDemo(VideoStandard.NTSC)

    def testPalDemo(self):
        self._measureDemo(VideoStandard.PAL)

    def testNtscRewards(self):
        self._measureRewards(VideoStandard.NTSC)

    def testPalRewards(self):
        self._measureRewards(VideoStandard.PAL)

    def _measureRewards(self, standard):
        native = LadyBugMachine.fromArtifacts(self.artifacts, standard=standard)
        interruptReturn = self._interruptReturn(native)
        self.evidence = dict(standard=standard)
        with self.emulator(standard, turbo=True) as emulator:
            emulator.stopAt(interruptReturn)
            for _ in range(60):
                assert emulator.resume() == interruptReturn
                if not emulator.snapshot(end=0xCFFF).readByte("SceneLoader__displayDark"):
                    break
            else:
                raise AssertionError("Title did not appear")
            emulator.writeByte("InputDriver__start", 1)
            for level, key, word in ((1, "X", "EXTRA"), (2, "P", "SPECIAL")):
                # Skip the level card, then issue the command on the first lit Play board.
                entry = native.symbol("PlayPresenter__prepareCompleteInputs")
                emulator.stopAt(entry)
                assert emulator.resume() == entry
                emulator.stopAt(interruptReturn)
                for _ in range(60):
                    assert emulator.resume() == interruptReturn
                    snapshot = emulator.snapshot(end=0xCFFF)
                    if not snapshot.readByte("SceneLoader__displayDark") and snapshot.readByte(
                        "SceneLoader__baseScene"
                    ) == native.symbol("GraphicsDriver__Scene__BOARD"):
                        break
                else:
                    raise AssertionError("Board did not appear")
                assert snapshot.readByte("Game__mode") == native.symbol("Game__Mode__PLAY")
                assert snapshot.readByte("Game__level") == level
                emulator.writeByte("InputDriver__key", native.symbol("InputDriver__KeyCode__" + key))
                self.evidence[word] = self._checkReward(emulator, native, interruptReturn, word, level)

    def _checkReward(self, emulator, native, interruptReturn, word, level):
        extra = word == "EXTRA"
        letters = native.symbol("SoundDriver__Sound__LETTERS")
        music = native.symbol("SoundDriver__Sound__FANFARE" if extra else "SoundDriver__Sound__SPECIAL")
        flower = native.symbol("SoundDriver__Sound__FLOWER")
        silent = bytes([255] * 4)
        intro = 15 if extra else 1
        reward = native.symbol("GraphicsDriver__Scene__" + word)
        slots = native.symbol("PlayerGraphicsDriver__OBJECT_CAPACITY")
        playfield = native.symbol("GraphicsDriver__screen") + 8 * 40
        board = 0
        clock = bank = None
        poses = []
        audio = []
        for _ in range(600):
            assert emulator.resume() == interruptReturn
            snapshot = emulator.snapshot()
            read = snapshot.readByte
            now = read("VBIService__vblankClock")
            if clock is not None:
                assert (now - clock) & 255 == 1, "Skipped reward VBI"
            clock = now
            mode = read("Game__mode")
            if mode == native.symbol("Game__Mode__PLAY") and not board:
                continue
            owners = snapshot.readBytes("SoundDriver__audioOwner", 4)
            scene = read("SceneLoader__loadScene__scene")
            if read("SceneLoader__displayDark"):
                # Only the two scene loads may interrupt the visible sequence.
                assert scene == (native.symbol("GraphicsDriver__Scene__CARD") if audio else reward)
                assert owners == silent
                continue
            published = read("FrameDriver__lastPublicationClock") == now
            if scene == native.symbol("GraphicsDriver__Scene__BOARD"):
                assert not audio and mode == native.symbol("Game__Mode__FANFARE")
                assert owners == (bytes([letters, letters, 255, 255]) if board < 67 else silent)
                assert published == (board % 2 == 0), (word, board)
                board += 1
                continue
            if scene == native.symbol("GraphicsDriver__Scene__CARD"):
                assert mode == native.symbol("Game__Mode__CARD") and read("Game__level") == level + 1
                break
            assert scene == reward
            # Count publications through the level transition, even when Core has already advanced.
            tick = len(audio) - intro
            audio.append(owners)
            shown = read("PlayerGraphicsDriver__shownBank")
            assert shown == read("FrameDriver__shownRaster")
            assert published == (shown != bank), (word, tick)
            if published:
                bank = shown
                # X can already describe the next pose on a hold. Sample only on the bank swap.
                top = snapshot.readArrayByte(f"PlayerGraphicsDriver__retained{bank}", index=slots)
                poses.append(
                    (tick, read("PlayerGraphicsDriver__submit__x"), top - read("PlayerGraphicsDriver__firstLine"))
                )
            if not extra:
                assert read(playfield + 297) == (62 if tick < 68 else 35), ("couple", tick)
                for onset, cell in SPECIAL_HEARTS.items():
                    assert read(playfield + cell) == (0 if tick < onset else 138), ("heart", onset, tick)
                if tick in SPECIAL_HEARTS:
                    # The melody cursor has just advanced past the note that began this refresh.
                    cursor = int.from_bytes(snapshot.readBytes("SoundDriver__audioPointerBytes", 2), "little")
                    assert read(cursor - 2) == 96 and read(cursor - 1) == 169, tick
                    assert read("SoundDriver__audioDuration") == read(cursor - 3) - 1, tick
                assert read(playfield + 47) == (7 if tick < 271 else 0), ("coin", tick)
        else:
            raise AssertionError(f"{word} did not reach the next card")

        # A final two-refresh board picture can still be pending when the pause expires.
        assert 60 <= board - 67 <= 62, (word, board)
        if extra:
            expectedAudio = (
                [silent] * intro + [bytes([music, music, 255, 255])] * 255 + [bytes([255, music, 255, 255])] * 92
            )
            expected = [(t, 76, 40) for t in (-15, -11, -7, -1)]
            # Alternate one and two refreshes. Reverse the pair after the first horizontal step.
            expected.extend(((3 * i + int(i >= 24)) // 2, x, y) for i, (x, y) in enumerate(EXTRA_WALK))
            end, x, line = 347, 19, 182
        else:
            expectedAudio = [silent] + [bytes([music, music, 255, 255])] * 271 + [bytes([255, 255, 255, flower])] * 7
            expected = [(t, 28, 86) for start in (-1, 68) for t in range(start, start + 68, 4)]
            waiting = (135, 139, 143, 147, 152, 156, 160, 164, 168, 171, 174, 177, 181, 185, 189, 194, 199)
            expected.extend((t, 28, 86) for t in waiting)
            expected.extend((202 + 3 * i, 28, 84 - 2 * i) for i in range(24))
            end, x, line = 271, 28, 38
        assert len(audio) >= len(expectedAudio)
        expectedAudio.extend([silent] * (len(audio) - len(expectedAudio)))
        for tick, (owners, due) in enumerate(zip(audio, expectedAudio), start=-intro):
            assert owners == due, (word, "audio", tick, owners, due)
        visible = len(audio) - intro
        assert visible - end >= 4, (word, "final hold", visible - end)
        expected.extend((t, x, line) for t in range(end + 4, visible, 4))
        assert len(poses) == len(expected), (word, len(poses), len(expected))
        for actual, due in zip(poses, expected):
            assert actual == due, (word, "publication", actual, due)
        return dict(boardRefreshes=board, rewardRefreshes=len(audio), publications=len(poses), finalHold=visible - end)

    def _measureDemo(self, standard):
        # Let attract mode choose its board and controls. Extend the first
        # demo through the fourth release without changing any movement.
        native = LadyBugMachine.fromArtifacts(self.artifacts)
        interruptReturn = self._interruptReturn(native)
        demo = native.symbol("Game__Mode__DEMO")
        idle = native.symbol("SoundDriver__State__IDLE")
        silent = bytes([native.symbol("SoundDriver__AUDIO_NONE")]) * 4
        rows = []
        with self.emulator(standard, turbo=True) as emulator:
            entry = native.symbol("PlayPresenter__prepareCompleteInputs")
            emulator.stopAt(entry)
            assert emulator.resume() == entry
            emulator.writeByte("World__cheats__invincible", 1)
            emulator.stopAt(interruptReturn)
            # The normal timer can expire before the game releases the fourth insect.
            duration = 2400
            emulator.writeByte("World__game__wait__hi", duration >> 8)
            emulator.writeByte("World__game__wait__lo", duration & 255)
            for _ in range(duration + 200):
                assert emulator.resume() == interruptReturn
                snapshot = emulator.snapshot(end=0xCFFF)
                if snapshot.readByte("Game__mode") != demo:
                    if rows:
                        break
                    continue
                assert snapshot.readByte("SoundDriver__audioState") == idle
                assert snapshot.readBytes("SoundDriver__audioOwner", 4) == silent
                assert snapshot.readWord("AudioPresenter__pending") == 0
                # Core can enter Demo while the previous picture is still lit.
                # Start at the first visible board and require every VBI thereafter.
                if not rows and snapshot.readByte("SceneLoader__baseScene") != native.symbol(
                    "GraphicsDriver__Scene__BOARD"
                ):
                    continue
                if not snapshot.readByte("SceneLoader__displayDark"):
                    rows.append(self._readSample(snapshot, native))
            else:
                raise AssertionError("Demo did not end")
        assert len(rows) == duration + 1
        result = self._verifyCadence(standard, rows, native.symbol("Insect__COUNT"), demo=True)
        assert result["longest_moving_four_insect_run"] > 0
        assert result["missed_board_deadlines"] == 0
        assert set(result["board_gap_histogram"]) == {PLAYFIELD_REFRESHES}
        assert result["player_publications"] >= 1663
        self.evidence = dict(standard=standard, refreshes=len(rows), **result)

    def _measure(self, standard):
        refreshes = self.options.refreshes
        level = self.options.level
        assert refreshes >= 20, "Use at least 20 refreshes"
        assert 1 <= level <= 255, "Level must be in 1..255"
        native = LadyBugMachine.fromArtifacts(self.artifacts)
        interruptReturn = self._interruptReturn(native)
        rows, overlays = self._collectGameplay(standard, native, interruptReturn, refreshes, level)
        self.evidence = dict(
            standard=standard,
            level=level,
            refreshes=refreshes,
            overlays=overlays,
            **self._verifyCadence(standard, rows, native.symbol("Insect__COUNT"), level=level),
        )

    def _interruptReturn(self, native):
        from py65.disassembler import Disassembler

        disassembler = Disassembler(native.cpu)
        interruptReturn = native.symbol("VBIService__service")
        for _ in range(64):
            if native.data[interruptReturn] == 0x40:
                break
            interruptReturn += disassembler.instruction_at(interruptReturn)[0]
        else:
            raise AssertionError("VBI service has no bounded RTI")
        return interruptReturn

    def _collectGameplay(self, standard, native, interruptReturn, refreshes, level):
        rows = []

        benchmark = level == 19 and refreshes == 3000
        digest = sha256()
        coverage = Counter()
        timing = []
        instruction = 0
        play = 0
        started = False
        jumped = False
        previousClock = None
        with self.emulator(standard, turbo=True) as emulator:
            emulator.stopAt(interruptReturn)
            for _ in range(refreshes + 10000):
                stoppedAt = emulator.resume()
                assert stoppedAt == interruptReturn, stoppedAt
                snapshot = emulator.snapshot(end=0xCFFF)
                clock = snapshot.readByte("VBIService__vblankClock")
                if previousClock is not None:
                    assert (clock - previousClock) & 255 == 1, "Skipped VBI sample"
                previousClock = clock
                # Start through inputs, then configure the workload on the level card.
                mode = snapshot.readByte("Game__mode")
                dark = snapshot.readByte("SceneLoader__displayDark")
                if mode == native.symbol("Game__Mode__INSTRUCTION") and not dark:
                    instruction += 1
                    if instruction >= 60 and not started:
                        emulator.writeByte("InputDriver__start", 1)
                        started = True
                if started and mode == native.symbol("Game__Mode__CARD") and not jumped:
                    emulator.writeByte("World__cheats__jumpLevel", level)
                    emulator.writeByte("World__cheats__invincible", 1)
                    jumped = True
                # Sample only lit gameplay; tie scripted input to collected rows.
                if jumped and mode == native.symbol("Game__Mode__PLAY") and not dark:
                    assert snapshot.readByte("Game__level") == level
                    rows.append(self._readSample(snapshot, native))
                    emulator.writeByte("InputDriver__stick", 8 if (play // 90) & 1 else 4)
                    if benchmark and play and play % PLAYFIELD_REFRESHES == 0:
                        # The cadence check requires publication at every one of these samples.
                        covered = self._publishedOverlay(snapshot, digest)
                        coverage[covered] += 1
                        if play == 2162 and self.options.emulator_backend == "atari800":
                            assert covered == 4 and snapshot.readByte("overlay_visible_planes") == 1
                            timing = self._overlayTiming(emulator, native)
                            emulator.stopAt(interruptReturn)
                    play += 1
                    if play % 300 == 0:
                        print(standard, "Play refreshes:", play, flush=True)
                    if play == refreshes:
                        break
            else:
                raise AssertionError("Selected gameplay workload did not finish")
        if not benchmark:
            return rows, None
        assert coverage == {1: 139, 2: 494, 3: 631, 4: 235}, coverage
        assert digest.hexdigest() == OVERLAY_SHA256[standard], ("Published overlay plan", standard, digest.hexdigest())
        return rows, dict(covered_insects=dict(coverage), sha256=digest.hexdigest(), register_writes=timing)

    @staticmethod
    def _publishedOverlay(snapshot, digest):
        read = snapshot.readByte
        assert read("overlay_active") == 1
        front = read("overlay_front")
        count = read("overlay_last") - front + 1
        assert front in (0, 5) and 1 <= count <= 5
        lines = snapshot.readBytes("overlay_shown_line", 4)
        lanes = snapshot.readBytes("overlay_shown_lane", 4)
        digest.update(bytes([read("overlay_visible_planes"), count, *lines]))
        digest.update(bytes(lane for lane, line in zip(lanes, lines) if line))
        for field in ("overlay_x2", "overlay_x3", "overlay_c2", "overlay_c3"):
            digest.update(snapshot.readBytes(field, count, index=front))
        return 4 - lines.count(0)

    def testOverlayDigestUsesOnlyPublishedSlots(self):
        snapshot = LadyBugMachine.fromArtifacts(self.artifacts)
        snapshot.writeByte("overlay_active", 1)
        snapshot.writeByte("overlay_front", 5)
        snapshot.writeByte("overlay_last", 5)
        snapshot.writeBytes("overlay_shown_line", [42, 0, 0, 0])
        snapshot.writeBytes("overlay_shown_lane", [0, 0, 0, 0])
        snapshot.writeBytes("overlay_c2", [72] * 10)

        def fingerprint():
            digest = sha256()
            assert self._publishedOverlay(snapshot, digest) == 1
            return digest.digest()

        original = fingerprint()
        snapshot.writeBytes("overlay_shown_lane", [0, 1, 1, 1])
        snapshot.writeBytes("overlay_c2", [0] * 5 + [72] + [0] * 4)
        assert fingerprint() == original
        snapshot.writeBytes("overlay_c2", [74], index=5)
        assert fingerprint() != original
        snapshot.writeByte("overlay_last", 10)
        with self.assertRaises(AssertionError):
            fingerprint()

    def testNtscTransitions(self):
        self._measureTransitions(VideoStandard.NTSC)

    def testPalTransitions(self):
        self._measureTransitions(VideoStandard.PAL)

    def _measureTransitions(self, standard):
        if self.options.emulator_backend != "atari800":
            self.skipTest("Transition deadlines use Atari800 scanline and cycle reports")
        native = LadyBugMachine.fromArtifacts(self.artifacts, standard=standard)
        symbol = native.symbol
        interruptReturn = self._interruptReturn(native)
        self.evidence = dict(standard=standard)

        with self.emulator(standard, outputName="title", turbo=True) as emulator:
            self._advance(emulator, symbol("TitleView__enter"))
            # Keep P2/P3 available on the next attract cycle by deferring the Easter egg.
            emulator.writeByte("EasterEggPresenter__deck", 0x22)
            self._checkTitleEntry(emulator, native, "TITLE")
            self._advance(emulator, symbol("TitleView__enter"))
            self._checkTitleEntry(emulator, native, "TITLE_CREDIT")

        with self.emulator(standard, outputName="clear", turbo=True) as emulator:
            self._advance(emulator, symbol("raster_dli_jump"))
            self._advance(emulator, interruptReturn)
            emulator.writeByte("InputDriver__start", 1)
            self._advance(emulator, symbol("World__game__stepCard"))
            emulator.writeByte("Cheats__jumpLevel", 8)
            emulator.writeByte("Cheats__invincible", 1)
            self._advance(emulator, symbol("PlayPresenter__prepareCompleteInputs"))
            # Two flowers remain in the top lane. Let Core perform the final pickup.
            for cell in range(121):
                emulator.writeByte(symbol("Pickups__grid") + cell, int(cell in (4, 5)))
            emulator.writeByte("Pickups__remaining", 2)
            emulator.writeByte("Pickups__skulls", 0)
            emulator.writeByte("Ladybug__body__x", 81)
            emulator.writeByte("Ladybug__body__y", 0)
            emulator.writeByte("Ladybug__body__dir", 2)
            self._placeInsects(emulator, native, clear=True)
            for _ in range(95):
                self._advance(emulator, interruptReturn)
                emulator.writeByte("InputDriver__stick", 4)
                if emulator.snapshot(end=0xCFFF).readByte("Game__mode") == symbol("Game__Mode__CLEAR"):
                    break
            else:
                self.fail("Part 8 did not clear")
            self.evidence["CLEAR"] = self._checkBoardHeader(emulator, native, "CLEAR")

        for scenario, level, actions in (
            ("death", 1, ("DEAD",)),
            ("onion", 12, ("DEAD",)),
            ("rewards", 1, ("EXTRA", "SPECIAL")),
        ):
            with self.emulator(standard, outputName=scenario, turbo=True) as emulator:
                self._advance(emulator, symbol("probe_display_enabled"))
                self._advance(emulator, interruptReturn, 10)
                emulator.writeByte("InputDriver__start", 1)
                if scenario == "onion":
                    self._advance(emulator, symbol("World__game__stepCard"))
                    emulator.writeByte("Cheats__jumpLevel", level)
                    emulator.writeByte("Cheats__invincible", 1)
                for part, action in enumerate(actions, start=level):
                    self._enterPlay(emulator, native, interruptReturn, part)
                    if scenario == "onion":
                        self._collectOnion(emulator, native, interruptReturn)
                    else:
                        self._advance(emulator, interruptReturn, 19)
                        self._placeInsects(emulator, native, clear=False)
                        self._advance(emulator, interruptReturn, 25)
                    if action == "DEAD":
                        board = emulator.snapshot(end=0xCFFF)
                        for axis in ("x", "y"):
                            emulator.writeByte("Insect__body__" + axis, board.readByte("Ladybug__body__" + axis))
                        emulator.writeByte("Insect__frozen__lo", 0)
                    else:
                        key = "X" if action == "EXTRA" else "P"
                        emulator.writeByte("InputDriver__key", symbol("InputDriver__KeyCode__" + key))
                    name = "onionDeath" if scenario == "onion" else action
                    self.evidence[name] = self._checkBoardHeader(emulator, native, action)
                    if action != "DEAD":
                        self._advance(emulator, symbol("World__game__stepCard"))
                if scenario == "rewards":
                    dark = self._enterPlay(emulator, native, interruptReturn, 3)
                    assert dark <= (14 if standard == VideoStandard.NTSC else 12), ("Post-SPECIAL load", dark)
                    self.evidence["postSpecialDarkRefreshes"] = dark

    def _enterPlay(self, emulator, native, interruptReturn, level):
        self._advance(emulator, native.symbol("PlayPresenter__prepareCompleteInputs"))
        entry = emulator.snapshot(end=0xCFFF)
        assert entry.readByte("Game__level") == level
        self._advance(emulator, native.symbol("probe_display_enabled"))
        self._advance(emulator, interruptReturn)
        lit = emulator.snapshot(end=0xCFFF)
        assert not lit.readByte("SceneLoader__displayDark")
        assert lit.readByte("Game__mode") == native.symbol("Game__Mode__PLAY")
        assert lit.readWord("Game__clock") == entry.readWord("Game__clock")
        # Exclude the VBI that turns the display back on.
        return (lit.readByte("VBIService__vblankClock") - entry.readByte("VBIService__vblankClock") - 1) & 255

    @staticmethod
    def _placeInsects(emulator, native, *, clear):
        emulator.writeByte("World__nest__released", 4)
        for name, values in (
            ("state", [native.symbol("Insect__State__ACTIVE")] * 4),
            ("species", [7] * 4 if clear else range(4)),
            ("body__x", [48, 72, 60, 84]),
            ("body__y", [16, 16, 64, 72] if clear else [16, 16, 32, 48]),
            ("body__dir", [2, 3, 2, 3]),
            ("frozen__lo", [0 if clear else 100] * 4),
        ):
            for slot, value in enumerate(values):
                emulator.writeByte(native.symbol("Insect__" + name) + slot, value)

    def _collectOnion(self, emulator, native, interruptReturn):
        # Wait for Core to release all four insects and publish the two-plane onion.
        emulator.stopAt(interruptReturn)
        for refresh in range(2300):
            assert emulator.resume() == interruptReturn
            board = emulator.snapshot(end=0xCFFF)
            if board.readByte("overlay_visible_planes") == 2 and self._readSample(board, native)["active"] == 4:
                break
            emulator.writeByte("InputDriver__stick", 8 if refresh // 90 % 2 else 4)
        else:
            self.fail("Part 12 did not show the onion with four active insects")
        assert board.readByte("Vegetable__shown")
        for slot, row in enumerate((3, 0, 2, 1)):
            x = board.readArrayByte("Maze__CENTRE_X", index=2 * slot + 1)
            emulator.writeByte(native.symbol("Insect__body__x") + slot, x)
            emulator.writeByte(native.symbol("Insect__body__y") + slot, row * 8)
            emulator.writeByte(native.symbol("Insect__frozen__lo") + slot, 120)
            emulator.writeByte(native.symbol("Insect__frozen__hi") + slot, 0)
        self._advance(emulator, interruptReturn, 12)
        emulator.writeByte("Ladybug__body__x", board.readArrayByte("Maze__CENTRE_X", index=5))
        emulator.writeByte("Ladybug__body__y", 40)
        self._advance(emulator, interruptReturn, 10)
        picked = emulator.snapshot(end=0xCFFF)
        assert not picked.readByte("Vegetable__shown")
        assert picked.readBytes("overlay_shown_line", 4) == bytes((90, 42, 74, 58))
        emulator.writeByte("Cheats__invincible", 0)

    def testNtscEasterEgg(self):
        self._measureEasterEgg(VideoStandard.NTSC)

    def testPalEasterEgg(self):
        self._measureEasterEgg(VideoStandard.PAL)

    def _measureEasterEgg(self, standard):
        if self.options.emulator_backend != "atari800":
            self.skipTest("Easter egg deadlines use Atari800 raster and GTIA reports")
        native = LadyBugMachine.fromArtifacts(self.artifacts, standard=standard)
        self.evidence = dict(standard=standard)
        # Select the first or second return to Title. Let the attract loop run normally.
        for visit, scene in enumerate(("TITLE_CREDIT", "TITLE")):
            with self.emulator(standard, outputName=scene.lower(), turbo=True) as emulator:
                self._advance(emulator, native.symbol("TitleView__enter"))
                emulator.writeByte("EasterEggPresenter__deck", 0x20 | (1 << visit))
                self._advance(emulator, native.symbol("TitleView__enter"), visit + 1)
                # Four-refresh PAL spacing rounds the two visits to opposite sides of 450.
                refreshes = 450 if standard == VideoStandard.NTSC else 448 + 4 * visit
                self.evidence[scene.lower()] = self._checkEasterEggWalk(emulator, native, scene, refreshes)

    def _checkEasterEggWalk(self, emulator, native, scene, refreshes):
        ntsc = emulator.standard == VideoStandard.NTSC
        interval = 5 if ntsc else 4
        green = 0xDA if ntsc else 0xBA
        lines = 262 if ntsc else 312
        # Stop after the first doubled byte has reached both P2 banks.
        leading = native.symbol("overlay_draw2") + 16
        bank = native.symbol("PlayerGraphicsDriver__pixels1")
        assert native.readBytes(leading - 3, 3) == bytes((0x9D, 1, (bank >> 8) + 2))
        dma = self._rasterStop(emulator, native.symbol("probe_display_enabled"))
        assert dma[0] >= 248 or dma[0] < 8, dma
        start = emulator.snapshot(end=0xCFFF).readByte("VBIService__vblankClock")
        lead = []
        for frame in range(refreshes):
            first = self._checkTitleFirst(emulator, native)
            if frame % interval == 0:
                pending = emulator.snapshot(end=0xCFFF)
                if not frame or pending.readByte("overlay_image") != pending.readByte("overlay_shown_image"):
                    line, cycle = self._rasterStop(emulator, leading)
                    if line >= 248:
                        line -= lines
                    lead.append((36 - line) * 114 - cycle)
                    assert lead[-1] > 0, (scene, frame, line, cycle)
            self._checkTitleSecond(emulator, native)
            restore = self._rasterStop(emulator, native.symbol("overlay_current"))
            assert restore[0] == 100 and restore[1] <= 19, (frame, restore)
            elapsed = frame - frame % interval
            stride, phase = divmod(elapsed, 22)
            pose = min(phase // 7, 2)
            left = 48 + 126 - 6 * stride - 2 * pose
            self._checkPlayers(emulator, range(left, left + 32, 8), (green,) * 4)
            shown = emulator.snapshot()
            assert shown.readByte("VBIService__vblankClock") == (start + frame) & 255, (frame, first)
            assert shown.readByte("FrameDriver__lastPublicationClock") == (start + elapsed) & 255, frame
            self._checkTitleSlots(shown, native, scene)
            self._checkEasterEggPixels(shown, native, pose)
            prompt = self._rasterStop(emulator, native.symbol("raster_dli_jump"))
            assert prompt[0] == 163, prompt

        # The outgoing list can still fire during the partial refresh
        # before scene reset disables DMA. Check the actual handoff.
        footer = self._rasterStop(emulator, native.symbol("raster_dli_jump"))
        assert footer[0] == (207 if scene == "TITLE_CREDIT" else 205), footer
        reset = self._rasterStop(emulator, native.symbol("SceneLoader__resetScene"))
        leaving = emulator.snapshot(end=0xCFFF)
        assert leaving.readByte("VBIService__vblankClock") == (start + refreshes) & 255
        self._advance(emulator, native.symbol("probe_display_enabled"))
        following = self._rasterStop(emulator, native.symbol("raster_dli_jump"))
        assert following[0] == 35, following
        after = emulator.snapshot(end=0xCFFF)
        assert after.readByte("Game__mode") == native.symbol("Game__Mode__INSTRUCTION")
        assert not after.readByte("overlay_active") and not any(after.readBytes("overlay_shown_line", 4))
        return dict(
            refreshes=refreshes,
            publications=refreshes // interval,
            masks=4 * refreshes,
            minLeadCycles=min(lead),
            reset=reset,
        )

    @staticmethod
    def _checkEasterEggPixels(shown, native, pose):
        banks = [native.symbol("PlayerGraphicsDriver__pixels" + str(i)) for i in range(2)]
        images = shown.readBytes("overlay_shown_image", 4)
        animation = images[0] - 48
        assert animation in range(3) and list(images) == [base + animation for base in (48, 6, 21, 24)]
        for image, player, line in zip(images, (2, 3, 2, 3), (36, 52, 84, 84)):
            mask = shown.readBytes(native.symbol("SoftSpriteMasks__PIXELS") + image * 8, 8)
            expected = bytes(pixel for pixel in mask for _ in range(2))
            assert any(mask)
            for bank in banks:
                assert shown.readBytes(bank + player * 256 + line, 16) == expected, (bank, image)
        bank = banks[shown.readByte("PlayerGraphicsDriver__shownBank")]
        green = native.symbol("SoftSpriteDriver__cachePixels4") + 256 * pose
        for player in range(4):
            assert shown.readBytes(bank + player * 256 + 100, 64) == shown.readBytes(green + player * 64, 64)

    def _checkTitleEntry(self, emulator, native, scene):
        dma = self._rasterStop(emulator, native.symbol("probe_display_enabled"))
        assert dma[0] >= 248 or dma[0] < 8, dma
        clock = emulator.snapshot(end=0xCFFF).readByte("VBIService__vblankClock")
        first = self._checkTitleFirst(emulator, native)
        change = self._checkTitleSecond(emulator, native)
        shown = emulator.snapshot(end=0xCFFF)
        assert shown.readByte("VBIService__vblankClock") == clock
        self._checkTitleSlots(shown, native, scene)
        prompt = self._rasterStop(emulator, native.symbol("raster_dli_jump"))
        assert prompt[0] == 163, prompt
        self.evidence[scene.lower()] = dict(dma=dma, first=first, change=change, prompt=prompt)

    def _checkTitleFirst(self, emulator, native):
        first = self._rasterStop(emulator, self._overlayHeader(native))
        assert first[0] >= 248 or first[0] < 36, first
        colors = (0x28, 0x76) if emulator.standard == VideoStandard.NTSC else (0xE8, 0x66)
        self._checkPlayers(emulator, (104, 176), colors)
        return first

    def _checkTitleSecond(self, emulator, native):
        change = self._rasterStop(emulator, native.symbol("overlay_current"))
        assert change[0] == 84 and change[1] <= 19, change
        colors = (0x46, 0xCC) if emulator.standard == VideoStandard.NTSC else (0x36, 0xAC)
        self._checkPlayers(emulator, (72, 132), colors)
        return change

    @staticmethod
    def _checkTitleSlots(shown, native, scene):
        assert shown.readByte("SceneLoader__loadScene__scene") == native.symbol("GraphicsDriver__Scene__" + scene)
        assert shown.readBytes("overlay_shown_line", 4) == bytes((36, 52, 84, 84))
        assert shown.readBytes("overlay_shown_lane", 4) == bytes((0, 1, 0, 1))

    @staticmethod
    def _checkPlayers(emulator, positions, colors):
        registers = emulator._command("gtia")
        for name, values in (("HPOSP", positions), ("COLPM", colors)):
            for player, value in enumerate(values, start=4 - len(values)):
                assert f"{name}{player}={value:02X}" in registers, registers

    def _checkBoardHeader(self, emulator, native, action):
        self._advance(emulator, native.symbol("publish_frame"))
        pending = emulator.snapshot(end=0xCFFF)
        mode = action
        if action in ("EXTRA", "SPECIAL"):
            mode = "FANFARE"
            assert pending.readByte("Game__fanfareWord") == native.symbol("Letters__Word__" + action)
        assert pending.readByte("Game__mode") == native.symbol("Game__Mode__" + mode)
        assert all(pending.readBytes("overlay_shown_line", 4))
        bank = 1 - pending.readByte("FrameDriver__shownRaster")
        slots = native.symbol(f"raster_own_slots_{bank}_0")
        # Six LDA immediate / STA absolute pairs restore the charset and palette.
        code = emulator.snapshot().readBytes(slots, 30)
        assert code[:5] == bytes.fromhex("A9 E0 8D 09 D4") and code[-3:] == bytes.fromhex("8D 1A D0")
        font = self._rasterStop(emulator, slots + 5)
        palette = self._rasterStop(emulator, slots + 30)
        done = self._rasterStop(emulator, native.symbol("probe_overlays_ready"))
        for position, deadline in ((font, 20), (palette, 20), (done, 35)):
            assert position[0] >= 248 or position[0] < deadline, (mode, position, deadline)
        shown = emulator.snapshot(end=0xCFFF)
        assert sum(map(bool, shown.readBytes("overlay_shown_line", 4))) == (4 if mode == "CLEAR" else 0)
        assert shown.readByte("VBIService__vblankClock") == pending.readByte("VBIService__vblankClock")
        assert bool(shown.readByte("overlay_active")) == (mode == "CLEAR")
        return dict(charset=font, palette=palette, overlays=done)

    @staticmethod
    def _advance(emulator, address, count=1):
        emulator.stopAt(address)
        for _ in range(count):
            assert emulator.resume() == address

    @classmethod
    def _rasterStop(cls, emulator, address):
        start = len(emulator.transcript)
        cls._advance(emulator, address)
        status = emulator.transcript[start:]
        match = re.search(r"(?m)^ *(\d+) +(\d+) A=", status)
        assert match, status
        return tuple(map(int, match.groups()))

    @staticmethod
    def _overlayHeader(native):
        # Stop just after the last COLPM3 store.
        header = native.symbol("overlay_start") + 32
        assert native.readBytes(header - 3, 3) == bytes.fromhex("8D 15 D0")
        return header

    def _overlayTiming(self, emulator, native):
        header = self._overlayHeader(native)
        change = native.symbol("overlay_current")
        assert native.readBytes(change - 3, 3) == bytes.fromhex("8D 15 D0")
        positions = []
        for address, row in ((header, 0), (change, 4), (change, 7), (change, 8)):
            line, cycle = self._rasterStop(emulator, address)
            # The header precedes the first mask. Later WSYNC writes target the row itself.
            if row == 0:
                assert 35 <= line < 42, ("Late overlay header", line, cycle)
            else:
                assert line == 42 + 16 * row and cycle <= 19, ("Overlay row", row, line, cycle)
            positions.append((line, cycle))
        return positions

    def _readSample(self, snapshot, native):
        active = sum(
            snapshot.readArrayByte("Insect__state", index=index) == native.symbol("Insect__State__ACTIVE")
            for index in range(native.symbol("Insect__COUNT"))
        )
        visible = sum(
            snapshot.readArrayByte("InsectsView__Data__visible", index=index) != 0
            for index in range(native.symbol("Insect__COUNT"))
        )
        return dict(
            clock=snapshot.readByte("VBIService__vblankClock"),
            board=snapshot.readByte("FrameDriver__playfieldClock"),
            player=snapshot.readByte("FrameDriver__playerClock"),
            bank=snapshot.readByte("PlayerGraphicsDriver__shownBank"),
            raster=snapshot.readByte("FrameDriver__shownRaster"),
            playerSample=snapshot.readByte("LadybugPresenter__queuedSample"),
            x=snapshot.readByte("LadybugView__data__x"),
            y=snapshot.readByte("LadybugView__data__y"),
            paused=snapshot.readByte("World__board__pauseFrames") != 0,
            active=active,
            visible=visible,
            blocked=snapshot.readByte("FrameDriver__imageState") == native.symbol("FrameDriver__State__BLOCKED"),
        )

    def _verifyCadence(self, standard, rows, insectCount, *, level=None, demo=False):
        for left, right in zip(rows, rows[1:]):
            assert (right["clock"] - left["clock"]) & 255 == 1, "Nonconsecutive gameplay VBI samples"
        assert not any(row["blocked"] for row in rows), "Lit blocked frame"
        assert all(row["bank"] == row["raster"] for row in rows), "PMG and raster banks disagree"

        def publications(field):
            return [i for i in range(1, len(rows)) if rows[i][field] != rows[i - 1][field]]

        board = publications("board")
        player = publications("player")
        assert publications("bank") == player, "Player publication must switch both banks"
        spacing = PLAYFIELD_REFRESHES
        expected = set(range(spacing, len(rows), spacing))
        missing = expected - set(board)
        offCadence = set(board) - expected
        boardGaps = Counter(right - left for left, right in zip(board, board[1:]))
        # Holds can skip submission. Check coverage against the fixed input trace.
        benchmark = level == 19 and len(rows) == 3000
        if benchmark:
            assert not missing and not offCadence, ("Playfield deadline", standard, missing, offCadence)
            minimum = 2004
            assert len(player) >= minimum, ("Player publication count", standard, len(player))
        # Diagnostic runs can report an isolated slip and its recovery gap.
        allowance = (2 if standard == VideoStandard.PAL else 3) * ceil(len(rows) / 3000)
        assert len(missing) <= allowance and len(offCadence) <= allowance, (standard, missing, offCadence)
        assert all(i - 1 in missing for i in offCadence), (standard, offCadence, missing)
        assert board and board[0] <= spacing + 1 and len(rows) - 1 - board[-1] <= spacing
        assert set(boardGaps) <= {spacing - 1, spacing, spacing + 1}, (standard, boardGaps)

        leads = {i: (rows[i]["clock"] - rows[i]["playerSample"]) & 255 for i in player}
        sampleLead = Counter(leads.values())
        late = [i for i, lead in leads.items() if lead != PLAYER_REFRESHES]
        assert not late, ("Ladybug missed a publication deadline", standard, sampleLead, late[:20])
        positions = [(rows[i]["x"], rows[i]["y"]) for i in [0] + player]
        jumps = sum(abs(x - u) + abs(y - v) > 1 for (x, y), (u, v) in zip(positions, positions[1:]))
        if benchmark or demo:
            assert jumps == 0, ("Ladybug position jump", standard, jumps)
        assert len(set(positions)) > 1, "Cadence workload has no visible movement"
        published = set(player)
        four = [row["active"] == row["visible"] == insectCount for row in rows]
        runs = [list(run) for visible, run in groupby(range(len(rows)), key=four.__getitem__) if visible]
        sustained = max(map(len, runs), default=0)
        movingFourInsectRun = max(
            (len(run) for run in runs if len({(rows[i]["x"], rows[i]["y"]) for i in run if i in published}) > 1),
            default=0,
        )
        steps = Counter()
        stepGaps = Counter()
        for a, b in zip(player, player[1:]):
            # Keep the endpoints inside uninterrupted horizontal input with
            # four insects visible, and exclude points popups.
            if a >= 3 and (a - 3) // 90 == (b + 3) // 90 and rows[a]["y"] == rows[b]["y"]:
                displacement = abs(rows[b]["x"] - rows[a]["x"])
                if displacement and all(four[i] and not rows[i]["paused"] for i in range(a - 3, b + 1)):
                    steps[displacement] += 1
                    stepGaps[b - a] += 1
        if len(rows) >= 3000:
            assert sustained >= 120, ("Four-insect interval shorter than 120 refreshes", sustained)
            assert movingFourInsectRun >= 120, ("Four-insect workload needs visible movement", movingFourInsectRun)
            assert steps[1] >= 20, ("Four-insect workload needs one-pixel steps", dict(steps))
            assert set(steps) == {1}, ("Expected one-pixel steps", standard, steps)
            assert set(stepGaps) <= {1, 2}, ("Unexpected Ladybug hold", standard, stepGaps)
            if benchmark:
                self._verifyStraightTravel(standard, rows, published, four)

        return dict(
            board_publications=len(board),
            board_deadlines=len(expected),
            missed_board_deadlines=len(missing),
            board_gap_histogram=dict(boardGaps),
            player_publications=len(player),
            player_sample_lead=dict(sampleLead),
            late_with_four=sum(four[i] for i in late),
            player_jumps=jumps,
            four_insect_horizontal_steps=dict(steps),
            four_insect_horizontal_step_gaps=dict(stepGaps),
            four_insect_refreshes=sum(four),
            longest_four_insect_run=sustained,
            longest_moving_four_insect_run=movingFourInsectRun,
            rows=rows,
            limitations="Selected invincible/input-script workload in Atari800. Measured at VBI return.",
        )

    def _verifyStraightTravel(self, standard, rows, published, four):
        # The prepared pose can be ahead of the screen. Hold the last committed X
        # until a bank switch and check whole periods away from input reversals.
        period = 3
        visibleX = [rows[0]["x"]]
        for i in range(1, len(rows)):
            visibleX.append(rows[i]["x"] if i in published else visibleX[-1])
            start = i - period
            if start < 3 or (start - 3) // 90 != (i + 3) // 90:
                continue
            if all(four[j] and not rows[j]["paused"] for j in range(start, i + 1)):
                assert abs(visibleX[i] - visibleX[start]) == period - 1, ("Uneven straight travel", standard, i)


class CadenceTraceTests(unittest.TestCase):
    def testBothStandardsUseTwoRefreshBoardSpacing(self):
        spacing = PLAYFIELD_REFRESHES
        for standard in VideoStandard:
            rows = self._trace(3000)
            with self.subTest(standard=standard):
                result = CadenceIntegrationTests()._verifyCadence(standard, rows, 4)
                assert result["board_gap_histogram"] == {spacing: (len(rows) - 1) // spacing - 1}
                assert result["missed_board_deadlines"] == 0
                assert result["longest_moving_four_insect_run"] == len(rows)

    def testReferenceWorkloadRejectsOneLateBoardOrMissingPlayer(self):
        spacing = PLAYFIELD_REFRESHES
        for standard in VideoStandard:
            verify = CadenceIntegrationTests()._verifyCadence
            rows = self._trace(3000)
            verify(standard, rows, 4, level=19)
            rows[spacing]["board"] = 0
            for tick in range(spacing + 1, spacing * 2):
                rows[tick]["board"] = spacing + 1
            assert verify(standard, rows, 4, level=1)["missed_board_deadlines"] == 1
            with self.assertRaisesRegex(AssertionError, "Playfield deadline"):
                verify(standard, rows, 4, level=19)

            rows = self._trace(3000)
            minimum = 2004
            for row in rows[minimum:]:
                for field in ("player", "bank", "raster"):
                    row[field] = rows[minimum - 1][field]
            with self.assertRaisesRegex(AssertionError, "Player publication count"):
                verify(standard, rows, 4, level=19)

    def testExtraHoldDuringStraightTravelIsRejected(self):
        rows = self._trace(3000)
        for row in rows[10:]:
            row["x"] -= 1
        with self.assertRaisesRegex(AssertionError, "Uneven straight travel"):
            CadenceIntegrationTests()._verifyCadence(VideoStandard.NTSC, rows, 4, level=19)

    def testSingleLateBoardPublicationReportsTheMissedDeadline(self):
        spacing = PLAYFIELD_REFRESHES
        for standard in VideoStandard:
            rows = self._trace(64)
            rows[spacing * 3]["board"] = rows[spacing * 3 - 1]["board"]
            for tick in range(spacing * 3 + 1, spacing * 4):
                rows[tick]["board"] = spacing * 3 + 1
            result = CadenceIntegrationTests()._verifyCadence(standard, rows, 4)
            assert result["missed_board_deadlines"] == 1
            assert result["board_gap_histogram"][spacing + 1] == 1

    def testMissingOrSeparatedFourInsectIntervalsCannotQualify(self):
        for starts in ((), (600, 720)):
            rows = self._trace(3000)
            for row in rows:
                row.update(active=0, visible=0)
            for start in starts:
                for row in rows[start : start + 60]:
                    row.update(active=4, visible=4)
            with self.assertRaisesRegex(AssertionError, "Four-insect interval shorter"):
                CadenceIntegrationTests()._verifyCadence(VideoStandard.PAL, rows, 4)

    def testLatePlayerPublicationIsRejectedWithBoardOnTime(self):
        rows = self._trace(64)
        rows[9]["playerSample"] -= 1
        with self.assertRaisesRegex(AssertionError, "Ladybug missed a publication deadline"):
            CadenceIntegrationTests()._verifyCadence(VideoStandard.NTSC, rows, 4)

    def testNtscDemoRejectsOneLatePoseOrJump(self):
        verify = CadenceIntegrationTests()._verifyCadence
        rows = self._trace(64)
        rows[9]["playerSample"] -= 1
        with self.assertRaisesRegex(AssertionError, "Ladybug missed a publication deadline"):
            verify(VideoStandard.NTSC, rows, 4, demo=True)
        rows = self._trace(64)
        rows[10]["x"] += 1
        with self.assertRaisesRegex(AssertionError, "Ladybug position jump"):
            verify(VideoStandard.NTSC, rows, 4, demo=True)

    def testStationaryFourInsectIntervalIsRejected(self):
        rows = self._trace(3000)
        for row in rows[:300]:
            row.update(active=0, visible=0)
        for row in rows[300:]:
            row["x"] = 0
        with self.assertRaisesRegex(AssertionError, "Four-insect workload needs visible movement"):
            CadenceIntegrationTests()._verifyCadence(VideoStandard.NTSC, rows, 4)

    def testFilteredVbiTimelineIsRejected(self):
        rows = self._trace(64)
        for tick, row in enumerate(rows):
            row["clock"] = (tick * 2) & 255
        with self.assertRaisesRegex(AssertionError, "Nonconsecutive gameplay"):
            CadenceIntegrationTests()._verifyCadence(VideoStandard.NTSC, rows, 4)

    def testBoardPublicationCannotSwitchPlayerBank(self):
        rows = self._trace(64)
        rows[2]["bank"] ^= 1
        rows[2]["raster"] ^= 1
        with self.assertRaisesRegex(AssertionError, "Player publication must switch both banks"):
            CadenceIntegrationTests()._verifyCadence(VideoStandard.NTSC, rows, 4)

    def _trace(self, refreshes):
        period = 3
        spacing = PLAYFIELD_REFRESHES
        return [
            dict(
                clock=tick & 255,
                board=(tick // spacing * spacing) & 255,
                player=tick & 255,
                bank=tick & 1,
                raster=tick & 1,
                playerSample=(tick - 1) & 255,
                x=tick - tick // period,
                y=0,
                active=4,
                visible=4,
                paused=False,
                blocked=False,
            )
            for tick in range(refreshes)
        ]
