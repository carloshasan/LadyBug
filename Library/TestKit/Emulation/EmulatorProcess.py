"""EmulatorProcess.py
LadyBug test kit

On POSIX a supervisor watches a private pipe so it can reap the emulator
even if the worker is killed. Its process group is isolated from the CLI.

Ownership: Start the emulator and stop it when its TestKit session ends.
Dependencies: Python subprocesses and, on POSIX, pipes and process groups.
"""

import os
import select
import signal
import subprocess
import sys
from pathlib import Path


def launch(command, *, stdout, stderr, cwd, env, terminal=False):
    if os.name != "posix":
        return subprocess.Popen(command, stdout=stdout, stderr=stderr, cwd=cwd, env=env)
    # Atari800 uses the same read/write PTY slave for all three streams.
    return subprocess.Popen(
        [sys.executable, "-I", "-S", str(Path(__file__).resolve()), "pty" if terminal else "headless", *command],
        stdin=subprocess.PIPE,
        stdout=stdout,
        stderr=stderr,
        cwd=cwd,
        env=env,
        start_new_session=True,
    )


def stop(process):
    if process.stdin is not None:
        process.stdin.close()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            process.kill()
        process.wait(timeout=3)


def _supervise():
    # Only the worker holds the pipe writer. The emulator cannot inherit it.
    child = subprocess.Popen(sys.argv[2:], stdin=1 if sys.argv[1] == "pty" else subprocess.DEVNULL)
    # Atari800 can signal its whole process group during shutdown.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    try:
        while child.poll() is None:
            if select.select([0], [], [], 0.2)[0]:
                child.terminate()
                try:
                    child.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    child.kill()
                break
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()
    return child.returncode


if __name__ == "__main__":
    sys.exit(_supervise())
