"""Zx02Tests.py
LadyBug build tests

Verify native tool contracts, format vectors and bounded ZX02 stream edges.

Ownership: Codec invocation and conformance; no game symbols or artifacts.
Dependencies: unittest; integration cases also require zx02 and dzx02.
"""

import os
from hashlib import sha256
from unittest.mock import patch

from Library.BuildKit.Toolchain import ZX02
from Library.TestKit import IntegrationTestCase, TestCase


class Zx02Tests(TestCase):
    def testExecutableOverrideIsResolvedThroughPathLookup(self):
        with patch.dict(os.environ, {"ZX02": "/tools/custom"}), patch.object(
            ZX02.Commands, "require_executable", return_value="/tools/custom"
        ) as lookup:
            assert ZX02.find_executable("zx02") == "/tools/custom"
        lookup.assert_called_once_with("/tools/custom")

    def testMissingDecoderExplainsRequiredExecutable(self):
        with patch.object(ZX02.Commands.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "Required tool not found: dzx02"):
                ZX02.find_executable("dzx02")

    def testShortInputsNeverInvokeTheCompressor(self):
        directory = self.temporaryDirectory()
        source = directory / "raw"
        output = directory / "packed"
        for data in (b"", b"A"):
            source.write_bytes(data)
            with self.subTest(size=len(data)), patch.object(ZX02.Commands, "run") as run:
                with self.assertRaisesRegex(ValueError, "at least two"):
                    ZX02.compress(source, output)
                run.assert_not_called()

    def testSourceCannotBeOverwrittenByCompression(self):
        source = self.temporaryDirectory() / "raw"
        source.write_bytes(b"AB")
        with self.assertRaisesRegex(ValueError, "must differ"):
            ZX02.compress(source, source)
        assert source.read_bytes() == b"AB"


class Zx02IntegrationTests(IntegrationTestCase):
    def testLiteralFormatVector(self):
        # Elias(2), two literals, new-offset flag, Elias(256) end marker.
        with patch.object(ZX02, "find_executable", wraps=ZX02.find_executable) as lookup:
            assert self._compress(b"AB") == bytes.fromhex("9a 41 42 aa a0")
        assert lookup.call_count == 2

    def testLiteralAndOverlappingMatchPageBoundaries(self):
        for size in (255, 256, 257):
            for pattern in (bytes(range(256)), b"A", b"ABCD"):
                with self.subTest(size=size, patternLength=len(pattern)):
                    source = (pattern * (size // len(pattern) + 1))[:size]
                    packed = self._compress(source)
                    assert packed

    def testLiteralResumptionAndTieBreakingMatchReference(self):
        # Frozen default-format outputs from the original optimal parser.
        cases = (
            (b"ABABCCABABABCCABAB", "425a7b05f38ddc9fd33facabba27e4f665e5657c09e3548680f2a991d968907a"),
            (b"AAAAABAAAAACAAAAABAAAAAC", "995f6e41909a545711514e148bc97b555b333df1177b5d614e5cc0fec7c7e526"),
            (bytes(range(256)) * 2 + b"ABABAB", "86b7646577f94fb91e86ed770f34c0b47796fd1f66ddd1c152f0b70107ab4899"),
            (b"ABCD" * 80 + b"XY" + b"ABCD" * 80, "8553f3308e370f9c81d8a57d28447c2cf666dc4c1f7a214d25118e444b64856f"),
        )
        for data, digest in cases:
            with self.subTest(length=len(data), prefix=data[:8]):
                assert sha256(self._compress(data)).hexdigest() == digest

    def _compress(self, data):
        directory = self.temporaryDirectory()
        source = directory / "input.bin"
        destination = directory / "output.zx02"
        source.write_bytes(data)
        packed, _ = ZX02.compress(source, destination)
        assert destination.read_bytes() == packed
        return packed
