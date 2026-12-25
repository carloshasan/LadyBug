"""WordCheatIntegrationTests.py
LadyBug integration tests

Forced completion must update Letters, Game mode and sound cues together.

Ownership: Word-cheat, letter-mask and fanfare-entry contracts.
Dependencies: Linked artifacts and native test APIs.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class WordCheatIntegrationTests(MachineTestCase):
    @MachineTestCase.cases(standard=VideoStandard)
    def testForcedWordCompletion(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        for word in ("SPECIAL", "EXTRA"):
            machine.call("World__reset")
            index = machine.symbol("Letters__Word__" + word)
            other = machine.symbol("Letters__Word__EXTRA" if word == "SPECIAL" else "Letters__Word__SPECIAL")
            machine.writeArrayByte("World__letters__masks", 1, index=other)
            machine.writeByte("Game__mode", "Game__Mode__PLAY")
            assert machine.readByte("World__cheats__cheated") == 0
            machine.call("World__game__cheat", command="Cheats__Command__" + word)
            assert machine.readByte("World__cheats__cheated") == 1
            # A completed word has one bit set per letter.
            assert machine.readArrayByte("World__letters__masks", index=index) == (1 << len(word)) - 1
            assert machine.readArrayByte("World__letters__masks", index=other) == 1
            assert machine.readByte("Game__mode") == machine.symbol("Game__Mode__FANFARE")
            assert machine.readByte("Game__fanfareWord") == index
            assert machine.readWord("Game__sfx") & machine.symbol("Sfx__" + word)
