"""AltirraEmulator.py
LadyBug test kit

Headless AltirraSDL Bridge backend for native breakpoint and capture contracts.

Ownership: Isolated Altirra process, bounded execution and checked memory capture.
Dependencies: Bridge protocol v1, sockets and the shared Emulator session inputs.
"""

import base64
import json
import os
import re
import shutil
import socket
import sys
import time
from pathlib import Path

from Library.TestKit.Emulation import EmulatorProcess
from Library.TestKit.Emulation.Emulator import Emulator


class AltirraEmulator(Emulator):
    @staticmethod
    def validateEnvironment(executable=None):
        executable = shutil.which(executable or os.environ.get("ALTIRRA_BIN", "AltirraSDL"))
        if executable is None:
            raise FileNotFoundError("AltirraSDL not found; install on PATH or set ALTIRRA_BIN.")
        return str(Path(executable).resolve())

    def __enter__(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        self._connection = self._stream = None
        self._launchLog = (self.directory / "launch.log").open("w")
        try:
            self.process = EmulatorProcess.launch(
                [self.emulator, "--headless", "--renderer", "sdlrenderer", "--bridge"],
                stdout=self._launchLog,
                stderr=self._launchLog,
                cwd=self.directory,
                env=dict(
                    os.environ,
                    XDG_CONFIG_HOME=str(self.directory / "config"),
                    SDL_VIDEODRIVER="dummy",
                    SDL_AUDIODRIVER="dummy",
                    SDL_RENDER_DRIVER="software",
                ),
            )
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                output = (self.directory / "launch.log").read_text()
                tokenFile = re.search(r"token-file: (.+)", output)
                if tokenFile:
                    break
                if self.process.poll() is not None:
                    raise RuntimeError("AltirraSDL startup failed: " + output[-2000:])
                time.sleep(0.02)
            else:
                raise TimeoutError("AltirraSDL bridge did not start: " + output[-2000:])
            address, token = Path(tokenFile[1].strip()).read_text().splitlines()[:2]
            host, port = address.removeprefix("tcp:").rsplit(":", 1)
            self._connection = socket.create_connection((host, int(port)), timeout=25)
            self._stream = self._connection.makefile("rwb")
            if self._command("HELLO " + token).get("protocol") != 1:
                raise RuntimeError("Unsupported AltirraBridge protocol")
            self._command("PAUSE")
            for key, value in (
                ("machine", "800XL"),
                ("memory", "64K"),
                ("basic", "false"),
                ("video", str(self.standard)),
                ("kernel", "llexl"),
                ("randmem", "false"),
                ("randdelay", "false"),
            ):
                self._command(f"CONFIG {key} {value}")
            (self.directory / "configuration.json").write_text(json.dumps(self._command("CONFIG"), indent=2) + "\n")
            self._command("BOOT " + json.dumps(str(self.image)))
            self._breakpoint = None
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise
        return self

    def stopAt(self, location):
        address = self._address(location)
        self._command(f"BP_SET {address}")
        self._breakpoint = address

    def resume(self):
        if self._breakpoint is None:
            raise ValueError("Set a breakpoint before resuming AltirraSDL")
        # The read waits for the cycle gate or an early breakpoint stop. FRAME
        # stepping would change the phase of the native instruction sample.
        self._command("CYCLES 100000000")
        address = int(self._command("REGS")["PC"].lstrip("$"), 16)
        if address != self._breakpoint:
            raise RuntimeError(f"AltirraSDL missed breakpoint: PC=0x{address:04x}")
        return address

    def _readBytes(self, start, count, name):
        response = self._command(f"MEMDUMP {start} {count}")
        return base64.b64decode(response["data"], validate=True)

    def writeByte(self, location, value):
        address = self._byteWriteAddress(location, value)
        return self._command(f"POKE {address} {value}")

    def _command(self, text):
        self._stream.write((text + "\n").encode())
        self._stream.flush()
        response = self._stream.readline()
        if not response:
            raise RuntimeError("AltirraSDL bridge closed")
        result = json.loads(response)
        if not text.startswith("HELLO "):
            self.transcript += text + "\n"
        if not result.get("ok"):
            raise RuntimeError(f"AltirraSDL command failed: {result}")
        return result

    def __exit__(self, exception_type, exception, traceback):
        errors = []
        if self._stream is not None:
            try:
                self._command("QUIT")
            except Exception as error:
                errors.append(error)
        for resource in (self._stream, self._connection, self._launchLog):
            if resource is not None:
                try:
                    resource.close()
                except Exception as error:
                    errors.append(error)
        if hasattr(self, "process"):
            try:
                EmulatorProcess.stop(self.process)
            except Exception as error:
                errors.append(error)
        try:
            self.log.write_text(self.transcript)
        except Exception as error:
            errors.append(error)
        if errors and exception is None:
            raise errors[0]
        for error in errors:
            print(f"Emulator cleanup failed: {error}", file=sys.stderr)
