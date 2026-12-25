"""GameLifecycleIntegrationTests.py
LadyBug integration tests

Verify natural word rewards, death recovery, Game Over and board progression.

Ownership: Player-visible Game transitions and their tick boundaries.
Dependencies: Real Core calls; no simulated Board results or renderer stubs.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class GameLifecycleIntegrationTests(MachineTestCase):
    @MachineTestCase.cases(standard=VideoStandard)
    def testNaturalWordsAwardOnceAfterFanfare(self, standard):
        cases = (
            ("SPECIAL", 2, 1, 1_200),
            ("EXTRA", 6, 1, 1_200),
            ("EXTRA", 7, 1, 1_200),
            ("SPECIAL", 2, 255, 9_950_000),
        )
        for word, lives, level, startingPoints in cases:
            with self.subTest(word=word, lives=lives, level=level):
                machine = self._game(standard, level)
                machine.writeScore(startingPoints)
                machine.writeByte("World__score__multiplier", 3)
                machine.writeByte("World__lives__left", lives)
                wordIndex = 0 if word == "SPECIAL" else 1
                machine.writeArrayByte("World__letters__masks", 1, index=1 - wordIndex)
                for index, letter in enumerate(word):
                    machine.call("World__pickups__put", cx=0, cy=0, pickup="Pickup__LETTER_" + letter)
                    machine.writeWord("World__colorCycle__elapsed", 0 if word == "SPECIAL" else 31)
                    machine.call("World__game__step", controls=0)
                    if index != len(word) - 1:
                        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__PLAY")
                        assert machine.readByte("World__board__pauseFrames") == 30
                        machine.advanceGame(ticks=30)
                beforeReward = startingPoints + len(word) * (800 if word == "SPECIAL" else 300) * 3
                assert machine.readScore() == beforeReward
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__FANFARE")
                assert machine.readByte("World__lives__left") == lives
                assert machine.readBytes("World__insects__state", 4) == bytes(4)
                machine.advanceGame(ticks=504 if word == "EXTRA" else 509)
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__FANFARE")
                assert machine.readScore() == beforeReward
                assert machine.readByte("World__lives__left") == lives
                machine.advanceGame(ticks=1)
                expectedPoints = min(9_999_990, beforeReward + (100_000 if word == "SPECIAL" else 0))
                expectedLives = 7 if word == "SPECIAL" else min(7, lives + 1)
                assert machine.readScore() == expectedPoints
                assert machine.readByte("World__lives__left") == expectedLives
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CARD")
                assert machine.readByte("Game__level") == min(255, level + 1)
                assert machine.readArrayByte("World__letters__masks", index=wordIndex) == 0
                assert machine.readArrayByte("World__letters__masks", index=1 - wordIndex) == 1
                assert machine.readByte("World__score__multiplier") == 1
                machine.advanceGame(ticks=1)
                assert machine.readScore() == expectedPoints
                assert machine.readByte("World__lives__left") == expectedLives
                assert machine.readByte("Game__level") == min(255, level + 1)

    @MachineTestCase.cases(standard=VideoStandard)
    def testInvincibilityIgnoresBothDeathsAndConsumesOnlyTheTouchedSkull(self, standard):
        for skull in (False, True):
            machine = self._game(standard)
            machine.writeByte("World__cheats__invincible", 1)
            machine.call("World__pickups__put", cx=1, cy=0, pickup="Pickup__SKULL")
            if skull:
                machine.call("World__pickups__put", cx=0, cy=0, pickup="Pickup__SKULL")
            else:
                self._collision(machine)
            machine.call("World__game__step", controls=0)
            assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__PLAY")
            assert machine.readByte("World__ladybug__state") == machine.symbol("Ladybug__State__ALIVE")
            assert machine.readByte("World__lives__left") == 5
            assert not machine.readWord("Game__sfx") & machine.symbol("Sfx__DEATH")
            assert machine.readBytes("World__pickups__grid", 2) == bytes(
                (machine.symbol("Pickup__NONE"), machine.symbol("Pickup__SKULL"))
            )

    @MachineTestCase.cases(standard=VideoStandard)
    def testDeathRespawnsOnSameBoardAfter240Ticks(self, standard):
        for skull in (False, True):
            with self.subTest(skull=skull):
                machine = self._game(standard)
                machine.writeScore(12_340)
                machine.writeByte("World__score__multiplier", 3)
                machine.writeBytes("World__letters__masks", (5, 2))
                machine.call("World__paths__flipTurnstile", k=0)
                machine.call("World__pickups__put", cx=1, cy=0, pickup="Pickup__SKULL")
                if skull:
                    machine.call("World__pickups__put", cx=0, cy=0, pickup="Pickup__SKULL")
                else:
                    self._collision(machine)
                machine.call("World__game__step", controls=0)
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__DEAD")
                assert machine.readByte("World__lives__left") == 4
                assert machine.readWord("Game__sfx") & machine.symbol("Sfx__DEATH")
                grid = machine.readBytes("World__pickups__grid", 121)
                assert (machine.symbol("Pickup__SKULL") in grid) == (not skull)
                maze = machine.readBytes("World__maze__open", 121)
                machine.advanceGame(ticks=239)
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__DEAD")
                machine.advanceGame(ticks=1)
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__PLAY")
                assert machine.readByte("Game__level") == 1
                assert machine.readByte("World__lives__left") == 4
                assert machine.readScore() == 12_340
                assert machine.readByte("World__score__multiplier") == 3
                assert machine.readBytes("World__letters__masks", 2) == bytes((5, 2))
                assert machine.readBytes("World__pickups__grid", 121) == grid
                assert machine.readBytes("World__maze__open", 121) == maze
                states = machine.readBytes("World__insects__state", 4)
                assert states.count(machine.symbol("Insect__State__WAITING")) == 1
                assert states.count(machine.symbol("Insect__State__ACTIVE")) == 0
                assert machine.readByte("World__timeBar__ticks") == 0
                assert machine.readByte("World__timeBar__elapsed") == 0
                assert machine.readByte("World__ladybug__state") == machine.symbol("Ladybug__State__ALIVE")

    @MachineTestCase.cases(standard=VideoStandard)
    def testLastLifeGameOverRetainsOnlyEligibleHighScore(self, standard):
        for cheated, previousHigh, expectedHigh in (
            (False, 10_000, 20_000),
            (False, 30_000, 30_000),
            (True, 10_000, 10_000),
        ):
            with self.subTest(cheated=cheated, previousHigh=previousHigh):
                machine = self._game(standard)
                machine.writeByte("World__lives__left", 1)
                machine.writeScore(20_000)
                machine.writeScore(previousHigh, high=True)
                machine.writeByte("World__cheats__cheated", int(cheated))
                self._collision(machine)
                machine.advanceGame(ticks=1)
                assert machine.readByte("World__lives__left") == 0
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__DEAD")
                assert machine.readScore(high=True) == previousHigh
                machine.advanceGame(ticks=240)
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__OVER")
                assert machine.readScore(high=True) == expectedHigh
                machine.advanceGame(ticks=295)
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__OVER")
                machine.advanceGame(ticks=1)
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__TITLE")
                machine.call("World__game__step", controls="Controls__START")
                assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CARD")
                assert machine.readByte("Game__level") == 1
                assert machine.readByte("World__lives__left") == 5
                assert machine.readScore() == 0
                assert machine.readScore(high=True) == expectedHigh
                assert machine.readBytes("World__letters__masks", 2) == bytes(2)

    @MachineTestCase.cases(standard=VideoStandard)
    def testLastPickupClearsBoardAndAdvancesAfter90Ticks(self, standard):
        machine = self._game(standard)
        machine.call("World__pickups__clear")
        machine.call("World__pickups__put", cx=0, cy=0, pickup="Pickup__FLOWER")
        machine.writeBytes("World__letters__masks", (5, 2))
        machine.writeByte("World__score__multiplier", 3)
        machine.advanceGame(ticks=1)
        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CLEAR")
        assert machine.readByte("World__pickups__remaining") == 0
        assert machine.readScore() == 30
        machine.advanceGame(ticks=89)
        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CLEAR")
        machine.advanceGame(ticks=1)
        assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__CARD")
        assert machine.readByte("Game__level") == 2
        assert machine.readByte("World__score__multiplier") == 1
        assert machine.readByte("World__lives__left") == 5
        assert machine.readBytes("World__letters__masks", 2) == bytes((5, 2))
        assert machine.readScore() == 30

    def _game(self, standard, level=1):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.prepareBoard(level=level, ladybugCell=(0, 0), pickups={(10, 10): "Pickup__FLOWER"})
        return machine

    def _collision(self, machine):
        machine.call("World__nest__release")
        machine.poseInsect(0, 0, 0)
        machine.writeArrayWord("World__insects__frozen", 2, index=0)
