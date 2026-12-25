"""TestingProcessTests.py
LadyBug build tests

Exercise cancellation through BuildKit, TestKit workers and a fake Atari800.
Ownership: POSIX process lifetime across the test command boundary.
Dependencies: Python standard library and synthetic artifacts.
"""

import json
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

from Library.TestKit import IntegrationTestCase
from Library.TestKit.Framework.Fixtures import makeArtifacts

_EMULATOR = """#!/usr/bin/env python3
import os, signal, sys, time
from pathlib import Path

if "-version" in sys.argv:
    print("Atari 800 Emulator, Version fixture")
    sys.exit()

# Model a monitor that signals its group on shutdown and stays alive.
def shutdown(*args):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    os.killpg(os.getpgrp(), signal.SIGTERM)

signal.signal(signal.SIGTERM, shutdown)
Path("emulator.pid").write_text(str(os.getpid()))
print("> ", flush=True)
time.sleep(30)
"""

_CASES = """
import os, time
from Library.TestKit import EmulatorTestCase

class Fixture(EmulatorTestCase):
    def testA(self):
        with self.emulator("ntsc"):
            if os.environ["MODE"] == "partial" and self._testMethodName == "testA":
                return
            self.outputDirectory("ready").touch()
            if os.environ["MODE"] == "worker":
                if self._testMethodName == "testA":
                    deadline = time.monotonic() + 5
                    while len(list(self.outputDirectory().parent.glob("*/ready"))) < 2:
                        assert time.monotonic() < deadline
                        time.sleep(0.01)
                    os._exit(27)
                time.sleep(10)
            if os.environ["MODE"] == "crash":
                os._exit(27)
            if os.environ["MODE"] == "fail":
                self.fail("fixture failure")
            if os.environ["MODE"] in ("wait", "partial"):
                time.sleep(8)

    testB = testC = testA
"""

_RUN = """
import sys
from pathlib import Path
from Library.BuildKit.Operations import Testing

root = Path(sys.argv[1])
suite = Testing.TestSuite(root, jobs=int(sys.argv[2]))
Testing.run(suite, root, root / "bundle/artifacts.json", ("--emulator", str(root / "fake")))
"""


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@unittest.skipUnless(os.name == "posix", "Requires POSIX signals and a PTY")
class TestingProcessTests(IntegrationTestCase):
    def _exercise(self, mode, jobs, interrupt=None):
        root = self.temporaryDirectory().resolve()
        makeArtifacts(root / "bundle")
        fake = root / "fake"
        fake.write_text(_EMULATOR)
        fake.chmod(0o700)
        (root / "FixtureTests.py").write_text(_CASES)
        with subprocess.Popen(
            [sys.executable, "-B", "-c", _RUN, str(root), str(jobs)],
            cwd=Path(__file__).resolve().parents[3],
            env=dict(os.environ, MODE=mode),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        ) as build:
            if interrupt:
                deadline = time.monotonic() + 10
                while build.poll() is None and time.monotonic() < deadline:
                    if len(list(root.rglob("ready"))) == jobs:
                        build.send_signal(interrupt)
                        break
                    time.sleep(0.05)
            try:
                output, _ = build.communicate(timeout=12)
            except subprocess.TimeoutExpired:
                build.terminate()
                build.wait(timeout=7)
                raise
        pids = [int(path.read_text()) for path in root.rglob("emulator.pid")]
        deadline = time.monotonic() + 4
        while any(map(_alive, pids)) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not any(map(_alive, pids)), output
        if interrupt:
            expected = -interrupt if interrupt == signal.SIGKILL else 128 + interrupt
            assert build.returncode == expected, output
        elif mode == "pass":
            assert build.returncode == 0, output
        else:
            assert build.returncode != 0, output

        if not interrupt and mode != "worker":
            assert len(pids) == (1 if mode == "crash" else 3), output
            return

        directory = root / "bundle/tests"
        report = json.loads((directory / "report.json").read_text())
        log = (directory / "report.log").read_text()
        names = [f"FixtureTests.Fixture.test{letter}" for letter in "ABC"]
        completed = 1 if mode == "partial" else 0
        started = completed + jobs
        assert len(pids) == started, output
        assert not report["passed"] and report["tests"] == completed, report
        assert report["test_ids"] == names[:completed], report
        assert report["interrupted"] == names[completed:started], report
        assert report["unstarted"] == names[started:], report
        assert log.count("PASS ") == completed and log.count("INTERRUPTED ") == jobs, log
        if mode == "worker":
            assert len(report["errors"]) == 1 and "BrokenProcessPool" in report["errors"][0]["traceback"]
        else:
            assert report["cancelled"]
            assert "Interrupted  " in output and "Tests interrupted." not in output, output

    def testInterruptPreservesOnlyCompletedResults(self):
        self._exercise("partial", 1, signal.SIGINT)

    def testBuildDeathStopsRunningAndQueuedTests(self):
        for jobs in (1, 2):
            with self.subTest(jobs=jobs):
                self._exercise("wait", jobs, signal.SIGKILL)

    def testWorkerDeathDoesNotCountQueuedTests(self):
        self._exercise("worker", 2)

    def testNormalAndFailedCasesReapEmulators(self):
        for mode in ("pass", "fail"):
            with self.subTest(mode=mode):
                self._exercise(mode, 2)

    def testInterruptStopsSequentialRun(self):
        self._exercise("wait", 1, signal.SIGINT)

    def testParallelCancellationStopsQueuedWork(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(sig=sig):
                self._exercise("wait", 2, sig)

    def testAbruptOwnerExitReapsEmulator(self):
        self._exercise("crash", 1)
