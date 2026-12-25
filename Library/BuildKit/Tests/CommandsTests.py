"""CommandsTests.py
LadyBug build tests

Verify lossless binary tool output and diagnostics without launching a process.

Ownership: Shared process-runner binary/text boundary.
Dependencies: unittest mocks and temporary log files.
"""

import subprocess
from pathlib import Path
from unittest.mock import patch

from Library.BuildKit.Toolchain import Commands
from Library.TestKit import TestCase


class CommandsTests(TestCase):
    def testBinaryOutputIsNotDecodedAndLogsPreserveBytes(self):
        result = subprocess.CompletedProcess(["decoder"], 0, bytes(range(256)), b"")
        log = self.temporaryDirectory() / "binary.log"
        with patch.object(Commands.subprocess, "run", return_value=result) as run:
            assert Commands.run(["decoder"], binary=True, log=log).stdout == bytes(range(256))
        assert run.call_args.kwargs["text"] is False
        assert log.read_bytes() == bytes(range(256))

    def testBinaryFailureProducesReadableDiagnostics(self):
        result = subprocess.CompletedProcess(["decoder"], 1, b"\xff", b"invalid stream")
        with patch.object(Commands.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(Commands.CommandError, "invalid stream"):
                Commands.run(["decoder"], binary=True)

    def testBinaryOutputCannotBeStreamedAsText(self):
        with self.assertRaisesRegex(ValueError, "cannot be streamed"):
            Commands.run(["decoder"], binary=True, stream=True)

    def testExecutableLookupUsesTheSuppliedEnvironment(self):
        with patch.object(Commands.shutil, "which", return_value="/tools/compiler") as lookup:
            assert Commands.require_executable("compiler", {"PATH": "/tools"}) == "/tools/compiler"
        lookup.assert_called_once_with("compiler", path="/tools")

    def testToolMetadataUsesEffectiveSettingsWithoutChangingThem(self):
        variables = {"PATH": "/tools", "INCLUDES": "/includes", "UNRELATED": "ignored"}
        with patch.object(Commands.shutil, "which", return_value="/tools/compiler") as lookup:
            metadata = Commands.metadata("compiler", environment=("INCLUDES",), variables=variables)
        lookup.assert_called_once_with("compiler", path="/tools")
        assert metadata.inputs == (Path("/tools/compiler"),)
        assert dict(metadata.environment) == {"PATH": "/tools", "INCLUDES": "/includes"}
        assert variables == {"PATH": "/tools", "INCLUDES": "/includes", "UNRELATED": "ignored"}

    def testMissingExecutableExplainsHowToFixIt(self):
        with patch.object(Commands.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "tool not found: compiler; install it on PATH"):
                Commands.require_executable("compiler")
