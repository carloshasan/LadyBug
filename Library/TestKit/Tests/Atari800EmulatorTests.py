"""Atari800EmulatorTests.py
LadyBug unit tests

Verify monitor writes and failure diagnostics without launching Atari800.

Ownership: Shared emulator transport regression tests.
Dependencies: unittest, mocks and the POSIX monitor module.
"""

import errno
import io
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from Library.TestKit import Atari800Emulator, SymbolTable, TestCase


class Atari800EmulatorTests(TestCase):
    def setUp(self):
        self.monitor = Atari800Emulator.__new__(Atari800Emulator)
        self.monitor.symbols = SymbolTable({"VALUE": 0xABCD})
        self.monitor.layout = {"CODE": {"start": 0x200, "size": 8}}
        self.monitor.transcript = "last monitor output"
        self.monitor.master = 42

    def testNumericAndNamedWritesUseTheSameCommand(self):
        for address in (0xABCD, "VALUE"):
            with self.subTest(address=address):
                with patch.object(self.monitor, "_command", return_value="ok") as command:
                    assert self.monitor.writeByte(address, 239) == "ok"
                    command.assert_called_once_with("c abcd ef")

    def testArtifactFactoryBindsSymbolsAndOutputPaths(self):
        symbols = SymbolTable({"VALUE": 0xABCD})
        artifacts = SimpleNamespace(
            symbols=symbols,
            layout=self.monitor.layout,
            xexPath=lambda: Path("/build/candidate.xex"),
            outputDirectory=lambda *names: Path("/build/tests").joinpath(*names),
        )
        with patch("Library.TestKit.Emulation.Atari800Emulator.shutil.which", return_value="/test/atari800"):
            emulator = Atari800Emulator.fromArtifacts(artifacts, "pal", outputName="cadence_pal", turbo=True)
        assert emulator.symbols is symbols
        assert emulator.layout is artifacts.layout
        assert emulator.image == artifacts.xexPath()
        assert emulator.directory == Path("/build/tests/cadence_pal")
        assert emulator.log == emulator.directory / "monitor.log"
        assert emulator.turbo

    def testSessionsWithTheSameNameRemainIsolatedByRun(self):
        artifacts = SimpleNamespace(
            symbols=self.monitor.symbols,
            layout=self.monitor.layout,
            xexPath=lambda: Path("/build/candidate.xex"),
            outputDirectory=lambda *names: Path("/build/tests").joinpath(*names),
        )
        with patch("Library.TestKit.Emulation.Atari800Emulator.shutil.which", return_value="/test/atari800"):
            first = Atari800Emulator.fromArtifacts(artifacts, "ntsc", outputName="boot", runName="first")
            second = Atari800Emulator.fromArtifacts(artifacts, "ntsc", outputName="boot", runName="second")
        assert first.log == Path("/build/tests/first/boot/monitor.log")
        assert second.log == Path("/build/tests/second/boot/monitor.log")
        assert first.log != second.log

    def testSingleSessionUsesCaseFolderAndNamedSessionsStaySeparate(self):
        artifacts = SimpleNamespace(
            symbols=self.monitor.symbols,
            layout=self.monitor.layout,
            xexPath=lambda: Path("/build/candidate.xex"),
            outputDirectory=lambda *names: Path("/build/tests").joinpath(*names),
        )
        with patch("Library.TestKit.Emulation.Atari800Emulator.shutil.which", return_value="/test/atari800"):
            for runName in (None, "smoke"):
                settings = dict(runName=runName, caseName="Example.testBoot")
                single = Atari800Emulator.fromArtifacts(artifacts, "ntsc", **settings)
                first = Atari800Emulator.fromArtifacts(artifacts, "ntsc", outputName="first", **settings)
                second = Atari800Emulator.fromArtifacts(artifacts, "pal", outputName="second", **settings)
                root = Path("/build/tests") / runName if runName is not None else Path("/build/tests")
                assert single.log == root / "Example.testBoot/monitor.log"
                assert first.log == single.directory / "first/monitor.log"
                assert second.log == single.directory / "second/monitor.log"
                assert first.log != second.log

    def testNamedWriteRequiresSymbolsAndPreservesMissingSymbolDiagnostics(self):
        with patch.object(self.monitor, "_command") as command:
            with self.assertRaisesRegex(KeyError, "Unknown linked symbol"):
                self.monitor.writeByte("MISSING", 1)
            self.monitor.symbols = SymbolTable()
            with self.assertRaisesRegex(KeyError, "Unknown linked symbol"):
                self.monitor.writeByte("VALUE", 1)
            command.assert_not_called()

    def testInvalidWritesDoNotSendCommands(self):
        with patch.object(self.monitor, "_command") as command:
            for address, value in ((-1, 0), (0x10000, 0), (0, 256)):
                with self.subTest(address=address, value=value):
                    with self.assertRaises(ValueError):
                        self.monitor.writeByte(address, value)
            command.assert_not_called()

    def testClosedTerminalReportsTheLastOutput(self):
        for result in (b"", OSError(errno.EIO, "terminal closed")):
            with self.subTest(result=result):
                with patch("Library.TestKit.Emulation.Atari800Emulator.select.select", return_value=([42], [], [])):
                    with patch("Library.TestKit.Emulation.Atari800Emulator.os.read") as read:
                        if isinstance(result, OSError):
                            read.side_effect = result
                        else:
                            read.return_value = result
                        with self.assertRaisesRegex(RuntimeError, "closed: last monitor output"):
                            self.monitor._readAvailable()

    def testUnrelatedTerminalErrorsArePreserved(self):
        with patch("Library.TestKit.Emulation.Atari800Emulator.select.select", return_value=([42], [], [])):
            with patch(
                "Library.TestKit.Emulation.Atari800Emulator.os.read", side_effect=OSError(errno.EBADF, "bad fd")
            ):
                with self.assertRaises(OSError) as error:
                    self.monitor._readAvailable()
                assert error.exception.errno == errno.EBADF

    def testVersionProbeHasATimeoutAndReportsFailure(self):
        self.monitor.directory = self.temporaryDirectory()
        self.monitor.standard = "ntsc"
        self.monitor.emulator = "/test/atari800"
        with patch(
            "Library.TestKit.Emulation.Atari800Emulator.subprocess.run",
            side_effect=subprocess.TimeoutExpired("atari800", 10),
        ) as run:
            with self.assertRaisesRegex(RuntimeError, "version probe timed out"):
                self.monitor.__enter__()
            assert run.call_args.kwargs["timeout"] == 10

    def testBreakpointAndResumeHideMonitorCommands(self):
        with patch.object(self.monitor, "_command", return_value="stopped PC=0200") as command:
            self.monitor.stopAt("VALUE")
            command.assert_called_with("bpc abcd")
            assert self.monitor.resume() == 512
            command.assert_called_with("cont")
        with patch.object(self.monitor, "_command", return_value="not stopped"):
            with self.assertRaisesRegex(RuntimeError, "did not stop"):
                self.monitor.resume()

    def testSnapshotProvidesTypedMemoryAndExcludesHardwareIo(self):
        self.monitor.directory = self.temporaryDirectory()

        with patch.object(self.monitor, "_command", side_effect=self._writeDump) as commands:
            snapshot = self.monitor.snapshot()
        assert snapshot.readByte("VALUE") == 90
        assert snapshot.segmentSize("CODE") == 8
        assert snapshot.data[53248:55296] == bytes(2048)
        assert len(snapshot.data) == 65536
        assert commands.call_count == 2

    def testSnapshotCommandsDoNotContainLongOutputPaths(self):
        self.monitor.directory = self.temporaryDirectory() / ("evidence-" * 20)
        self.monitor.directory.mkdir()
        with patch.object(self.monitor, "_command", side_effect=self._writeDump) as commands:
            self.monitor.snapshot(name="frame0")
        assert [call.args[0] for call in commands.call_args_list] == [
            "write 0 cfff frame0-0000.bin",
            "write d800 ffff frame0-d800.bin",
        ]

    def testSnapshotRejectsStaleFilesWhenMonitorDoesNotWrite(self):
        self.monitor.directory = self.temporaryDirectory()
        for start in (0, 0xD800):
            with self.subTest(start=start):
                target = self.monitor.directory / f"memory-{start:04x}.bin"
                target.write_bytes(bytes(0xD000 if start == 0 else 0x2800))

                def command(text):
                    if int(text.split()[1], 16) != start:
                        self._writeDump(text)

                with patch.object(self.monitor, "_command", side_effect=command):
                    with self.assertRaises(FileNotFoundError):
                        self.monitor.snapshot()
                assert not target.exists()

    def testSnapshotRejectsTruncatedBackendOutput(self):
        self.monitor.directory = self.temporaryDirectory()

        def command(text):
            (self.monitor.directory / text.split()[-1]).write_bytes(b"short")

        with patch.object(self.monitor, "_command", side_effect=command):
            with self.assertRaisesRegex(RuntimeError, "unexpected length"):
                self.monitor.snapshot(end=0x100)

    def testPartialSnapshotRejectsUncapturedAddresses(self):
        self.monitor.directory = self.temporaryDirectory()

        with patch.object(self.monitor, "_command", side_effect=self._writeDump):
            snapshot = self.monitor.snapshot(end=0x100)
        assert snapshot.readByte(256) == 90
        for location in (0x101, "VALUE", 0xD014):
            with self.subTest(location=location):
                with self.assertRaisesRegex(ValueError, "not captured"):
                    snapshot.readByte(location)

    def testFullSnapshotRejectsExcludedIoRegisters(self):
        self.monitor.directory = self.temporaryDirectory()

        with patch.object(self.monitor, "_command", side_effect=self._writeDump):
            snapshot = self.monitor.snapshot()
        for location in (0xD000, 0xD014, 0xD7FF):
            with self.subTest(location=location):
                with self.assertRaisesRegex(ValueError, "not captured"):
                    snapshot.readByte(location)
        assert snapshot.readByte(53247) == 90
        assert snapshot.readByte(55296) == 90

    def _writeDump(self, command):
        _, start, end, filename = command.split()
        length = int(end, 16) - int(start, 16) + 1
        (self.monitor.directory / filename).write_bytes(bytes([0x5A]) * length)

    def testCleanupPreservesOriginalFailureAndReportsSecondaryErrors(self):
        self.monitor.log = Mock()
        self.monitor.log.write_text.side_effect = OSError("cannot save log")
        self.monitor.process = Mock()
        self.monitor.process.poll.return_value = 0
        self.monitor.process.wait.side_effect = OSError("cannot reap process")
        primary = AssertionError("game invariant failed")

        with patch("sys.stderr", new=io.StringIO()) as errors:
            with patch("Library.TestKit.Emulation.Atari800Emulator.os.close") as close:
                assert self.monitor.__exit__(AssertionError, primary, None) is None
        self.monitor.process.wait.assert_called_once_with(timeout=3)
        close.assert_called_once_with(42)
        assert "cannot save log" in errors.getvalue()
        assert "cannot reap process" in errors.getvalue()

    def testCleanupFailureWithoutOriginalFailureIsRaisedAfterClosing(self):
        self.monitor.log = Mock()
        self.monitor.log.write_text.side_effect = OSError("cannot save log")
        self.monitor.process = Mock()
        self.monitor.process.poll.return_value = 0
        with patch("Library.TestKit.Emulation.Atari800Emulator.os.close") as close:
            with self.assertRaisesRegex(OSError, "cannot save log"):
                self.monitor.__exit__(None, None, None)
        self.monitor.process.wait.assert_called_once_with(timeout=3)
        close.assert_called_once_with(42)
