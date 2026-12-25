"""BootstrapIntegrationTests.py
LadyBug integration tests

Execute the real bootstrap and compare expanded RAM with the linked image.

Requires py65 for this check only; the production builder uses the standard library.
This is an instruction-level startup check, not Atari DMA or physical-loader timing.

Ownership: Lady Bug unpack regression checks.
Dependencies: Existing build output and the native/emulator test helpers.
"""

from hashlib import sha256

from Library.TestKit import ArtifactTestCase


class BootstrapMemory(bytearray):
    def __init__(self, start, end, allowed):
        super().__init__(65536)
        self.cursor = start
        self.end = end
        self.allowed = allowed
        self.active = False
        self.port = 0xFF  # OS ROM visible; loader has already disabled BASIC.
        self.direction = 255

    def romVisible(self, address):
        return (self.port & 1 and (0xC000 <= address < 0xD000 or address >= 0xD800)) or (
            not self.port & 2 and 0xA000 <= address < 0xC000
        )

    def __getitem__(self, key):
        value = super().__getitem__(key)
        if isinstance(key, int):
            if key == 0xD301:
                return self.port if super().__getitem__(0xD303) & 4 else self.direction
            if self.romVisible(key):
                return 0xEA
        if self.active and isinstance(key, int) and self.cursor <= key < self.end:
            assert key == self.cursor, ("nonsequential packed read", hex(key), hex(self.cursor))
            self.cursor += 1
        return value

    def __setitem__(self, key, value):
        if self.active and isinstance(key, int):
            assert not self.cursor <= key < self.end, ("unread input overwritten", hex(key))
            assert key in self.allowed, ("unexpected startup write", hex(key))
            assert not self.romVisible(key), ("write before ROM disabled", hex(key))
        if key == 0xD301:
            if super().__getitem__(0xD303) & 4:
                self.port = value
            else:
                self.direction = value
        super().__setitem__(key, value)


class BootstrapIntegrationTests(ArtifactTestCase):
    requiresCpu = True

    STORED_SEGMENTS = frozenset(
        ("CODE", "RODATA", "DATA", "RASTER_CODE0", "RASTER_CODE1", "HEADER_CHARSET", "SCENE_RODATA")
    )

    def testGreetingFollowsFinalJumpInsideDecoderPage(self):
        report = self.artifacts.readReport("xex")
        block = self._readRecords(self.artifacts.readXex(), report)[0][1]
        start = report["bootstrap_bytes"]
        page = block[start : start + 256]
        jump = b"\x4c" + report["program_start"].to_bytes(2, "little")
        greeting = b"MERRY XMAS 2026! KEEP THE ATARI ALIVE!\r\n- CARLOS HASAN"
        assert page[: report["decoder_bytes"]].endswith(jump + greeting)
        assert not any(page[report["decoder_bytes"] :])

    def testBootstrapExpandsLinkedRegions(self):
        artifacts = self.artifacts
        report = artifacts.readReport("xex")
        layout = artifacts.layout
        image = artifacts.readProgram()
        xex = artifacts.readXex()
        records = self._readRecords(xex, report)

        stored = self._storedRegions(layout, report["copy_order"])
        memory = self._prepareMemory(report, records, stored)
        cpu, instructions = self._execute(memory, report)
        self._verifyExpanded(memory, cpu, image, stored)
        self.evidence = dict(
            category="py65 native bootstrap/unpack; no DMA/IRQ scheduling",
            xex_sha256=sha256(xex).hexdigest(),
            xex_records=2,
            initad_records=0,
            stored_regions=len(stored),
            identical_game_bytes=sum(r["size"] for r in stored.values()),
            cpu_cycles_to_swift8_start=cpu.processorCycles,
            instructions=instructions,
            physical_loader_verified=False,
        )

    def testUnpackReportRequiresEveryStoredRegion(self):
        order = self.artifacts.readReport("xex")["copy_order"]
        for missing in self.STORED_SEGMENTS:
            with self.subTest(missing=missing), self.assertRaisesRegex(AssertionError, "stored region coverage"):
                self._storedRegions(self.artifacts.layout, [name for name in order if name != missing])
        with self.assertRaisesRegex(AssertionError, "duplicate stored regions"):
            self._storedRegions(self.artifacts.layout, [*order, order[0]])

    def _readRecords(self, xex, report):
        assert xex[:2] == b"\xff\xff"
        offset = 2
        records = []
        while offset < len(xex):
            start = int.from_bytes(xex[offset : offset + 2], "little")
            end = int.from_bytes(xex[offset + 2 : offset + 4], "little") + 1
            assert start < end and offset + 4 + end - start <= len(xex)
            records.append((start, xex[offset + 4 : offset + 4 + end - start]))
            offset += 4 + end - start
        assert offset == len(xex) and len(records) == 2
        assert records[0][0] == report["load_start"]
        assert records[1] == (0x2E0, report["runad"].to_bytes(2, "little"))
        assert records[0][0] + len(records[0][1]) == report["load_end_exclusive"] <= 0xC000

        return records

    def _prepareMemory(self, report, records, stored):
        allowed = {
            address
            for region in stored.values()
            for address in range(region["start"], region["start"] + region["size"])
        }
        allowed.update(range(0x100, 0x200))  # CPU stack.
        allowed.update(range(0x80, 0x88))  # Bundled loader's ZX02 scratch.
        allowed.update(range(report["decoder_start"], report["decoder_start"] + 256))
        allowed.update((0xD400, 0xD40E, 0xD20E, 0xD301, 0xD303))
        memory = BootstrapMemory(report["load_start"] + report["header_bytes"], report["load_end_exclusive"], allowed)
        memory[:] = bytes([0xA5]) * 65536  # Unloaded bytes must not accidentally help decoding.
        memory[0xD303] = 0x3C
        memory[0xD400] = 0x22
        memory[0xD40E] = 0x40
        for address, data in records:
            memory[address : address + len(data)] = data
        return memory

    def _execute(self, memory, report):
        memory.active = True
        from py65.devices.mpu6502 import MPU

        cpu = MPU(memory=memory)
        cpu.p = 0x69
        cpu.pc = report["runad"]
        instructions = 0
        while cpu.pc != report["program_start"]:
            cpu.step()
            instructions += 1
            assert cpu.processorCycles < 12000000, ("startup failed to reach Swift8", hex(cpu.pc))
        memory.active = False
        return cpu, instructions

    def _verifyExpanded(self, memory, cpu, image, stored):
        assert memory.cursor == memory.end, "packed input not fully consumed"
        assert cpu.p & 12 == 4, "interrupts must be disabled and decimal mode clear"
        assert memory.port == 0xFE and memory.direction == 255 and memory[0xD303] == 4
        assert memory[0xD400] == memory[0xD40E] == memory[0xD20E] == 0
        for name, region in stored.items():
            at, size = region["start"], region["size"]
            assert memory[at : at + size] == image[at : at + size], ("expanded RAM differs", name)

    def _storedRegions(self, layout, order):
        assert len(order) == len(set(order)), "duplicate stored regions"
        assert set(order) == self.STORED_SEGMENTS, ("stored region coverage", order)
        assert all(name in layout and layout[name]["size"] > 0 for name in order), "missing linked region"
        return {name: layout[name] for name in order}
