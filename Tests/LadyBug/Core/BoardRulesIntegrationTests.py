"""BoardRulesIntegrationTests.py
LadyBug integration tests

Check pickup rewards, color effects and pause/freeze boundaries through Board.step.

Ownership: Board, Letters, Score and insect-clock gameplay contracts.
Dependencies: Native Core calls; controlled positions and independent expected rewards.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class BoardRulesIntegrationTests(MachineTestCase):
    def testColorCycleRollover(self):
        machine = self.createMachine(LadyBugMachine)
        for fast, period, yellow, blue in ((False, 600, 31, 180), (True, 60, 20, 40)):
            machine.call("World__colorCycle__reset", fast=fast)
            for tick in range(1, 2 * period + 1):
                machine.call("World__colorCycle__step")
                elapsed = tick % period
                assert machine.readWord("World__colorCycle__elapsed") == elapsed
                machine.call("World__colorCycle__color")
                assert machine.cpu.a == (0 if elapsed < yellow else 1 if elapsed < blue else 2)

    @MachineTestCase.cases(standard=VideoStandard)
    def testPickupColorsAndHeartRewards(self, standard):
        # Previous color tick, pickup, multiplier, points, next multiplier, SPECIAL/EXTRA masks.
        cases = (
            (0, "FLOWER", 2, 20, 2, 0, 0),
            (0, "LETTER_E", 2, 1_600, 2, 4, 0),
            (30, "LETTER_E", 2, 600, 2, 0, 1),
            (179, "LETTER_E", 2, 200, 2, 0, 0),
            (599, "LETTER_E", 2, 1_600, 2, 4, 0),
            (0, "HEART", 2, 1_600, 2, 0, 0),
            (30, "HEART", 2, 600, 2, 0, 0),
            (179, "HEART", 1, 100, 2, 0, 0),
            (179, "HEART", 2, 200, 3, 0, 0),
            (179, "HEART", 3, 300, 5, 0, 0),
            (179, "HEART", 5, 500, 5, 0, 0),
        )
        for elapsed, pickup, multiplier, points, nextMultiplier, special, extra in cases:
            with self.subTest(pickup=pickup, elapsed=elapsed, multiplier=multiplier):
                machine = self._board(standard)
                machine.writeByte("World__score__multiplier", multiplier)
                machine.writeWord("World__colorCycle__elapsed", elapsed)
                machine.call("World__pickups__put", cx=0, cy=0, pickup="Pickup__" + pickup)
                machine.call("World__board__step", controls=0)
                assert machine.cpu.a == machine.symbol("Board__Result__NONE")
                assert machine.readScore() == points
                assert machine.readByte("World__score__multiplier") == nextMultiplier
                assert machine.readBytes("World__letters__masks", 2) == bytes((special, extra))
                assert machine.readByte("World__pickups__remaining") == 1
                assert machine.readArrayByte("World__pickups__grid", index=0) == machine.symbol("Pickup__NONE")
                expectedPause = 0 if pickup == "FLOWER" else 30
                assert machine.readByte("World__board__pauseFrames") == expectedPause
                changed = machine.readWord("World__board__cues") & machine.symbol("Sfx__MULTIPLIER")
                assert bool(changed) == (nextMultiplier != multiplier)

    @MachineTestCase.cases(standard=VideoStandard)
    def testDiscPauseStopsBoardClocksForThirtyTicks(self, standard):
        machine = self._board(standard)
        machine.call("World__pickups__put", cx=0, cy=0, pickup="Pickup__HEART")
        machine.call("World__board__step", controls=0)
        clocks = {"World__timeBar__elapsed": 1, "World__insectGroup__aliveFrames": 1, "World__pursuit__modeTimer": 1}
        before = machine.captureMemory(clocks)
        color = machine.readWord("World__colorCycle__elapsed")
        points = machine.readScore()
        for remaining in range(29, -1, -1):
            machine.call("World__board__step", controls=0)
            assert machine.readByte("World__board__pauseFrames") == remaining
            assert machine.captureMemory(clocks) == before
            assert machine.readWord("World__colorCycle__elapsed") == color
            assert machine.readScore() == points
            assert machine.readWord("World__board__cues") == 0
        machine.call("World__board__step", controls=0)
        assert machine.readByte("World__timeBar__elapsed") == before["World__timeBar__elapsed"][0] + 1
        assert machine.readByte("World__insectGroup__aliveFrames") == before["World__insectGroup__aliveFrames"][0] + 1
        assert machine.readWord("World__colorCycle__elapsed") == color + 1

    @MachineTestCase.cases(standard=VideoStandard)
    def testVegetableIsUnmultipliedAndFreezesOnlyMovement(self, standard):
        for level, points in ((1, 1_000), (255, 9_500)):
            with self.subTest(level=level):
                machine = self._board(standard, level)
                for _ in range(4):
                    machine.call("World__nest__release")
                assert machine.readByte("World__vegetable__shown") == 1
                for slot, (cx, cy) in enumerate(((0, 0), (10, 0), (0, 10), (10, 10))):
                    machine.poseInsect(slot, cx, cy)
                machine.placeLadybug(5, 5)
                machine.writeByte("World__score__multiplier", 5)
                positions = self._insectPositions(machine)
                pursuit = machine.readByte("World__pursuit__modeTimer")
                for tick in range(300):
                    machine.call("World__board__step", controls=0)
                    assert self._insectPositions(machine) == positions
                    assert machine.readWords("World__insects__frozen", 4) == (299 - tick,) * 4
                    assert machine.readScore() == points
                assert machine.readByte("World__vegetable__shown") == 0
                assert machine.readByte("World__pursuit__modeTimer") != pursuit
                assert machine.readByte("World__insectGroup__aliveSeconds") == 5
                machine.writeByte("World__insectGroup__fraction", 255)
                machine.call("World__board__step", controls=0)
                assert self._insectPositions(machine) != positions
                assert machine.readScore() == points

    def _board(self, standard, level=1):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.prepareBoard(level=level, ladybugCell=(0, 0), pickups={(10, 9): "Pickup__FLOWER"})
        return machine

    def _insectPositions(self, machine):
        return (machine.readBytes("World__insects__body__x", 4), machine.readBytes("World__insects__body__y", 4))
