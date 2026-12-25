"""Emulator.py
LadyBug build system

Emulator selection shared by launch and test declarations.

Ownership: Backend identity, executable lookup and ordinary launch arguments.
Dependencies: Generic process commands; debugger adapters remain in TestKit.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from Library.BuildKit.Toolchain import Commands


@dataclass(frozen=True)
class Emulator:
    backend: str
    executable: Optional[Union[str, Path]] = None

    def __post_init__(self):
        if self.backend not in ("atari800", "altirra"):
            raise ValueError(f"Unknown emulator backend: {self.backend}")

    def executable_name(self):
        variable, default = {"atari800": ("ATARI800_BIN", "atari800"), "altirra": ("ALTIRRA_BIN", "AltirraSDL")}[
            self.backend
        ]
        return str(self.executable or os.environ.get(variable) or default)

    def run(self, image):
        executable = Commands.require_executable(self.executable_name())
        arguments = ("--run",) if self.backend == "altirra" else ()
        Commands.run([executable, *arguments, str(image)], stream=True)

    def test_arguments(self):
        # Defer executable validation to TestKit; independent tests need no emulator.
        arguments = ("--emulator-backend", self.backend)
        if self.executable is not None:
            arguments += ("--emulator", str(self.executable))
        return arguments
