"""Emulator.py
LadyBug test kit

Shared emulator session inputs, symbolic addressing and backend selection.

Ownership: Artifact binding, snapshot composition and adapter selection.
Dependencies: TestKit symbols; no build-system configuration or game policy.
"""

from pathlib import Path

from Library.TestKit.Images.MemoryImage import MemoryImage
from Library.TestKit.Images.SymbolTable import SymbolTable
from Library.TestKit.Emulation.VideoStandard import VideoStandard


class Emulator:
    def __init__(self, directory, standard, image, log, emulator=None, turbo=False, symbols=None, layout=None):
        self.directory = directory
        self.standard = VideoStandard(standard)
        self.image = image
        self.log = log
        self.turbo = turbo
        self.symbols = symbols if isinstance(symbols, SymbolTable) else SymbolTable(symbols or {})
        self.layout = {} if layout is None else layout
        self.emulator = self.validateEnvironment(emulator)
        self.transcript = ""

    @staticmethod
    def backend(name):
        if name == "atari800":
            from Library.TestKit.Emulation.Atari800Emulator import Atari800Emulator

            return Atari800Emulator
        if name == "altirra":
            from Library.TestKit.Emulation.AltirraEmulator import AltirraEmulator

            return AltirraEmulator
        raise ValueError(f"Unknown emulator backend: {name}")

    @classmethod
    def fromArtifacts(
        cls, artifacts, standard, *, outputName=None, runName=None, caseName=None, emulator=None, turbo=False
    ):
        parts = tuple(name for name in (runName, caseName, outputName) if name is not None)
        directory = artifacts.outputDirectory(*parts)
        return cls(
            directory,
            standard,
            artifacts.xexPath(),
            directory / "monitor.log",
            emulator=emulator,
            turbo=turbo,
            symbols=artifacts.symbols,
            layout=artifacts.layout,
        )

    def snapshot(self, end=0xFFFF, name="memory"):
        if (
            type(end) is not int
            or not 0 <= end <= 0xFFFF
            or not isinstance(name, str)
            or not name
            or name in (".", "..")
            or Path(name).name != name
        ):
            raise ValueError("Invalid snapshot range or name")
        data = bytearray(65536)
        captured = []
        for start, limit in ((0, min(end, 0xCFFF)), (0xD800, end)):
            if start > limit:
                continue
            block = self._readBytes(start, limit - start + 1, name)
            if len(block) != limit - start + 1:
                raise RuntimeError("Emulator snapshot has an unexpected length")
            data[start : limit + 1] = block
            captured.append((start, limit + 1))
        return MemoryImage(data, self.symbols, self.layout, capturedRanges=captured)

    def _address(self, location):
        address = self.symbols.resolve(location)
        if type(address) is not int or not 0 <= address <= 0xFFFF:
            raise ValueError("Emulator address must fit 16 bits")
        return address

    def _byteWriteAddress(self, location, value):
        address = self._address(location)
        if type(value) is not int or not 0 <= value <= 0xFF:
            raise ValueError("Emulator byte value must fit 8 bits")
        return address

    def _readBytes(self, start, count, name):
        """Fetch one range through the owning backend's transport."""
        raise NotImplementedError
