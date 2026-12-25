"""Commands.py
LadyBug build system

Run external build tools with captured output and actionable failure diagnostics.

Ownership: External tool execution and captured diagnostics.
Dependencies: Python subprocess and command quoting.
"""

import os
import shlex
import shutil
import subprocess
import sys
from contextvars import ContextVar
from pathlib import Path

from Library.BuildKit.Builder.Metadata import Metadata

# The CLI clears the set after each stage, keeping repeated asset commands brief.
traced_tools = ContextVar("buildkit_traced_tools", default=None)


class CommandError(RuntimeError):
    """An external command could not start or returned a failure status."""


def require_executable(executable, environment=None):
    """Resolve an executable using the environment that will run it."""
    environment = os.environ if environment is None else environment
    resolved = shutil.which(str(executable), path=environment.get("PATH", os.defpath))
    if resolved is None:
        raise ValueError(f"Required tool not found: {executable}; install it on PATH or configure its executable")
    return resolved


def metadata(executable, *, files=(), environment=(), variables=None):
    """Describe a tool's resolved file and effective lookup settings without running it."""
    variables = os.environ if variables is None else variables
    resolved = shutil.which(str(executable), path=variables.get("PATH", os.defpath))
    return Metadata(
        inputs=(*files, *((Path(resolved),) if resolved else ())),
        environment=tuple((key, variables.get(key)) for key in ("PATH", *environment)),
    )


def run(command, cwd=None, env=None, log=None, stream=False, binary=False):
    """Run one tool; optionally stream diagnostics while retaining output for logs/errors."""
    if binary and stream:
        raise ValueError("Binary command output cannot be streamed as text")
    if (tools := traced_tools.get()) is not None:
        executable = Path(require_executable(command[0], env)).absolute()
        if executable not in tools:
            tools.add(executable)
            root = f"{Path(cwd or Path.cwd()).absolute()}/"
            args = [str(executable), *(str(arg).removeprefix(root) for arg in command[1:])]
            line = shlex.join(args) if len(args) <= 16 else f"{shlex.join(args[:4])} … {shlex.join(args[-9:])}"
            print(f"    $ {line}", flush=True)
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
    try:
        if stream:
            with subprocess.Popen(
                command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
            ) as process:
                lines = []
                for line in process.stdout:
                    print(line, end="", file=sys.stderr, flush=True)
                    lines.append(line)
                result = subprocess.CompletedProcess(command, process.wait(), "".join(lines), "")
        else:
            result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=not binary)
    except OSError as error:
        message = f"Could not start command: {shlex.join(map(str, command))}\n{error}"
        if log is not None:
            log.write_text(message + "\n")
        raise CommandError(message) from error
    if log is not None:
        if binary:
            log.write_bytes(result.stdout + result.stderr)
        else:
            log.write_text(result.stdout + result.stderr)
    if result.returncode:
        if stream:
            # The process output has already reached the terminal.
            detail = f"Log: {log}" if log else shlex.join(map(str, command))
            raise CommandError(f"Command failed ({result.returncode}). {detail}")
        raise CommandError(
            f"Command failed ({result.returncode}): {shlex.join(map(str, command))}\n"
            + (result.stdout.decode(errors="replace") if binary else result.stdout)
            + (result.stderr.decode(errors="replace") if binary else result.stderr)
        )
    return result
