"""AltirraEmulatorTests.py
LadyBug unit tests

Verify shared adapter selection and AltirraBridge stop/capture contracts.

Ownership: Backend protocol regression tests without emulator processes.
Dependencies: unittest, mocks and TestKit symbols.
"""

import base64
import io
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from Library.TestKit import AltirraEmulator, Atari800Emulator, Emulator, SymbolTable


class AltirraEmulatorTests(unittest.TestCase):
    def setUp(self):
        self.emulator = AltirraEmulator.__new__(AltirraEmulator)
        self.emulator.symbols = SymbolTable({"ENTRY": 0x2345})
        self.emulator.layout = {}
        self.emulator.transcript = ""

    def testSelectionAndArtifactBindingUseTheChosenAdapter(self):
        assert Emulator.backend("atari800") is Atari800Emulator
        assert Emulator.backend("altirra") is AltirraEmulator
        with self.assertRaises(ValueError):
            Emulator.backend("unknown")
        with patch("Library.TestKit.Emulation.AltirraEmulator.shutil.which", return_value="/test/altirra"):
            emulator = AltirraEmulator(Path("/output"), "pal", Path("game.xex"), Path("log"))
        assert emulator.emulator == "/test/altirra"
        assert emulator.standard == "pal"
        assert isinstance(emulator.symbols, SymbolTable)

    def testBothAdaptersRejectInvalidAddressesBeforeSendingCommands(self):
        for backend in (Atari800Emulator, AltirraEmulator):
            emulator = backend.__new__(backend)
            emulator.symbols = SymbolTable({"INVALID": 0x10000})
            emulator._command = Mock()
            for address in (-1, 0x10000, 1.5, True, "INVALID"):
                with self.subTest(backend=backend.__name__, address=address):
                    with self.assertRaises(ValueError):
                        emulator.stopAt(address)
                    with self.assertRaises(ValueError):
                        emulator.writeByte(address, 1)
            emulator._command.assert_not_called()

    def testResumeRequiresItsBreakpointAndWaitsForTheGate(self):
        emulator = self.emulator
        emulator._command = Mock()
        emulator.stopAt("ENTRY")
        emulator._command.assert_called_once_with("BP_SET 9029")
        for pc, expected in (("$2345", True), ("$9999", False)):
            with self.subTest(pc=pc):
                emulator._command = Mock(side_effect=[{"ok": True}, {"PC": pc}])
                if expected:
                    assert emulator.resume() == 0x2345
                else:
                    with self.assertRaisesRegex(RuntimeError, "missed breakpoint"):
                        emulator.resume()
                assert [c.args[0] for c in emulator._command.call_args_list] == ["CYCLES 100000000", "REGS"]
        emulator._breakpoint = None
        emulator._command = Mock()
        with self.assertRaises(ValueError):
            emulator.resume()
        emulator._command.assert_not_called()

    def testSnapshotsValidateFreshDataAndExcludeIo(self):
        def dump(command):
            _, start, length = command.split()
            return {"data": base64.b64encode(bytes([0x5A]) * int(length)).decode()}

        self.emulator._command = Mock(side_effect=dump)
        snapshot = self.emulator.snapshot()
        assert snapshot.readByte("ENTRY") == snapshot.readByte(0xFFFF) == 0x5A
        with self.assertRaisesRegex(ValueError, "not captured"):
            snapshot.readByte(0xD000)
        assert [c.args[0] for c in self.emulator._command.call_args_list] == ["MEMDUMP 0 53248", "MEMDUMP 55296 10240"]
        self.emulator._command = Mock(return_value={"data": ""})
        with self.assertRaisesRegex(RuntimeError, "unexpected length"):
            self.emulator.snapshot()

    def testWritesResolveSymbolsAndValidateBeforeSending(self):
        self.emulator._command = Mock()
        self.emulator.writeByte("ENTRY", 42)
        self.emulator._command.assert_called_once_with("POKE 9029 42")
        self.emulator._command.reset_mock()
        with self.assertRaises(ValueError):
            self.emulator.writeByte("ENTRY", 256)
        self.emulator._command.assert_not_called()

    def testBridgeFailuresDoNotExposeAuthenticationTokens(self):
        for response in (b'{"ok":false,"error":"bad token"}\n', b""):
            with self.subTest(response=response):
                self.emulator._stream = Mock()
                self.emulator._stream.readline.return_value = response
                with self.assertRaises(RuntimeError):
                    self.emulator._command("HELLO secret")
                assert "secret" not in self.emulator.transcript

    def testCleanupPreservesPrimaryFailureAndStillSavesEvidence(self):
        for primary in (None, AssertionError("native invariant failed")):
            with self.subTest(primary=primary), patch("sys.stderr", new=io.StringIO()) as errors:
                emulator = self.emulator
                emulator._stream, emulator._connection, emulator._launchLog = Mock(), Mock(), Mock()
                emulator._command = Mock(return_value={"ok": True})
                emulator.process = Mock()
                emulator.process.wait.side_effect = OSError("cannot reap process")
                emulator.log = Mock()
                if primary is None:
                    with self.assertRaisesRegex(OSError, "cannot reap process"):
                        emulator.__exit__(None, None, None)
                else:
                    assert emulator.__exit__(type(primary), primary, None) is None
                    assert "cannot reap process" in errors.getvalue()
                emulator.log.write_text.assert_called_once_with(emulator.transcript)
                for resource in (emulator._stream, emulator._connection, emulator._launchLog):
                    resource.close.assert_called_once_with()

    def testSharedSnapshotValidationRunsBeforeTransport(self):
        for backend in (AltirraEmulator, Atari800Emulator):
            emulator = backend.__new__(backend)
            emulator._readBytes = Mock(side_effect=AssertionError("transport called"))
            for settings in ({"end": -1}, {"end": 0x10000}, {"end": 0.5}, {"name": "../bad"}, {"name": 1}):
                with self.subTest(backend=backend, settings=settings), self.assertRaises(ValueError):
                    emulator.snapshot(**settings)
            emulator._readBytes.assert_not_called()

    def testSharedByteWriteValidationRunsBeforeTransport(self):
        for backend in (AltirraEmulator, Atari800Emulator):
            emulator = backend.__new__(backend)
            emulator.symbols = SymbolTable({"INVALID": 1.5})
            emulator._command = Mock(side_effect=AssertionError("transport called"))
            for address, value in (
                (0x200, 1.5),
                (0x200, "1"),
                (0x200, None),
                (0x200, True),
                (0x200, -1),
                (0x200, 256),
                (-1, 0),
                (0x10000, 0),
                (1.5, 0),
                (True, 0),
                ("INVALID", 0),
            ):
                with self.subTest(backend=backend, address=address, value=value), self.assertRaises(ValueError):
                    emulator.writeByte(address, value)
            emulator._command.assert_not_called()
