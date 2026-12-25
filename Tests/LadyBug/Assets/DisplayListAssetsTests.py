"""DisplayListAssetsTests.py
Lady Bug asset tests

Ownership: Loaded lists, DLI positions and raster timing limits.
Dependencies: Native scene loader and ANTIC display list storage.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class DisplayListAssetsTests(MachineTestCase):
    def testLoadedDisplayLists(self):
        machine = self.createMachine(LadyBugMachine)
        start = machine.symbol("GraphicsDriver__displayList")
        jump = bytes([0x41]) + start.to_bytes(2, "little")
        for scene, length in (("TITLE", 38), ("TITLE_CREDIT", 47), ("INSTRUCTION", 46), ("CARD", 46), ("BOARD", 46)):
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
            data = machine.readBytes(start, length)
            assert data.endswith(jump), scene
            if scene == "TITLE":
                prompt = data[:24]
            elif scene == "TITLE_CREDIT":
                assert data[:24] == prompt
                screen = machine.symbol("GraphicsDriver__screen")
                assert data[26:29] == bytes([0x4D]) + screen.to_bytes(2, "little")
                assert data[34:37] == bytes([0x4D]) + (screen + 25 * 40).to_bytes(2, "little")

    @MachineTestCase.cases(standard=VideoStandard)
    def testPlayerWritesFitBeforeNextRasterRow(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)
        # PMG bands need not change on the line immediately after a DLI.
        # Title's final row only restores color. Card keeps three boundary lines in the preceding band.
        layouts = {
            "TITLE": ([163, 205], [164]),
            "BOARD": ([35, 221], [36, 222]),
            "CARD": ([35, 105, 153, 185, 221], [36, 107, 155, 187, 222]),
            "INSTRUCTION": ([35, 89, 221], [36, 90, 222]),
        }
        overlays = {"TITLE_CREDIT": "TITLE", "EXTRA": "CARD", "SPECIAL": "CARD"}
        for scene in (*layouts, *overlays):
            machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__" + scene)
            bases, boundaries = layouts[overlays.get(scene, scene)]
            lines = self._interruptLines(machine)
            assert lines == ([163, 207] if scene == "TITLE_CREDIT" else bases), scene
            bands = machine.readBytes("PlayerGraphicsDriver__bandOf", 256)
            assert bands == bytes(sum(line >= start for start in boundaries) for line in range(256)), scene
            base = machine.readByte("SceneLoader__baseScene")
            count = machine.readByte("PlayerGraphicsDriver__bandCount")
            assert count == len(lines) + 1 == machine.readArrayByte("PlayerRasterDriver__FLOW_BANDS", index=base)
            offset = machine.readArrayByte("PlayerRasterDriver__ROW_SCENE_OFFSET", index=base)
            for part, line in enumerate(bases, start=1):
                assert machine.readArrayByte("PlayerRasterDriver__ROW_BASE", index=offset + part) == line
                limit = (bases[part], 8) if part < len(bases) else (255, 113)
                for stores in range(6 if part == 1 else 2):
                    start = machine.readArrayByte("PlayerRasterDriver__ROW_PLAYER_OFFSET", index=stores)
                    assert start == 9 * stores
                    for slot in range(start, start + 9):
                        delay = machine.readArrayByte("PlayerRasterDriver__LATEST_LINE", index=slot)
                        cycle = machine.readArrayByte("PlayerRasterDriver__LATEST_CYCLE", index=slot)
                        assert (line + delay, cycle) <= limit, (scene, part, slot)

    @staticmethod
    def _interruptLines(machine):
        # ANTIC starts at line 8. Each DLI fires on the last line of its instruction.
        address = machine.symbol("GraphicsDriver__displayList")
        end = address + machine.symbol("__DISPLAY_LIST_SIZE__")
        line = 8
        lines = []
        while address < end:
            instruction = machine.readByte(address)
            if instruction == 0x41:
                return lines
            address += 1
            mode = instruction & 15
            if mode == 0:
                line += ((instruction >> 4) & 7) + 1
            else:
                line += {4: 8, 5: 16, 13: 2, 14: 1}[mode]
                if instruction & 0x40:
                    address += 2  # Load memory scan address.
            if instruction & 0x80:
                lines.append(line - 1)
        assert False, "Missing display list jump"
