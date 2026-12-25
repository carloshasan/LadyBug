"""SceneDecoderTests.py
LadyBug unit tests

Ownership: Direct ZX02 list traversal, destination bounds and raster operands.
Dependencies: Linked 6502 decoder and the active Atari palette.
"""

from Library.TestKit import MachineTestCase, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class SceneDecoderTests(MachineTestCase):
    def testDirectBlocksCrossPagesAndStopBeforeMetadata(self):
        machine = self.createMachine(LadyBugMachine)
        # ZX02 fixtures for a literal prefix and long run, then four literal bytes.
        blocks = (
            (0x73FF, bytes.fromhex("a3 fe ff 00 78 ff b5 01 ff f6 aa a8"), b"\xfe\xff\x00" + b"x" * 510),
            (0x76FE, bytes.fromhex("a6 00 01 02 03 aa a8"), bytes(range(4))),
        )
        source = 0x70FF
        stream = bytearray()
        for destination, packed, expected in blocks:
            stream.extend(destination.to_bytes(2, "little") + packed)
            machine.writeBytes(destination - 1, b"\xa5" * (len(expected) + 2))
        machine.writeBytes(source, stream + b"\x00\x00\x01\x02\x00")
        machine.cpu.a, machine.cpu.x = source & 255, source >> 8
        machine.call("scene_decode_stream")
        # zx02_source remains at the terminating word for the raster engine.
        assert machine.readPointer("KernelRegisters__R1") == source + len(stream)
        for destination, _, expected in blocks:
            assert machine.readBytes(destination - 1, len(expected) + 2) == b"\xa5" + expected + b"\xa5"

    @MachineTestCase.cases(standard=VideoStandard)
    def testBothBanksPatchOnlyColorOperands(self, standard):
        from py65.disassembler import Disassembler

        machine = self.createMachine(LadyBugMachine, standard=standard)
        decoder = Disassembler(machine.cpu)
        palette = machine.readBytes("ColorMap__NTSC", machine.symbol("GraphicsDriver__Color__COUNT"))
        region = self.artifacts.layout["SCENE_RODATA"]
        sceneStart = region["start"]
        sceneEnd = sceneStart + region["size"]
        expected = {}
        start = None

        def beforeDecode():
            nonlocal start
            # The destination word immediately precedes each compressed payload.
            source = machine.readPointer("KernelRegisters__R1")
            assert sceneStart <= source - 2 and source < sceneEnd, (scene, hex(source))
            start = machine.readPointer("KernelRegisters__R3")

        def beforePatch():
            # The last block is bank 1. Credit keeps the Title row's trailing jump.
            end = machine.readPointer("KernelRegisters__R3")  # Destination after decoding
            offset = start - machine.symbol("raster_bank_1")
            assert 0 <= offset and start < end <= machine.symbol("raster_scene_end_1")
            expected.clear()
            operands = []
            for bank in ("raster_bank_0", "raster_bank_1"):
                base = machine.symbol(bank)
                data = bytearray(machine.readBytes(base, end - start, index=offset))
                loads = []
                pos = 0
                while pos < len(data):
                    size, _ = decoder.instruction_at(base + offset + pos)
                    # Immediate loads hold either a palette index or a high charset page.
                    if data[pos] in (0xA9, 0xA2, 0xA0) and data[pos + 1] < len(palette):
                        loads.append((offset + pos + 1, data[pos], data[pos + 1]))
                        data[pos + 1] = palette[data[pos + 1]]
                    pos += size
                assert pos == len(data) and loads
                operands.append(loads)
                expected[base + offset] = bytes(data)
            assert operands[0] == operands[1]
            positions = bytes(position for position, _, _ in operands[0])
            terminator = machine.readPointer("KernelRegisters__R1")
            assert machine.readBytes(terminator, len(positions) + 3) == bytes(2) + positions + bytes(1)

        for scene in ("TITLE", "INSTRUCTION", "CARD", "EXTRA", "SPECIAL", "BOARD", "TITLE_CREDIT"):
            expected.clear()
            machine.call(
                "SceneLoader__loadScene",
                scene="GraphicsDriver__Scene__" + scene,
                onEntry={"zx02_decode": beforeDecode, "RasterEngine__setupScene": beforePatch},
            )
            assert len(expected) == 2
            if scene == "TITLE_CREDIT":
                for bank in range(2):
                    entry = machine.symbol(f"raster_own_entry_{bank}_1")
                    assert entry + len(expected[entry]) == machine.symbol(f"raster_own_tail_{bank}_1")
            else:
                assert min(expected) == machine.symbol("raster_bank_0")
            for address, data in expected.items():
                assert machine.readBytes(address, len(data)) == data, (scene, hex(address))

    @MachineTestCase.cases(standard=VideoStandard)
    def testCreditPreservesOtherTitleRows(self, standard):
        machine = self.createMachine(LadyBugMachine, standard=standard)

        def unchangedRows(bank):
            base = machine.symbol(f"raster_bank_{bank}")
            entry = machine.symbol(f"raster_own_entry_{bank}_1")
            tail = machine.symbol(f"raster_own_tail_{bank}_1")
            end = machine.symbol(f"raster_scene_end_{bank}")
            return machine.readBytes(base, entry - base), machine.readBytes(tail, end - tail)

        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE")
        title = [unchangedRows(bank) for bank in range(2)]
        for bank in range(2):
            assert machine.readBytes(f"RasterEngine__ownCounts{bank}", 6) == bytes((6, 1, 1, 0, 0, 0))

        machine.call("SceneLoader__loadScene", scene="GraphicsDriver__Scene__TITLE_CREDIT")
        for bank in range(2):
            assert unchangedRows(bank) == title[bank]
            assert machine.readBytes(f"RasterEngine__ownCounts{bank}", 6) == bytes((6, 2, 1, 0, 0, 0))
