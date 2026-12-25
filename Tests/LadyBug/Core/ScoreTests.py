"""ScoreTests.py
LadyBug unit tests

Test bounded score arithmetic and its callers' award-size preconditions separately.

Ownership: ScoreTests contracts.
Dependencies: Linked artifacts and native test APIs.
"""

from Library.TestKit import MachineTestCase, MemoryImage
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class ScoreTests(MachineTestCase):
    def testBoundedAdditionAndMultipliers(self):
        """Compare bounded decimal arithmetic with integer arithmetic, including carries/cap."""
        machine = self.createMachine()
        width = machine.symbol("Score__DIGITS")
        maximum = 10**width - 1
        initial = (0, 1, 9, 99, 999, 9999, 99999, maximum)
        additions = 0
        for base in initial:
            for amount in range(1001):
                self._setScore(machine, base, width)
                machine.call("World__score__addUnmultipliedUnits", amount=amount)
                digits = machine.readBytes("World__score__digits", width)
                assert all(digit < 10 for digit in digits), (base, amount, digits)
                assert sum(digit * 10**index for index, digit in enumerate(digits)) == min(maximum, base + amount)
                additions += 1
        multipliers = self._multipliers(machine)
        # These cases are hand-lowered to shifts in addUnits; changing the table needs new code.
        assert multipliers == {1, 2, 3, 5}
        multiplied = 0
        for multiplier in multipliers:
            for units in range(256):
                if units * multiplier > 1000:
                    continue
                base = 999
                self._setScore(machine, base, width)
                machine.writeByte("World__score__multiplier", multiplier)
                machine.call("World__score__addUnits", units=units)
                digits = machine.readBytes("World__score__digits", width)
                assert all(digit < 10 for digit in digits)
                assert sum(digit * 10**index for index, digit in enumerate(digits)) == base + units * multiplier
                multiplied += 1
        self.evidence = dict(decimal_additions=additions, multiplied_additions=multiplied)

    def testHighScoreUsesMostSignificantDifference(self):
        machine = self.createMachine(LadyBugMachine)
        for index in range(machine.symbol("Score__DIGITS")):
            boundary = 50 * 10**index
            for score, high in ((boundary, boundary - 10), (boundary - 10, boundary), (boundary, boundary)):
                machine.writeScore(score)
                machine.writeScore(high, high=True)
                machine.call("World__score__updateHigh")
                assert machine.readScore(high=True) == max(score, high)
                assert machine.readScore() == score

    def testProductionAwardBounds(self):
        """Every production award must satisfy the bounded Score API input contract."""
        memory = MemoryImage.fromArtifacts(self.artifacts)
        multipliers = self._multipliers(memory)
        assert memory.symbol("Score__POINTS_PER_UNIT") == 10  # pointsFromUnits uses x8+x2.
        assert memory.symbol("Game__SPECIAL_BONUS_UNITS") <= 1000
        assert max(memory.readWords("Vegetable__UNITS", memory.symbol("Vegetable__KIND_COUNT"))) <= 1000
        for color in ("RED", "YELLOW", "BLUE"):
            units = memory.readArrayByte("Board__DISC_UNITS_BY_COLOR", index=memory.symbol("Color__" + color))
            assert units * max(multipliers) <= 1000

    def _multipliers(self, machine):
        multipliers = {1}
        value = 1
        while True:
            value = machine.readArrayByte("Score__NEXT_MULTIPLIER", index=value)
            if value in multipliers:
                break
            multipliers.add(value)
        return multipliers

    def _setScore(self, machine, value, width):
        machine.writeBytes("World__score__digits", (value // 10**index % 10 for index in range(width)))
