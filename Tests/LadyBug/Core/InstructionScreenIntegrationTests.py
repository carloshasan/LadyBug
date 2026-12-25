"""InstructionScreenIntegrationTests.py
LadyBug integration tests

Verify movement windows and pickup color alignment within the same instruction run.

Ownership: Instruction walking and pickups.
Dependencies: native instruction screen, Ladybug and pickup/color state.
"""

from collections import deque

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class InstructionScreenIntegrationTests(MachineTestCase):
    @MachineTestCase.cases(standard=VideoStandard)
    def testWalkingAndColorAlignedPickups(self, standard):
        """Check steady picture-sized motion and color-aligned pickups in native Core."""
        ticks = 0
        pickups = 0
        windows = 0
        actor = self.createMachine(LadyBugMachine, standard=standard)
        actor.call("World__game__enter", mode="Game__Mode__INSTRUCTION")
        instructionFrames = actor.readWord("World__game__wait")
        actor.call("World__instructionScreen__start")
        assert instructionFrames == 1440
        cells = actor.symbol("Maze__CELLS")
        previous = actor.readBytes("World__pickups__grid", cells)
        expectedPickups = sum(value != actor.symbol("Pickup__NONE") for value in previous)
        taken = 0
        windowsByLane = [0, 0, 0]
        refreshes = actor.symbol("InstructionScreen__STEP_FRAMES")
        assert refreshes == 2
        history = deque(maxlen=refreshes + 1)
        for tick in range(1, instructionFrames + 1):
            lane = actor.readByte("World__instructionScreen__row")
            actor.call("World__instructionScreen__step", clock=tick)
            current = actor.readBytes("World__pickups__grid", cells)
            for before, after in zip(previous, current):
                if before != actor.symbol("Pickup__NONE") and after == actor.symbol("Pickup__NONE"):
                    if before != actor.symbol("Pickup__SKULL"):
                        color = actor.readArrayByte("InstructionScreen__WANT_COLOR", index=lane)
                        assert actor.readWord("World__colorCycle__elapsed") == actor.readArrayByte(
                            "ColorCycle__MIDDLE", index=color
                        )
                        assert actor.readByte("World__instructionScreen__pauseFrames") == actor.symbol(
                            "Pickup__DISC_PAUSE_FRAMES"
                        )
                    taken += 1
            previous = current
            history.append(
                (
                    actor.readByte("World__instructionScreen__row"),
                    actor.readByte("World__instructionScreen__walking"),
                    actor.readByte("World__instructionScreen__pauseFrames"),
                    actor.readByte("World__ladybug__body__x"),
                )
            )
            if len(history) == refreshes + 1 and all(
                row == history[0][0] and walking and not pause for row, walking, pause, x in history
            ):
                assert history[-1][3] - history[0][3] == 1, (standard, tick, list(history))
                windows += 1
                windowsByLane[history[0][0]] += 1
            ticks += 1
        assert all(count > 0 for count in windowsByLane), (standard, windowsByLane)
        assert taken == expectedPickups, (standard, taken, expectedPickups)
        last = actor.symbol("ImageSelectionAssets__LADYBUG_DEATH_FRAMES") - 1
        assert actor.readWord("World__ladybug__deathAnim") > actor.readArrayByte(
            "ImageSelectionAssets__LADYBUG_DEATH_START_FRAMES", index=last
        )
        pickups += taken
        self.evidence = dict(ticks=ticks, pickups=pickups, one_pixel_windows=windows)
