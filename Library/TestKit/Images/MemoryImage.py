"""MemoryImage.py
LadyBug test kit

Linked memory contents, symbols and layout for native tests and emulator snapshots.

Ownership: Checked memory access, captured ranges and Swift8 split-word encoding.
Dependencies: TestKit artifacts and symbols; no emulator process or CPU.
"""

from Library.TestKit.Images.SymbolTable import SymbolTable


class MemoryImage:
    """Borrow bytes; writes change this image, never a running emulator.

    Words use Swift8's __lo/__hi planes. Pointers use contiguous little-endian bytes.
    Captured ranges are exclusive-end intervals; omitted ranges mean the full image.
    Scalar values accept integers or exported symbol names; byte blocks stay literal.
    """

    def __init__(self, data, symbols, layout=None, *, capturedRanges=None):
        self.data = data
        self.symbols = symbols if isinstance(symbols, SymbolTable) else SymbolTable(symbols or {})
        self._layout = {} if layout is None else layout
        self._capturedRanges = ((0, len(data)),) if capturedRanges is None else tuple(capturedRanges)
        if any(not 0 <= start <= end <= len(data) for start, end in self._capturedRanges):
            raise ValueError("Captured ranges must fit the memory image")

    @classmethod
    def load(cls, path):
        from Library.TestKit.Images.Artifacts import Artifacts

        return cls.fromArtifacts(Artifacts.load(path))

    @classmethod
    def fromArtifacts(cls, artifacts):
        # Factory images own local symbol overrides as well as their writable bytes.
        return cls(bytearray(artifacts.readProgram()), SymbolTable(artifacts.symbols), artifacts.layout)

    def symbol(self, name):
        return self.symbols[name]

    def segmentSize(self, name):
        """Return a linked segment's byte count without exposing the metadata format."""
        return self._layout[name]["size"]

    def address(self, location, *, offset=0):
        if not isinstance(offset, int) or offset < 0:
            raise ValueError("Address offset must be a nonnegative byte count")
        return self.symbols.resolve(location) + offset

    def bounds(self, startSymbol, endSymbol):
        start, end = self.address(startSymbol), self.address(endSymbol)
        if not 0 <= start < end <= len(self.data):
            raise ValueError(f"Invalid linked range: {startSymbol}..{endSymbol}")
        return start, end

    def readTable(self, name):
        start, end = self.bounds(name, name + "__END")
        return self.readBytes(start, end - start)

    def readByte(self, location):
        return self.data[self._range(location, 1)]

    def writeByte(self, location, value):
        value = self._value(value, 0xFF)
        self.data[self._range(location, 1)] = value

    def readArrayByte(self, location, *, index):
        return self.readByte(self.address(location, offset=index))

    def writeArrayByte(self, location, value, *, index):
        self.writeByte(self.address(location, offset=index), value)

    def readWord(self, name):
        return self.readArrayWord(name, index=0)

    def writeWord(self, name, value):
        self.writeArrayWord(name, value, index=0)

    def readArrayWord(self, name, *, index):
        return self.readWords(name, 1, index=index)[0]

    def writeArrayWord(self, name, value, *, index):
        self.writeWords(name, (value,), index=index)

    def readWords(self, name, count, *, index=0):
        low = self.readBytes(name + "__lo", count, index=index)
        high = self.readBytes(name + "__hi", count, index=index)
        return tuple(a | b << 8 for a, b in zip(low, high))

    def writeWords(self, name, values, *, index=0):
        """Validate all values and both planes before changing either plane."""
        values = tuple(self._value(value, 0xFFFF) for value in values)
        low = self._range(name + "__lo", len(values), index=index)
        high = self._range(name + "__hi", len(values), index=index)
        self.data[low : low + len(values)] = bytes(value & 0xFF for value in values)
        self.data[high : high + len(values)] = bytes(value >> 8 for value in values)

    def readPointer(self, location):
        low, high = self.readBytes(location, 2)
        return low | high << 8

    def writePointer(self, location, value):
        value = self._value(value, 0xFFFF)
        self.writeBytes(location, (value & 0xFF, value >> 8))

    def readBytes(self, location, count, *, index=0):
        start = self._range(location, count, index=index)
        return bytes(self.data[start : start + count])

    def captureMemory(self, regions):
        """Copy explicit contiguous byte ranges, keyed by their labels or addresses.

        Sizes are byte counts; split words require separate low/high-plane ranges.
        """
        return {location: self.readBytes(location, size) for location, size in regions.items()}

    def writeBytes(self, location, values, *, index=0):
        if isinstance(values, int):
            raise ValueError("Byte block requires byte values; use writeByte for a scalar")
        values = bytes(values)
        start = self._range(location, len(values), index=index)
        self.data[start : start + len(values)] = values

    def _range(self, location, count, *, index=0):
        start = self.address(location, offset=index)
        if not isinstance(count, int) or count < 0 or not 0 <= start <= start + count <= len(self.data):
            raise ValueError(f"Memory access outside image: {location}, index={index}, bytes={count}")
        if count and not any(a <= start and start + count <= b for a, b in self._capturedRanges):
            raise ValueError(f"Memory was not captured: {location}, index={index}, bytes={count}")
        return start

    def _value(self, value, maximum):
        value = self.symbols[value] if isinstance(value, str) else value
        if not isinstance(value, int) or not 0 <= value <= maximum:
            raise ValueError(f"Value must fit {8 if maximum == 0xFF else 16} bits: {value!r}")
        return value
