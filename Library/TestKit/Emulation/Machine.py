"""Machine.py
LadyBug test kit

Execute linked 6502 entries with symbol-aware memory and Swift8 scalar arguments.

Ownership: Bounded CPU execution, call bindings and NMI stack handling.
Dependencies: py65 and Swift8 memory access; no game initialization or Atari policy.
"""

from typing import NamedTuple

from Library.TestKit.Images.MemoryImage import MemoryImage


class Machine(MemoryImage):
    """Borrow memory for instruction tests; synthetic execution does not model Atari DMA."""

    # Reserved for synthetic returns; it cannot be used as a call entry.
    _RETURN_PC = 0xFFFF

    class State(NamedTuple):
        """Immutable CPU/memory snapshot; symbols and stubs remain configuration."""

        memory: bytes
        pc: int
        sp: int
        a: int
        x: int
        y: int
        p: int
        cycles: int

    def __init__(self, data, symbols, layout=None):
        super().__init__(data, symbols, layout)
        processor = self.validateEnvironment()
        self.cpu = processor(memory=self.data)
        self._stubs = set()

    @staticmethod
    def validateEnvironment():
        """Load the CPU dependency only for native execution or linked-test preflight."""
        try:
            from py65.devices.mpu6502 import MPU
        except ImportError as error:
            raise ValueError("CPU tests require py65; install it with python3 -m pip install py65") from error
        return MPU

    def stub(self, *entries):
        """Substitute RTS subroutines in calls and NMIs; never infer functions from labels."""
        addresses = {self.address(entry) for entry in entries}
        if any(not 0 <= address < len(self.data) for address in addresses):
            raise ValueError("Stub entries must fit the memory image")
        self._stubs.update(addresses)

    def clearStubs(self):
        self._stubs.clear()

    def captureState(self):
        cpu = self.cpu
        return self.State(bytes(self.data), cpu.pc, cpu.sp, cpu.a, cpu.x, cpu.y, cpu.p, cpu.processorCycles)

    def runUntil(self, entry, *, maxCycles):
        """Run from the current PC, stopping before entry; return elapsed CPU cycles.

        Does not initialize registers or synthesize a call/return stack frame.
        Reaching the cycle limit is a failure, even on the final instruction.
        """
        stop = self.address(entry)
        if not 0 <= stop < len(self.data):
            raise ValueError(f"Stop entry must fit the memory image: {entry}")
        if type(maxCycles) is not int or maxCycles <= 0:
            raise ValueError("maxCycles must be a positive integer")
        start = self.cpu.processorCycles
        self._runUntil(stop, start + maxCycles, f"Execution toward {entry} exceeded cycle limit: ")
        return self.cpu.processorCycles - start

    def call(self, name, beforeStep=None, *, onEntry=None, **parameters):
        """Call with scalar arguments and per-call entry callbacks; arrays use explicit writes.

        onEntry maps labels to zero-argument callbacks, used only for this call.
        Callbacks run after beforeStep, before native instructions or stubbed returns.
        """
        entry = self.address(name)
        if not 0 <= entry < len(self.data):
            raise ValueError(f"Call entry must fit the memory image: {name}")
        if entry == self._RETURN_PC:
            raise ValueError("Call entry uses the reserved return address")
        if self.cpu.sp != 0xFF:
            raise RuntimeError(f"Unbalanced stack before native call: {name}, SP=${self.cpu.sp:02X}")
        if onEntry is not None and not isinstance(onEntry, dict):
            raise ValueError("onEntry must map entry names to callbacks")
        observers = {}
        for location, callback in (onEntry or {}).items():
            address = self.address(location)
            if (
                not 0 <= address < len(self.data)
                or address == self._RETURN_PC
                or not callable(callback)
                or address in observers
            ):
                raise ValueError(f"Invalid or duplicate observed entry: {location!r}")
            observers[address] = callback
        writes = []
        for parameter, value in parameters.items():
            symbol = name + "__" + parameter
            byte = symbol in self.symbols
            word = symbol + "__lo" in self.symbols and symbol + "__hi" in self.symbols
            if byte == word:
                raise ValueError(f"Missing or ambiguous scalar parameter binding: {symbol}")
            value = self._value(value, 0xFF if byte else 0xFFFF)
            for plane in ("",) if byte else ("__lo", "__hi"):
                self.readByte(symbol + plane)
            writes.append((self.writeByte if byte else self.writeWord, symbol, value))
        for write, symbol, value in writes:
            write(symbol, value)
        cpu = self.cpu
        cpu.pc = entry
        cpu.stPushWord(self._RETURN_PC - 1)
        start = cpu.processorCycles
        self._runUntil(
            self._RETURN_PC,
            start + 10000000,
            f"Native call exceeded cycle limit: {name}, ",
            beforeStep=beforeStep,
            observers=observers,
        )
        if cpu.sp != 255:
            raise RuntimeError(f"Unbalanced stack after native call: {name}, SP=${cpu.sp:02X}")
        return cpu.processorCycles - start

    def interrupt(self):
        """Execute an NMI until RTI returns to the synthetic caller."""
        if self.readPointer(0xFFFA) in self._stubs:
            raise ValueError("NMI entry cannot be stubbed; stub its RTS subroutines instead")
        cpu = self.cpu
        cpu.pc = self._RETURN_PC
        stack = cpu.sp
        start = cpu.processorCycles
        cpu.nmi()
        # Include NMI entry cycles in the original budget.
        self._runUntil(self._RETURN_PC, start + 100000, "NMI exceeded cycle limit: ")
        if cpu.sp != stack:
            raise RuntimeError(f"Unbalanced stack after NMI: SP=${cpu.sp:02X}")

    def _runUntil(self, stop, deadline, failure, *, beforeStep=None, observers=None):
        cpu = self.cpu
        observers = observers or {}
        while cpu.pc != stop:
            if beforeStep:
                beforeStep()
            observer = observers.get(cpu.pc)
            if observer is not None:
                observer()
            self._step()
            if cpu.processorCycles >= deadline:
                raise TimeoutError(f"{failure}PC=${cpu.pc:04X}")

    def _step(self):
        if self.cpu.pc in self._stubs:
            self.cpu.pc = (self.cpu.stPopWord() + 1) & 0xFFFF
        else:
            self.cpu.step()
