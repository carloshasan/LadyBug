"""LadybugMovementIntegrationTests.py
LadyBug integration tests

Verify one-pixel steps and intentional holds in unobstructed maze lanes for both standards.

Ownership: Ladybug and maze movement.
Dependencies: native Ladybug movement and Maze queries.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.VideoStandards import LADYBUG_SPEED


class LadybugMovementIntegrationTests(MachineTestCase):
    @MachineTestCase.cases(standard=VideoStandard)
    def testStraightLaneSteps(self, standard):
        movementCases = 0
        machine = self.createMachine(LadyBugMachine, standard=standard)
        # Vertical directions occupy the numeric range below LEFT.
        assert set(range(machine.symbol("Dir__LEFT"))) == {machine.symbol("Dir__UP"), machine.symbol("Dir__DOWN")}
        assert all(machine.symbol("Dir__" + name) >= machine.symbol("Dir__LEFT") for name in ("LEFT", "RIGHT", "NONE"))
        machine.call("World__maze__reset")
        for direction, expected in (("LEFT", (-1, 0)), ("RIGHT", (1, 0)), ("UP", (0, -1)), ("DOWN", (0, 1))):
            origin = self._clearLane(machine, direction)
            for fraction in range(12):
                with self.subTest(standard=standard, direction=direction, fraction=fraction):
                    self._checkStep(machine, direction, origin, fraction, expected)
                    movementCases += 1
        self.evidence = dict(ladybug_picture_step_cases=movementCases)

    def _clearLane(self, machine, direction):
        direction = machine.symbol("Dir__" + direction)
        for row in range(machine.symbol("Maze__ROWS")):
            for column in range(machine.symbol("Maze__COLUMNS")):
                machine.call("World__maze__hasWall", cx=column, cy=row, d=direction)
                if machine.cpu.a:
                    continue
                machine.call("World__maze__turnstileAt", cx=column, cy=row, d=direction)
                if machine.cpu.a == machine.symbol("Maze__NO_TURNSTILE"):
                    return column, row
        self.fail("No unobstructed maze lane")

    def _checkStep(self, machine, direction, origin, fraction, expected):
        machine.call("World__ladybug__reset")
        x = machine.readArrayByte("Maze__CENTRE_X", index=origin[0])
        y = origin[1] << machine.symbol("Maze__CELL_H_SHIFT")
        machine.writeByte("World__ladybug__body__x", x)
        machine.writeByte("World__ladybug__body__y", y)
        axis = "X" if direction in ("LEFT", "RIGHT") else "Y"
        machine.writeByte("World__ladybug__fraction" + axis, fraction)
        period = 3
        for tick in range(1, period + 1):
            machine.call("World__ladybug__move", controls="Controls__" + direction)
            total = fraction + tick * LADYBUG_SPEED
            pixels = total // 12
            actual = (machine.readByte("World__ladybug__body__x") - x, machine.readByte("World__ladybug__body__y") - y)
            wanted = (expected[0] * pixels, expected[1] * pixels)
            assert actual == wanted, (direction, fraction, tick, actual, wanted)
            assert machine.readByte("World__ladybug__fraction" + axis) == total % 12
        assert pixels == period - 1
