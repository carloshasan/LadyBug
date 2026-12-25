"""TurnstileIntegrationTests.py
LadyBug integration tests

Player contact rotates gates and invalidates routes; insects respect blocked crossings.

Ownership: Ladybug/Maze/Paths and insect gate behavior.
Dependencies: Real movement and board steps with explicit actor positions.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class TurnstileIntegrationTests(MachineTestCase):
    @MachineTestCase.cases(standard=VideoStandard)
    def testPlayerRotatesHorizontalAndVerticalGates(self, standard):
        for gate, cx, cy, direction, ticks in ((0, 1, 0, "DOWN", 2), (2, 3, 1, "RIGHT", 4)):
            with self.subTest(gate=gate):
                machine = self.createMachine(LadyBugMachine, standard=standard)
                machine.startPlay()
                machine.placeLadybug(cx, cy)
                for _ in range(32):
                    machine.call("World__paths__step", cx=cx, cy=cy)
                assert machine.readByte("World__paths__stale") == 0
                previous = machine.readArrayByte("World__turnstiles__orientation", index=gate)
                cell = cy * 11 + cx
                bit = machine.readArrayByte("Maze__DIR_BIT", index=machine.symbol("Dir__" + direction))
                assert machine.readArrayByte("World__maze__open", index=cell) & bit == 0
                flips = 0
                for _ in range(ticks):
                    machine.call("World__ladybug__move", controls="Controls__" + direction)
                    flips += machine.cpu.a
                assert flips == 1
                assert machine.readArrayByte("World__turnstiles__orientation", index=gate) != previous
                assert machine.readArrayByte("World__maze__open", index=cell) & bit
                assert machine.readByte("World__paths__stale") == 1

    @MachineTestCase.cases(standard=VideoStandard)
    def testInsectCannotRotateClosedGate(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.prepareBoard(ladybugCell=(10, 10), pickups={(0, 10): "Pickup__FLOWER"})
        machine.call("World__nest__release")
        machine.poseInsect(0, 1, 0)
        machine.writeArrayByte("World__insects__body__dir", "Dir__DOWN", index=0)
        machine.writeByte("World__ladybug__body__dir", "Dir__LEFT")
        machine.writeByte("World__pursuit__modeTimer", 255)
        machine.writeByte("World__insectGroup__fraction", 255)
        previous = machine.readArrayByte("World__turnstiles__orientation", index=0)
        machine.call("World__board__step", controls=0)
        assert machine.readArrayByte("World__turnstiles__orientation", index=0) == previous
        assert machine.readArrayByte("World__insects__body__y", index=0) == 0
        assert machine.readArrayByte("World__insects__body__x", index=0) == 11
