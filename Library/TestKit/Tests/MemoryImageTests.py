"""MemoryImageTests.py
LadyBug unit tests

Verify checked memory access and Swift8 split-byte word storage.

Ownership: Shared memory API regression tests.
Dependencies: unittest and Library.TestKit.Images.MemoryImage; no game artifacts or emulator.
"""

import unittest

from Library.TestKit import MemoryImage, SymbolTable


class MemoryImageTests(unittest.TestCase):
    def setUp(self):
        self.data = bytearray(128)
        self.memory = MemoryImage(
            self.data, SymbolTable({"byte": 4, "word__lo": 12, "word__hi": 40, "TABLE": 60, "TABLE__END": 64})
        )

    def testSegmentSizeUsesLinkedMetadata(self):
        memory = MemoryImage(self.data, {}, {"HEADER_CHARSET": {"start": 0x20, "size": 64}})
        assert memory.segmentSize("HEADER_CHARSET") == 64
        with self.assertRaises(KeyError):
            memory.segmentSize("missing")

    def testMemoryCaptureCopiesExplicitNamedAndAddressedRegions(self):
        self.memory.writeBytes("TABLE", b"abcd")
        self.memory.writeWord("word", 0xABCD)
        regions = {"TABLE": 4, 12: 1, "word__hi": 1}
        before = self.memory.captureMemory(regions)
        assert before == {"TABLE": b"abcd", 12: b"\xcd", "word__hi": b"\xab"}
        self.memory.writeByte("TABLE", 0)
        assert before["TABLE"] == b"abcd"
        assert self.memory.captureMemory(regions) != before
        assert self.memory.captureMemory({}) == {}
        with self.assertRaises(KeyError):
            self.memory.captureMemory({"missing": 1})
        with self.assertRaises(ValueError):
            self.memory.captureMemory({127: 2})

    def testByteBlocksRejectScalarsWithoutChangingMemory(self):
        before = bytes(self.data)
        for value in (0, 1, 4, -1, True, 1 << 100):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "use writeByte"):
                self.memory.writeBytes(0, value)
            assert bytes(self.data) == before

    def testScalarAndArrayByteAccessHaveDistinctSignatures(self):
        self.memory.writeArrayByte("TABLE", 0xEF, index=2)
        assert self.memory.readArrayByte("TABLE", index=2) == 239
        assert self.memory.readByte(62) == 239
        self.memory.writeByte(4, 123)
        assert self.memory.readByte("byte") == 123
        before = bytes(self.data)
        for operation in (
            lambda: self.memory.writeByte("byte", 1, 2),
            lambda: self.memory.writeByte("byte", 1, index=2),
            lambda: self.memory.readByte("byte", 2),
            lambda: self.memory.writeArrayByte("TABLE", 1),
            lambda: self.memory.writeArrayByte("TABLE", 1, 2),
            lambda: self.memory.readArrayWord("word", 2),
            lambda: self.memory.writeWord("word", 1, index=2),
        ):
            with self.subTest(operation=operation):
                with self.assertRaises(TypeError):
                    operation()
                assert bytes(self.data) == before

    def testSymbolicValuesUseTheSameByteWordAndPointerEncodings(self):
        memory = self.memory
        memory.symbols.update({"BYTE": 0x7F, "WORD": 0xABCD})
        memory.writeByte("byte", "BYTE")
        memory.writeArrayByte("TABLE", "BYTE", index=1)
        memory.writeWord("word", "WORD")
        memory.writeArrayWord("word", "BYTE", index=1)
        memory.writeWords("word", ("BYTE", "WORD"), index=2)
        memory.writePointer(80, "WORD")
        assert memory.readByte("byte") == memory.readArrayByte("TABLE", index=1) == 0x7F
        assert memory.readWords("word", 4) == (0xABCD, 0x7F, 0x7F, 0xABCD)
        assert self.data[80:82] == b"\xcd\xab"

    def testInvalidSymbolicWritesPreserveMemory(self):
        memory = self.memory
        memory.symbols.update({"TOO_WIDE": 0x10000, "WORD": 0xABCD, "NOT_INTEGER": None})
        before = bytes(self.data)
        for operation, error in (
            (lambda: memory.writeByte("byte", "WORD"), ValueError),
            (lambda: memory.writeWord("word", "TOO_WIDE"), ValueError),
            (lambda: memory.writeByte("byte", "NOT_INTEGER"), ValueError),
            (lambda: memory.writeByte("byte", "MISSING"), KeyError),
            (lambda: memory.writeWords("word", (123, "MISSING")), KeyError),
            (lambda: memory.writePointer(80, "MISSING"), KeyError),
        ):
            with self.subTest(operation=operation), self.assertRaises(error):
                operation()
            assert bytes(self.data) == before

    def testPointersUseContiguousBytesInsteadOfSplitWordPlanes(self):
        self.memory.symbols["pointer"] = 80
        self.memory.writePointer("pointer", 0xABCD)
        assert self.data[80:82] == b"\xcd\xab"
        assert self.memory.readPointer(80) == 43981
        assert self.memory.readWord("word") == 0
        before = bytes(self.data)
        with self.assertRaises(ValueError):
            self.memory.writePointer(127, 0x1234)
        assert bytes(self.data) == before

    def testUncapturedRangesRejectReadsAndWrites(self):
        memory = MemoryImage(self.data, self.memory.symbols, capturedRanges=((0, 16), (32, 64)))
        memory.writeByte("byte", 42)
        assert memory.readByte("byte") == 42
        assert memory.readWord("word") == 0
        memory.symbols.update({"GAPPED": 12, "GAPPED__END": 40})
        before = bytes(self.data)
        for operation in (
            lambda: memory.readByte(16),
            lambda: memory.readBytes(15, 2),
            lambda: memory.readArrayWord("word", index=4),
            lambda: memory.writeByte(16, 1),
            lambda: memory.writeArrayWord("word", 455, index=4),
            lambda: memory.writeBytes(63, b"ab"),
            lambda: memory.readTable("GAPPED"),
            lambda: memory.captureMemory({"byte": 1, 16: 1}),
        ):
            with self.subTest(operation=operation):
                with self.assertRaisesRegex(ValueError, "not captured"):
                    operation()
                assert bytes(self.data) == before

    def testWordArraysUseSplitBytePlanes(self):
        self.memory.writeArrayWord("word", 455, index=2)
        assert (self.data[14], self.data[42]) == (199, 1)
        assert self.memory.readArrayWord("word", index=2) == 455

    def testBulkWordsUseSplitPlanesAndIndex(self):
        self.memory.writeWords("word", (0, 455, 0xFFFF), index=2)
        assert self.memory.readWords("word", 3, index=2) == (0, 455, 65535)
        assert self.data[14:17] == bytes((0, 199, 255))
        assert self.data[42:45] == bytes((0, 1, 255))

    def testBulkWordWritesValidateAllValuesAndBothPlanes(self):
        for values in ((123, 0x10000), (123, -1), (123, None)):
            with self.subTest(values=values):
                before = bytes(self.data)
                with self.assertRaises(ValueError):
                    self.memory.writeWords("word", values)
                assert bytes(self.data) == before
        self.memory.symbols["word__hi"] = 127
        before = bytes(self.data)
        with self.assertRaises(ValueError):
            self.memory.writeWords("word", (123, 455))
        assert bytes(self.data) == before

    def testBulkWordBoundsAndEmptyArrays(self):
        self.memory.writeWords("word", ())
        assert self.memory.readWords("word", 0) == ()
        with self.assertRaises(ValueError):
            self.memory.readWords("word", -1)
        with self.assertRaises(ValueError):
            self.memory.readWords("word", 100)

    def testByteAndBlockWritesUpdateBorrowedMemory(self):
        self.memory.writeByte("byte", 123)
        self.memory.writeBytes("TABLE", b"abcd")
        assert self.data[4] == 123
        assert self.memory.readByte("byte") == 123
        assert self.memory.readTable("TABLE") == b"abcd"
        assert self.memory.readBytes("TABLE", 2, index=1) == b"bc"
        assert self.memory.address("TABLE", offset=1) == 61
        assert self.memory.symbol("TABLE") == 60

    def testInvalidWritesPreserveMemory(self):
        operations = (
            lambda: self.memory.writeByte("byte", 256),
            lambda: self.memory.writeWord("word", 65536),
            lambda: self.memory.writeBytes("TABLE", bytes(100)),
            lambda: self.memory.writeArrayByte("byte", 1, index=-1),
        )
        for operation in operations:
            with self.subTest(operation=operation):
                before = bytes(self.data)
                with self.assertRaises(ValueError):
                    operation()
                assert bytes(self.data) == before

    def testWordWriteChecksBothPlanesBeforeMutating(self):
        self.memory.symbols["word__hi"] = 128
        before = bytes(self.data)
        with self.assertRaises(ValueError):
            self.memory.writeWord("word", 455)
        assert bytes(self.data) == before

    def testInvalidReadsAndTableBoundsAreRejected(self):
        with self.assertRaises(ValueError):
            self.memory.readBytes("TABLE", 100)
        for start, end in ((3, 3), (9, 130), (-1, 4)):
            with self.subTest(start=start, end=end):
                memory = MemoryImage(self.data, SymbolTable({"T": start, "T__END": end}))
                with self.assertRaises(ValueError):
                    memory.readTable("T")
