"""NestIntegrationTests.py
LadyBug integration tests

Check timed releases, the fourth-insect vegetable and skull replacement.

Ownership: Board/TimeBar/Nest/Insect lifecycle interaction.
Dependencies: Native Core ticks with safe positions; no substituted release calls.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class NestIntegrationTests(MachineTestCase):
    @MachineTestCase.cases(standard=VideoStandard)
    def testTimerReleasesFourInsectsAndReplacesSkullVictim(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.prepareBoard(ladybugCell=(10, 10), pickups={(0, 10): "Pickup__FLOWER"})
        assert machine.readByte("World__levelConfig__timeBarTickFrames") == 11
        for released in range(1, 5):
            # Freeze movement, not the release/pursuit clocks, to keep this scenario safe.
            machine.call("World__insectGroup__freezeActive", frames=700)
            for tick in range(1, 661):
                machine.call("World__board__step", controls=0)
                cues = machine.readWord("World__board__cues")
                assert bool(cues & machine.symbol("Sfx__TICK")) == (tick % 11 == 0)
                assert bool(cues & machine.symbol("Sfx__WARNING")) == (tick == 550)
                if tick == 659:
                    assert self._states(machine).count(machine.symbol("Insect__State__ACTIVE")) == released - 1
            states = self._states(machine)
            assert states.count(machine.symbol("Insect__State__ACTIVE")) == released
            assert states.count(machine.symbol("Insect__State__WAITING")) == int(released < 4)
            assert machine.readByte("World__vegetable__shown") == int(released == 4)
            assert machine.readByte("World__timeBar__lap") == released % 2
            assert machine.readByte("World__timeBar__ticks") == 0
            assert machine.readByte("World__timeBar__elapsed") == 0
        # Place a released insect one pixel before a skull's center.
        machine.poseInsect(0, 0, 0)
        machine.writeArrayByte("World__insects__body__y", 1, index=0)
        machine.writeByte("World__insectGroup__fraction", 255)
        machine.call("World__pickups__put", cx=0, cy=0, pickup="Pickup__SKULL")
        machine.call("World__board__step", controls=0)
        assert machine.readWord("World__board__cues") & machine.symbol("Sfx__SKULL_KILL")
        assert machine.readArrayByte("World__pickups__grid", index=0) == machine.symbol("Pickup__NONE")
        assert self._states(machine).count(machine.symbol("Insect__State__ACTIVE")) == 3
        assert self._states(machine).count(machine.symbol("Insect__State__WAITING")) == 1
        assert machine.readByte("World__vegetable__shown") == 0
        # The full-period boundary is already covered above; advance to the replacement's expiry.
        machine.writeByte("World__timeBar__ticks", 59)
        machine.writeByte("World__timeBar__elapsed", 10)
        machine.call("World__board__step", controls=0)
        assert self._states(machine).count(machine.symbol("Insect__State__ACTIVE")) == 4
        assert self._states(machine).count(machine.symbol("Insect__State__WAITING")) == 0
        assert machine.readByte("World__vegetable__shown") == 1

    def _states(self, machine):
        return machine.readBytes("World__insects__state", 4)
