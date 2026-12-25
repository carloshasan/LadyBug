"""LadyBugMachine.py
LadyBug test support

Lady Bug startup, scene inspection and synthetic Atari frame publication.

Ownership: Game-specific native fixtures and graphics inspection.
Dependencies: Generic Machine, linked game entries, scene artwork and Atari register fixtures.
"""

import json
from pathlib import Path

from Library.TestKit import Artifacts, Machine, VideoStandard


class LadyBugMachine(Machine):
    """Add Lady Bug policy to the shared CPU and memory testing APIs."""

    SCENES = Path(__file__).parents[3] / "Resources/LadyBug/Scenes"

    @classmethod
    def tileMapBytes(cls, name):
        document = json.loads((cls.SCENES / f"{name}TileMap.json").read_text())
        assert document["tileSet"] == f"{name}TileSet.png"
        return b"".join(map(bytes, document["tiles"]))

    @classmethod
    def load(cls, directory, standard: VideoStandard = VideoStandard.NTSC):
        standard = VideoStandard(standard)
        return cls.fromArtifacts(Artifacts.load(directory), standard=standard)

    @classmethod
    def fromArtifacts(cls, artifacts, standard: VideoStandard = VideoStandard.NTSC):
        standard = VideoStandard(standard)
        machine = super().fromArtifacts(artifacts)
        machine.data[0xD014] = 0 if standard == VideoStandard.PAL else 0x0F
        machine.data[0xD300] = 255
        machine.call("LadyBugApplication__initialize")
        return machine

    def interrupt(self, dli=False):
        self.data[0xD40B] = 124
        self.data[0xD40F] = 128 if dli else 0
        super().interrupt()

    def commitFrame(self):
        """Run VBI and the remaining DLIs, then check the frame is no longer pending."""
        self.data[0xD010] = 1
        self.data[0xD20F] = 255
        self.data[0xD01F] = 7
        self.interrupt()
        interrupts = self.readByte("PlayerGraphicsDriver__bandCount") - 1
        if self.readByte("overlay_active"):
            interrupts += self.readByte("overlay_last") - self.readByte("overlay_front")
        for _ in range(interrupts):
            self.interrupt(True)
        assert self.readByte("FrameDriver__ready") == 0

    def startPlay(self, level=1):
        """Start a fresh game and finish its normal 180-tick level card."""
        self.call("World__game__startGame", level=level)
        self.advanceGame(ticks=179)
        assert self.readByte("Game__mode") == self.symbol("Game__Mode__CARD")
        self.advanceGame(ticks=1)
        assert self.readByte("Game__mode") == self.symbol("Game__Mode__PLAY")

    def advanceGame(self, *, ticks, controls=0):
        """Run exactly this many Core ticks, without presentation or VBI service."""
        if type(ticks) is not int or ticks < 0:
            raise ValueError("Game ticks must be a nonnegative integer")
        for _ in range(ticks):
            self.call("World__game__step", controls=controls)

    def prepareBoard(self, *, ladybugCell, pickups, level=1):
        """Finish the real level card, then arrange explicit pickups and player cell."""
        self.startPlay(level)
        self.call("World__pickups__clear")
        for (cx, cy), pickup in pickups.items():
            self.call("World__pickups__put", cx=cx, cy=cy, pickup=pickup)
        self.placeLadybug(*ladybugCell)

    def placeLadybug(self, cx, cy):
        self.writeByte("World__ladybug__body__x", self.readArrayByte("Maze__CENTRE_X", index=cx))
        self.writeByte("World__ladybug__body__y", cy << self.symbol("Maze__CELL_H_SHIFT"))

    def poseInsect(self, slot, cx, cy):
        self.writeArrayByte("World__insects__state", "Insect__State__ACTIVE", index=slot)
        self.writeArrayByte("World__insects__body__x", self.readArrayByte("Maze__CENTRE_X", index=cx), index=slot)
        self.writeArrayByte("World__insects__body__y", cy << self.symbol("Maze__CELL_H_SHIFT"), index=slot)
        self.writeArrayByte("World__insects__body__dir", "Dir__UP", index=slot)
        self.writeArrayWord("World__insects__frozen", 0, index=slot)

    def readScore(self, *, high=False):
        field = "World__score__highDigits" if high else "World__score__digits"
        digits = self.readBytes(field, self.symbol("Score__DIGITS"))
        return 10 * sum(value * 10**index for index, value in enumerate(digits))

    def writeScore(self, points, *, high=False):
        if not 0 <= points <= 9_999_990 or points % 10:
            raise ValueError("Score must be a multiple of ten in 0...9,999,990")
        field = "World__score__highDigits" if high else "World__score__digits"
        self.writeBytes(field, (points // 10 ** (index + 1) % 10 for index in range(self.symbol("Score__DIGITS"))))

    @staticmethod
    def coreFields(directory, names):
        """Read this build's captured Core fields; never infer history from current sources."""
        artifacts = Artifacts.load(directory)
        # Legacy reports are accepted only when the new report is not declared.
        for report in ("field-sizes", "field-metadata", "core-fields"):
            if artifacts.hasReport(report):
                break
        try:
            result = artifacts.readReport(report)
        except FileNotFoundError as error:
            raise ValueError(f"Missing Core field metadata: {directory}; rebuild at the matching revision") from error
        bundle = artifacts.directory
        if not isinstance(result, dict) or not result:
            raise ValueError(f"Invalid Core field metadata: {bundle}")
        for name, size in result.items():
            if name not in names or type(size) is not int or size <= 0:
                raise ValueError(f"Invalid Core field: {name} ({bundle})")
        return result

    def rasterColors(self):
        """Return (bank, part, register, color) writes from active own-register rows."""
        from py65.disassembler import Disassembler

        memory = self.data
        disassembler = Disassembler(self.cpu)
        result = []
        for bank in range(2):
            for part in range(self.readByte("PlayerGraphicsDriver__bandCount")):
                entry = self.address(f"raster_own_entry_{bank}_{part}")
                position = memory[entry + 1] | memory[entry + 2] << 8
                loads = {}
                for _ in range(24):
                    opcode = memory[position]
                    size, _ = disassembler.instruction_at(position)
                    if opcode == 0x4C:
                        break
                    assert opcode in (0xA9, 0xA2, 0xA0, 0x8D, 0x8E, 0x8C, 0xEA), hex(opcode)
                    if opcode in (0xA9, 0xA2, 0xA0):
                        loads[opcode] = memory[position + 1]
                    if opcode in (0x8D, 0x8E, 0x8C):
                        address = memory[position + 1] | memory[position + 2] << 8
                        if 0xD012 <= address <= 0xD01A:
                            load = {0x8D: 0xA9, 0x8E: 0xA2, 0x8C: 0xA0}[opcode]
                            result.append((bank, part, address & 255, loads[load]))
                    position += size
                else:
                    raise AssertionError("Own-register row did not end")
        return result
