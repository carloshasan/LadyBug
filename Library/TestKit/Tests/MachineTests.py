"""MachineTests.py
LadyBug unit tests

Verify generic 6502 calls and Swift8 scalar argument bindings.

Ownership: Shared Machine execution regression tests.
Dependencies: unittest, py65 and shared memory/symbol APIs; no game image.
"""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from Library.TestKit import Machine, SymbolTable, TestCase
from Library.TestKit.Framework.Fixtures import makeArtifacts


class MachineTests(TestCase):

    requiresCpu = True

    def testPublicImportsDoNotRequireCpuOrTerminalDependencies(self):
        source = """import builtins
import inspect
import sys
original = builtins.__import__
def guarded(name, *args, **kwargs):
    if name == 'pty' or name == 'py65' or name.startswith('py65.'):
        raise ImportError('blocked optional dependency: ' + name)
    return original(name, *args, **kwargs)
builtins.__import__ = guarded
from Library.BuildKit import Project
from Library import TestKit
from Library.TestKit import *
assert all(inspect.isclass(getattr(TestKit, name)) for name in TestKit.__all__)
assert 'py65' not in sys.modules and 'pty' not in sys.modules
try:
    Machine.validateEnvironment()
except ValueError as error:
    assert 'CPU tests require py65' in str(error)
else:
    raise AssertionError('CPU dependency was not checked')
"""
        result = subprocess.run(
            [sys.executable, "-B", "-c", source],
            cwd=Path(__file__).resolve().parents[3],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr

    def setUp(self):
        data = bytearray(65536)
        data[0x200] = 0x60  # RTS: arguments remain observable without game code.
        symbols = SymbolTable(
            {"Foo__bar": 0x200, "Foo__bar__byte": 0x300, "Foo__bar__word__lo": 0x400, "Foo__bar__word__hi": 0x500}
        )
        self.machine = Machine(data, symbols)

    def testNamedArgumentsFollowStorageWidthNotValue(self):
        assert self.machine.call("Foo__bar", byte=123, word=455) == 6
        assert self.machine.readByte("Foo__bar__byte") == 123
        assert self.machine.readWord("Foo__bar__word") == 455
        self.machine.call("Foo__bar", word=1)
        assert self.machine.readWord("Foo__bar__word") == 1

    def testRunUntilStopsBeforeEntryWithoutMakingACallFrame(self):
        machine = self.machine
        machine.symbols["stop"] = 0x204
        machine.writeBytes(0x200, (0xA9, 42, 0xA2, 7, 0xE8))  # LDA #42; LDX #7; INX
        machine.cpu.pc = 0x200
        machine.cpu.sp = 0xAB
        machine.cpu.processorCycles = 100
        stack = machine.readBytes(0x100, 0x100)
        assert machine.runUntil("stop", maxCycles=5) == 4
        assert (machine.cpu.pc, machine.cpu.sp, machine.cpu.a, machine.cpu.x) == (0x204, 0xAB, 42, 7)
        assert machine.readBytes(0x100, 0x100) == stack
        before = machine.captureState()
        assert machine.runUntil(0x204, maxCycles=1) == 0
        assert machine.captureState() == before

    def testRunUntilRejectsInvalidInputsBeforeChangingState(self):
        before = self.machine.captureState()
        for entry, limit, error in (
            ("missing", 1, KeyError),
            (-1, 1, ValueError),
            (0x10000, 1, ValueError),
            (0x200, 0, ValueError),
            (0x200, -1, ValueError),
            (0x200, True, ValueError),
            (0x200, 1.5, ValueError),
        ):
            with self.subTest(entry=entry, limit=limit), self.assertRaises(error):
                self.machine.runUntil(entry, maxCycles=limit)
            assert self.machine.captureState() == before

    def testRunUntilFailsAtTheCycleBoundaryEvenWhenTheTargetIsReached(self):
        machine = self.machine
        machine.writeBytes(0x200, (0xEA, 0xEA))  # Two-cycle NOPs.
        machine.cpu.pc = 0x200
        with self.assertRaisesRegex(TimeoutError, "cycle limit.*PC=\\$0201"):
            machine.runUntil(0x201, maxCycles=2)
        assert machine.cpu.pc == 0x201

    def testNmiCycleBudgetIncludesEntryCycles(self):
        machine = self.machine
        machine.writePointer(0xFFFA, 0x300)
        machine.writeByte(0x300, 0x40)  # RTI: six cycles, in addition to seven for NMI entry.
        machine.cpu.processorCycles = 123
        step = machine.cpu.step

        def reachBoundary():
            step()
            machine.cpu.processorCycles += 100000 - 13

        with patch.object(machine.cpu, "step", side_effect=reachBoundary):
            with self.assertRaisesRegex(TimeoutError, "NMI exceeded"):
                machine.interrupt()
        assert machine.cpu.processorCycles == 123 + 100000

    def testNmiStillRejectsAnUnbalancedReturnStack(self):
        machine = self.machine
        machine.writePointer(0xFFFA, 0x300)
        machine.writeBytes(0x300, (0xBA, 0xE8, 0x9A, 0x40))  # TSX; INX; TXS; RTI
        # Return to the sentinel despite the extra popped stack byte.
        machine.writeByte(0x100, 0xFF)
        with self.assertRaisesRegex(RuntimeError, "Unbalanced stack after NMI"):
            machine.interrupt()

    def testCallStillRejectsAJumpThatBypassesItsReturnStack(self):
        self.machine.writeBytes("Foo__bar", (0x4C, 0xFF, 0xFF))  # JMP sentinel instead of RTS.
        with self.assertRaisesRegex(RuntimeError, "Unbalanced stack after native call"):
            self.machine.call("Foo__bar")

    def testCapturedStateIsImmutableAndIncludesMemoryRegistersAndCycles(self):
        machine = self.machine
        before = machine.captureState()
        with self.assertRaises(AttributeError):
            before.pc = 1
        with self.assertRaises(TypeError):
            before.memory[0] = 1
        machine.data[0] = 1
        assert before.memory[0] == 0 and machine.captureState() != before
        machine.data[0] = 0
        for attribute, field in (
            ("pc", "pc"),
            ("sp", "sp"),
            ("a", "a"),
            ("x", "x"),
            ("y", "y"),
            ("p", "p"),
            ("processorCycles", "cycles"),
        ):
            value = getattr(machine.cpu, attribute)
            setattr(machine.cpu, attribute, value ^ 1)
            assert getattr(machine.captureState(), field) == value ^ 1
            assert machine.captureState() != before
            setattr(machine.cpu, attribute, value)
            assert machine.captureState() == before

    def testSymbolicArgumentsResolveBeforeWritesAndKeepDeclaredWidths(self):
        machine = self.machine
        machine.symbols.update({"BYTE": 123, "WORD": 455})
        machine.call("Foo__bar", byte="BYTE", word="WORD")
        assert machine.readByte("Foo__bar__byte") == 123
        assert machine.readWord("Foo__bar__word") == 455
        before = machine.captureState()
        for parameters, error in (
            ({"byte": "BYTE", "word": "MISSING"}, KeyError),
            ({"word": "WORD", "byte": "WORD"}, ValueError),
        ):
            with self.subTest(parameters=parameters), self.assertRaises(error):
                machine.call("Foo__bar", **parameters)
            assert machine.captureState() == before

    def testEntryCallbacksRunAfterBeforeStepAndBeforeNativeOrStubbedExecution(self):
        machine = self.machine
        machine.data[0x200:0x203] = bytes((0xA9, 42, 0x60))  # LDA #42; RTS
        for stubbed, cycles in ((False, 8), (True, 0)):
            machine.cpu.a = 0
            events = []
            if stubbed:
                machine.stub("Foo__bar")

            def beforeStep():
                if machine.cpu.pc == 0x200:
                    events.append("beforeStep")

            def observe():
                assert machine.cpu.pc == 0x200 and machine.cpu.a == 0
                assert machine.readByte("Foo__bar__byte") == 123
                events.append("onEntry")

            assert machine.call("Foo__bar", byte=123, beforeStep=beforeStep, onEntry={"Foo__bar": observe}) == cycles
            assert events == ["beforeStep", "onEntry"]
            assert machine.cpu.a == (0 if stubbed else 42)
            machine.call("Foo__bar")
            assert events == ["beforeStep", "onEntry"], "Entry callbacks leaked into another call"

    def testInvalidEntryObserversFailBeforeArgumentWritesOrCpuChanges(self):
        machine = self.machine
        before = machine.captureState()
        for observers, error in (
            (["Foo__bar"], ValueError),
            ({"MISSING": lambda: None}, KeyError),
            ({"Foo__bar": None}, ValueError),
            ({0x10000: lambda: None}, ValueError),
            ({0xFFFF: lambda: None}, ValueError),
            ({"Foo__bar": lambda: None, 0x200: lambda: None}, ValueError),
        ):
            with self.subTest(observers=observers), self.assertRaises(error):
                machine.call("Foo__bar", byte=123, onEntry=observers)
            assert machine.captureState() == before

    def testExplicitStubsCanBeClearedAndShareEntryAliases(self):
        machine = self.machine
        machine.symbols.update({"Other__entry": 0x220, "Other__alias": 0x220})
        machine.data[0x220:0x223] = bytes((0xA9, 42, 0x60))
        machine.stub("Other__entry")
        assert machine.call("Other__alias") == 0
        assert machine.cpu.a == 0
        machine.clearStubs()
        assert machine.call("Other__entry") == 8
        assert machine.cpu.a == 42

    def testInvalidStubSelectionPreservesExistingStubs(self):
        machine = self.machine
        machine.symbols["Other__entry"] = 0x220
        machine.data[0x220] = 0x60
        machine.stub("Foo__bar")
        with self.assertRaises(KeyError):
            machine.stub("Other__entry", "missing")
        assert machine.call("Other__entry") == 6
        assert machine.call("Foo__bar") == 0

    def testInternalLabelsAreNotAutomaticallyStubbed(self):
        machine = self.machine
        machine.symbols.update({"Foo__patchPoint": 0x210, "Other__entry": 0x220})
        machine.data[0x200:0x203] = bytes((0x4C, 0x10, 0x02))
        machine.data[0x210:0x213] = bytes((0xA9, 42, 0x60))
        machine.stub("Other__entry")
        machine.call("Foo__bar")
        assert machine.cpu.a == 42

    def testCallCycleLimitIsAnExplicitFailure(self):
        def exceedLimit():
            self.machine.cpu.processorCycles += 10000000

        with self.assertRaisesRegex(TimeoutError, "cycle limit"):
            self.machine.call("Foo__bar", beforeStep=exceedLimit)

    def testUnbalancedCallStackIsAnExplicitFailure(self):
        self.machine.cpu.sp = 0xFE
        before = self.machine.captureState()
        with self.assertRaisesRegex(RuntimeError, "Unbalanced stack"):
            self.machine.call("Foo__bar", byte=42)
        assert self.machine.captureState() == before

    def testReservedReturnAddressIsRejectedBeforeChangingState(self):
        before = self.machine.captureState()
        with self.assertRaisesRegex(ValueError, "reserved return address"):
            self.machine.call(0xFFFF)
        assert self.machine.captureState() == before

    def testInterruptCycleLimitIsAnExplicitFailure(self):
        machine = self.machine
        machine.data[0xFFFA:0xFFFC] = bytes((0, 3))
        machine.data[0x300] = 0x40
        step = machine.cpu.step

        def exceedLimit():
            step()
            machine.cpu.processorCycles += 100000

        with patch.object(machine.cpu, "step", side_effect=exceedLimit):
            with self.assertRaisesRegex(TimeoutError, "NMI exceeded"):
                machine.interrupt()

    def testExecutionGuardsSurviveOptimizedPython(self):
        script = """
from Library.TestKit.Emulation.Machine import Machine
from Library.TestKit.Images.SymbolTable import SymbolTable
machine = Machine(bytearray(65536), SymbolTable({"entry": 0x200}))
machine.data[0x200] = 0x60
def elapsed():
    machine.cpu.processorCycles += 10000000
try:
    machine.call("entry", beforeStep=elapsed)
except TimeoutError:
    pass
else:
    raise RuntimeError("Optimized Python disabled the execution limit")
machine.cpu.sp = 0xFE
try:
    machine.call("entry")
except RuntimeError:
    pass
else:
    raise RuntimeError("Optimized Python disabled stack validation")
"""
        result = subprocess.run(
            [sys.executable, "-B", "-O", "-c", script],
            env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)),
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 0, result.stderr

    def testInvalidLaterArgumentsPreserveMemoryAndCpu(self):
        for arguments in (
            {"byte": 123, "unknown": 1},
            {"byte": 123, "word": 65536},
            {"word": 455, "byte": 256},
            {"byte": 123, "word": None},
        ):
            with self.subTest(arguments=arguments):
                before = self.machine.captureState()
                with self.assertRaises(ValueError):
                    self.machine.call("Foo__bar", **arguments)
                assert self.machine.captureState() == before

    def testMissingWordPlaneRejectsTheCallBeforeWrites(self):
        del self.machine.symbols["Foo__bar__word__hi"]
        before = bytes(self.machine.data)
        with self.assertRaisesRegex(ValueError, "Missing or ambiguous"):
            self.machine.call("Foo__bar", byte=123, word=455)
        assert bytes(self.machine.data) == before

    def testAmbiguousArgumentBindingIsRejected(self):
        self.machine.symbols["Foo__bar__word"] = 0x600
        with self.assertRaisesRegex(ValueError, "Missing or ambiguous"):
            self.machine.call("Foo__bar", word=1)

    def testOutOfBoundsArgumentPreservesEarlierArguments(self):
        self.machine.symbols["Foo__bar__word__hi"] = 65536
        before = bytes(self.machine.data)
        with self.assertRaises(ValueError):
            self.machine.call("Foo__bar", byte=123, word=455)
        assert bytes(self.machine.data) == before

    def testLoadingALinkedImageDoesNotInitializeGameState(self):
        directory = self.temporaryDirectory()
        data = bytearray(65536)
        data[0x200] = 0x60
        artifacts = makeArtifacts(directory / "build", data)
        machine = Machine.load(artifacts.manifest)
        assert machine.data == data
        assert machine.cpu.processorCycles == 0
        assert machine.call("entry") == 6

    def testNmiHonorsAndClearsSubroutineStubs(self):
        machine = self.machine
        machine.symbols.update({"handler": 0x600, "callee": 0x700})
        machine.data[0xFFFA:0xFFFC] = (0x600).to_bytes(2, "little")
        machine.data[0x600:0x604] = bytes((0x20, 0x00, 0x07, 0x40))  # JSR callee; RTI
        machine.data[0x700:0x704] = bytes((0xEE, 0x00, 0x08, 0x60))  # INC $0800; RTS
        machine.stub("callee")
        machine.interrupt()
        assert machine.readByte(0x800) == 0
        assert machine.cpu.sp == 255
        machine.clearStubs()
        machine.interrupt()
        assert machine.readByte(0x800) == 1
        assert machine.cpu.sp == 255

    def testNmiEntryStubIsRejectedBeforeCpuOrMemoryChanges(self):
        machine = self.machine
        machine.data[0xFFFA:0xFFFC] = (0x600).to_bytes(2, "little")
        machine.symbols["handler"] = 0x600
        machine.stub("handler")
        before = machine.captureState()
        with self.assertRaisesRegex(ValueError, "NMI entry cannot be stubbed"):
            machine.interrupt()
        assert machine.captureState() == before

    def testNmiReturnsWithoutChangingAtariRegisters(self):
        machine = self.machine
        machine.data[0xFFFA:0xFFFC] = bytes((0, 3))
        machine.data[0x300] = 0x40  # RTI
        before = bytes(machine.data)
        machine.interrupt()
        assert machine.cpu.pc == 65535
        assert machine.cpu.sp == 255
        assert machine.data[:256] == before[:256]
        assert machine.data[512:] == before[512:]
