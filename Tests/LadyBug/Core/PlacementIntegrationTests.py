"""PlacementIntegrationTests.py
LadyBug integration tests

Verify complete board deals, the skull curve and selective skull removal.

Ownership: Placement/Pickups board composition contracts.
Dependencies: Linked artifacts and native test APIs.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class PlacementIntegrationTests(MachineTestCase):
    # Approved 19-level skull curve; each board has 117 occupied cells, three
    # letters (one per family) and three hearts. Remaining occupied cells are flowers/skulls.

    SKULLS_BY_LEVEL = (2, 3, 3, 3, 4, 4, 4, 4, 4, 5, 5, 5, 5, 5, 5, 5, 6, 6, 6)
    LETTER_FAMILIES = ("XTR", "SPCIL", "EA")

    @MachineTestCase.cases(standard=VideoStandard)
    def testDealsRequiredPickupsAndRemovesOnlySkulls(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        assert machine.symbol("LevelConfig__LEVELS") == len(self.SKULLS_BY_LEVEL)
        none, flower, skull, heart = (machine.symbol("Pickup__" + name) for name in ("NONE", "FLOWER", "SKULL", "HEART"))
        families = tuple(
            {machine.symbol("Pickup__LETTER_" + letter) for letter in family} for family in self.LETTER_FAMILIES
        )
        cases = (*enumerate(self.SKULLS_BY_LEVEL, start=1), (20, 6), (255, 6))
        for level, expectedSkulls in cases:
            with self.subTest(level=level):
                machine.call("World__levelConfig__load", level=level)
                assert machine.readByte("World__levelConfig__skulls") == expectedSkulls
                assert machine.readByte("World__levelConfig__vegetableKind") == min(level - 1, 17)
                machine.call("World__random__seed", value=0x1234)
                machine.call("World__placement__deal", skulls=expectedSkulls)
                grid = machine.readBytes("World__pickups__grid", machine.symbol("Maze__CELLS"))
                assert grid.count(none) == 4
                assert grid.count(flower) == 111 - expectedSkulls
                assert grid.count(heart) == 3
                assert grid.count(skull) == expectedSkulls
                dealt = machine.readBytes("World__pickups__dealt", 3)
                for letter, family in zip(dealt, families):
                    assert letter in family and letter in grid
                    assert sum(value in family for value in grid) == 1, family
                assert machine.readByte("World__pickups__remaining") == 117 - expectedSkulls
                assert machine.readByte("World__pickups__skulls") == expectedSkulls
                machine.call("World__pickups__removeSkulls")
                assert machine.readBytes("World__pickups__grid", len(grid)) == bytes(
                    none if value == skull else value for value in grid
                )
                assert machine.readByte("World__pickups__skulls") == 0
                assert machine.readByte("World__pickups__remaining") == 117 - expectedSkulls
        self.evidence = dict(level_deals=len(cases))
