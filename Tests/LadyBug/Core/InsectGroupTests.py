"""InsectGroupTests.py
LadyBug unit tests

Check fractional movement, age-based speed steps and chase duration at the age cap.

Ownership: Insect movement and age boundaries.
Dependencies: native InsectGroup, LevelConfig and Pursuit calls.
"""

from collections import Counter

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.VideoStandards import INSECT_SPEEDS, PLAYFIELD_REFRESHES


class InsectGroupTests(MachineTestCase):
    def testZeroPixelTickUpdatesWaitingAndFrozenInsects(self):
        machine = self.createMachine(LadyBugMachine)
        machine.startPlay()
        machine.call("World__nest__release")
        machine.call("World__insectGroup__freezeActive", frames=2)
        assert machine.readByte("World__insectGroup__fraction") == 0
        assert machine.readArrayByte("World__insects__state", index=1) == machine.symbol("Insect__State__WAITING")
        phase = machine.readArrayByte("World__insects__body__anim", index=1)
        machine.call("World__board__step", controls=0)
        assert machine.readByte("World__insectGroup__fraction") == 136
        assert machine.readArrayWord("World__insects__frozen", index=0) == 1
        assert machine.readArrayByte("World__insects__body__anim", index=1) == phase + 1

    @MachineTestCase.cases(standard=VideoStandard)
    def testFractionalMovement(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)

        count = 0
        for step, speed in enumerate(INSECT_SPEEDS):
            assert 0 < speed < 256
            machine.writeByte("World__levelConfig__insectSpeedStep", step)
            for fraction in range(256):
                machine.writeByte("World__insectGroup__fraction", fraction)
                machine.call("World__insectGroup__advance")
                assert machine.cpu.a == (fraction + speed) // 256, (step, fraction)
                assert machine.readByte("World__insectGroup__fraction") == (fraction + speed) % 256, (step, fraction)
                count += 1

        self.evidence = dict(insect_accumulator_cases=count)

    @MachineTestCase.cases(standard=VideoStandard)
    def testFractionalStepPatternsAtBoardCadence(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        machine.call("World__levelConfig__load", level=1)
        assert machine.readByte("World__levelConfig__insectSpeedStep") == 0
        movement = []
        expectedByTier = ({1: 30, 2: 2}, {1: 24, 2: 8}, {1: 12, 2: 20}, {1: 2, 2: 30})
        for tier, expected in zip((0, 6, 12, 15), expectedByTier):
            machine.call("World__insectGroup__reset")
            machine.writeByte("World__levelConfig__insectSpeedStep", tier)
            advances = []
            for _ in range(32):
                distance = 0
                for _ in range(PLAYFIELD_REFRESHES):
                    machine.call("World__insectGroup__advance")
                    distance += machine.cpu.a
                advances.append(distance)
            assert Counter(advances) == expected, (tier, advances)
            assert machine.readByte("World__insectGroup__fraction") == 0
            if tier == 0:
                assert advances == ([1] * 15 + [2]) * 2
            movement.append(dict(Counter(advances)))
        self.evidence = dict(insect_steps_by_tier_at_board_cadence=movement)

    @MachineTestCase.cases(standard=VideoStandard)
    def testAgeAdvancesSpeedAndCapsChaseDuration(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        cases = 0
        for baseStep in (0, 5, 11, 14, 15):
            for seconds in (0, 15, 16, 31, 32, 239, 240):
                with self.subTest(base=baseStep, seconds=seconds):
                    machine.writeByte("World__levelConfig__insectSpeedStep", baseStep)
                    machine.writeByte("World__insectGroup__aliveSeconds", seconds)
                    machine.writeByte("World__insectGroup__fraction", 255)
                    machine.call("World__insectGroup__advance")
                    step = min(baseStep + seconds // 16, len(INSECT_SPEEDS) - 1)
                    total = 255 + INSECT_SPEEDS[step]
                    assert machine.cpu.a == total // 256
                    assert machine.readByte("World__insectGroup__fraction") == total % 256
                    cases += 1

        # Level 19 starts a chase on the first second after each Pursuit reset.
        machine.call("World__levelConfig__load", level=19)
        machine.call("World__insectGroup__reset")
        for seconds in range(242):
            age = min(seconds, 240)
            machine.call("World__pursuit__reset")
            assert machine.readByte("World__insectGroup__aliveSeconds") == age
            machine.call("World__pursuit__step", secondTicked=True)
            assert machine.readByte("World__pursuit__chaseSeconds") == 3 + age // 16
            machine.writeByte("World__insectGroup__aliveFrames", 59)
            machine.call("World__insectGroup__stepAlive")
            assert machine.cpu.a == 1
        self.evidence = dict(age_speed_cases=cases, chase_ages=241)
