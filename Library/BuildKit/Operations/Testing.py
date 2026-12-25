"""Testing.py
LadyBug build system

Invoke the independent TestKit runner with a configured discovery directory.

Ownership: Build-to-test process boundary, not test selection or framework APIs.
Dependencies: Python process execution and the sibling TestKit runner command.
"""

import multiprocessing
import os
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from Library import TestKit
from Library.BuildKit.Toolchain import Commands
from Library.BuildKit.Toolchain.Emulator import Emulator


@dataclass(frozen=True)
class TestSuite:
    sources: Path
    emulator: Optional[Emulator] = None
    jobs: int = 1

    def __post_init__(self):
        if type(self.jobs) is not int or self.jobs < 1:
            raise ValueError("TestSuite.jobs must be a positive integer")


def command(suite, root, arguments=()):
    directory = suite.sources
    if not directory.is_dir():
        raise ValueError(f"Test directory not found: {directory}")
    runner = Path(TestKit.__file__).parent / "Framework/Runner.py"
    return [
        sys.executable,
        "-B",
        str(runner),
        "--directory",
        str(directory),
        "--top-level",
        str(root),
        "--jobs",
        str(suite.jobs),
        *(suite.emulator.test_arguments() if suite.emulator is not None else ()),
        *arguments,
    ]


def validate(suite, root, arguments=()):
    Commands.run([*command(suite, root, arguments), "--preflight"])


def run(suite, root, artifacts, arguments=()):
    if "--preflight" in arguments:
        Commands.run(command(suite, root, arguments), stream=True)
        return
    directory = TestKit.Runner.reportDirectory(TestKit.Artifacts.load(artifacts), arguments)
    log = directory / "report.log"
    (directory / "report.json").unlink(missing_ok=True)
    log.unlink(missing_ok=True)
    try:
        validate(suite, root, arguments)
    except (ValueError, Commands.CommandError) as error:
        directory.mkdir(parents=True, exist_ok=True)
        log.write_text(f"{error}\n")
        raise
    # Let TestKit update its terminal line directly and keep the full transcript separately.
    invocation = [*command(suite, root, arguments), "--artifacts", str(artifacts)]
    try:
        result = _runTests(invocation)
    except OSError as error:
        raise Commands.CommandError(f"Could not start TestKit: {error}") from error
    if result.returncode:
        raise Commands.CommandError(f"TestKit exited with status {result.returncode}. Log: {log}")


def _runTests(invocation):
    # Isolate this runner so closing the pipe requests cancellation once. subprocess.run
    # would kill the runner on Ctrl+C before it could stop its workers.
    if os.name != "posix" or threading.current_thread() is not threading.main_thread():
        return subprocess.run(invocation)

    interrupted = None

    def cancel(signum, frame):
        nonlocal interrupted
        if interrupted is None:
            interrupted = signum
            if process is not None:
                raise KeyboardInterrupt

    process = None
    previous = {sig: signal.signal(sig, cancel) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        # Only BuildKit holds the writer. Even a hard kill notifies TestKit.
        reader, writer = multiprocessing.Pipe(duplex=False)
        with reader, writer:
            process = subprocess.Popen(
                invocation,
                start_new_session=True,
                pass_fds=(reader.fileno(),),
                env=dict(os.environ, TESTKIT_OWNER_FD=str(reader.fileno())),
            )
            if interrupted is not None:
                raise KeyboardInterrupt
            process.wait()
            return process
    except KeyboardInterrupt:
        if process is not None:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                print("TestKit did not stop within 5 seconds. Forced shutdown.", file=sys.stderr)
        raise SystemExit(128 + (interrupted or signal.SIGINT))
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
