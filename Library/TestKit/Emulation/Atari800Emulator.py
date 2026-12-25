"""Atari800Emulator.py
LadyBug test kit

Headless Atari800 monitor sessions shared by boot and cadence checks.

Ownership: Headless emulator process and monitor lifecycle.
Dependencies: Atari800 and POSIX terminal/process APIs.
"""

import errno
import os
import re
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path

from Library.TestKit.Emulation import EmulatorProcess
from Library.TestKit.Emulation.Emulator import Emulator


class Atari800Emulator(Emulator):
    @staticmethod
    def validateEnvironment(executable=None):
        if os.name != "posix":
            raise ValueError("Emulator tests require POSIX terminal support")
        executable = shutil.which(executable or os.environ.get("ATARI800_BIN", "atari800"))
        if executable is None:
            raise FileNotFoundError("Atari800 not found; install it on PATH or set ATARI800_BIN.")
        return str(Path(executable).resolve())

    def stopAt(self, location):
        address = self._address(location)
        self._command(f"bpc {address:x}")

    def resume(self):
        response = self._command("cont")
        match = re.search(r"PC=([0-9A-F]{4})", response, re.I)
        if match is None:
            raise RuntimeError("Emulator did not stop at a breakpoint: " + response[-1200:])
        return int(match[1], 16)

    def _readBytes(self, start, count, name):
        target = self.directory / f"{name}-{start:04x}.bin"
        # Keep commands within the monitor line limit; reject stale files.
        target.unlink(missing_ok=True)
        self._command(f"write {start:x} {start + count - 1:x} {target.name}")
        return target.read_bytes()

    def __enter__(self):
        import pty

        self.directory.mkdir(parents=True, exist_ok=True)
        # Atari800 7.2.1 prints a valid version with exit status 3.
        try:
            version = subprocess.run([self.emulator, "-version"], capture_output=True, text=True, timeout=10)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("Atari800 version probe timed out") from error
        version = version.stdout.strip()
        if not (version.startswith("Atari 800 Emulator, Version ")):
            raise ValueError(version)
        config = self.directory / "atari800.cfg"
        config.write_text(version + "\nCFG_SAVE_ON_EXIT=0\n")
        master, slave = pty.openpty()
        try:
            self.process = EmulatorProcess.launch(
                [
                    self.emulator,
                    "-config",
                    str(config),
                    "-xl",
                    "-xl-rev",
                    "altirra",
                    "-basic-rev",
                    "altirra",
                    "-" + self.standard,
                    "-nobasic",
                    "-windowed",
                    "-no-video-accel",
                    "-no-autosave-config",
                    "-monitor",
                    *(["-turbo"] if self.turbo else []),
                    "-run",
                    str(self.image),
                ],
                terminal=True,
                stdout=slave,
                stderr=slave,
                cwd=self.directory,
                env=dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"),
            )
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        self.master = master
        try:
            self._expect()
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise
        return self

    def _readAvailable(self):
        text = ""
        if select.select([self.master], [], [], 0.1)[0]:
            try:
                data = os.read(self.master, 65536)
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                data = b""
            if not data:
                raise RuntimeError("Atari800 monitor closed: " + self.transcript[-1200:])
            text = data.decode(errors="replace")
        self.transcript += text
        return text

    def _expect(self):
        received = ""
        deadline = time.monotonic() + 25
        while "> " not in received:
            if time.monotonic() > deadline or self.process.poll() is not None:
                raise RuntimeError("Atari800 monitor did not respond: " + received[-1200:])
            received += self._readAvailable()
        return received

    def writeByte(self, location, value):
        """Write an 8-bit value to an address or a symbol in the bound table."""
        address = self._byteWriteAddress(location, value)
        return self._command(f"c {address:x} {value:02x}")

    def _command(self, text):
        os.write(self.master, (text + "\n").encode())
        return self._expect()

    def __exit__(self, exception_type, exception, traceback):
        errors = []
        try:
            self.log.write_text(self.transcript)
        except Exception as error:
            errors.append(error)
        try:
            EmulatorProcess.stop(self.process)
        except Exception as error:
            errors.append(error)
        finally:
            try:
                os.close(self.master)
            except OSError as error:
                errors.append(error)
        if errors and exception is None:
            raise errors[0]
        for error in errors:
            print(f"Emulator cleanup failed: {error}", file=sys.stderr)
