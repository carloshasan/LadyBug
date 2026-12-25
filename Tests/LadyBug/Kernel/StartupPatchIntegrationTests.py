"""StartupPatchIntegrationTests.py
LadyBug integration tests

Test register detection, startup writes and the shared movement settings.

Ownership: Startup patching contracts.
Dependencies: native startup patcher and runtime clearing.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.VideoStandards import INSECT_SPEEDS, PROFILE_CONSTANTS


class StartupPatchIntegrationTests(MachineTestCase):
    def testDetectionAndVideoPatchBounds(self):
        artifacts = self.artifacts
        machine = self.createMachine(LadyBugMachine)
        image = artifacts.readProgram()

        stack = set(range(0x100, 0x200))
        first = machine.symbol("ColorMap__NTSC")
        colors = {
            address: image[address] for address in range(first, first + machine.symbol("GraphicsDriver__Color__COUNT"))
        }
        ntscColors = bytes(colors.values())
        palColors = machine.readBytes(first + len(colors), len(colors))
        cycles = {}
        for register in range(256):
            for address in colors:
                machine.data[address] = image[address]
            machine.data[0xD014] = register
            pal = register & 0x0E == 0
            before = bytes(machine.data)
            patchCycles = machine.call("StartupPatchDriver__initialize")
            expectedColors = palColors if pal else ntscColors
            assert machine.readBytes("ColorMap__NTSC", len(colors)) == expectedColors, (register, "startup palette")
            changed = {index for index, (a, b) in enumerate(zip(before, machine.data)) if a != b}
            standard = VideoStandard.PAL if pal else VideoStandard.NTSC
            assert changed <= set(colors) | stack
            cycles[standard] = dict(patcher=patchCycles)

        self.evidence = dict(register_cases=256, startup_cycles_RTS_included=cycles)

    def testRuntimeInitializationPreservesDefaults(self):
        artifacts = self.artifacts
        machine = self.createMachine(LadyBugMachine)
        image = artifacts.readProgram()
        layout = artifacts.layout

        # Run real runtime clearing and verify the linked movement profile.
        machine.data[:] = image
        first, size = layout["BSS"]["start"], layout["BSS"]["size"]
        machine.data[first : first + size] = bytes([0xA5]) * size
        machine.cpu.pc = machine.symbol("__s8_start")
        machine.cpu.sp = 255
        machine.runUntil("LadyBugApplication__initialize", maxCycles=1_000_000)
        assert machine.readBytes(first, size) == bytes(size), "Runtime did not clear BSS"
        for field, value in PROFILE_CONSTANTS.items():
            assert machine.symbol(field) == value, field
        assert machine.readBytes("InsectGroup__SPEEDS", len(INSECT_SPEEDS)) == bytes(INSECT_SPEEDS)
        self.evidence = dict(cleared_bss_bytes=size)
