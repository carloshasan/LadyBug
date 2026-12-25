"""ParallelRunnerIntegrationTests.py
LadyBug test kit integration tests

Verify bounded workers, isolated output and combined results with real processes.

Ownership: Parallel runner process/report contracts.
Dependencies: Temporary artifact fixtures and the TestKit CLI; no game or emulator.
"""

import json
import subprocess
import sys
from pathlib import Path

from Library.TestKit import IntegrationTestCase
from Library.TestKit.Framework.Fixtures import makeArtifacts


class ParallelRunnerIntegrationTests(IntegrationTestCase):
    @IntegrationTestCase.cases(runName=(None, "smoke"))
    def testWorkersOverlapAndPreserveEveryResult(self, runName):
        root = self.temporaryDirectory()
        artifacts = makeArtifacts(root / "bundle")
        source = root / "WorkerFixtureTests.py"
        source.write_text("""import json
import os
import time
import unittest
from Library.TestKit.Framework.ArtifactTestCase import ArtifactTestCase
class Workers(ArtifactTestCase):
    def testA(self):
        self._probe()
    def testB(self):
        self._probe()
    def testFailure(self):
        assert False, "expected worker failure"
    @unittest.skip("expected worker skip")
    def testSkip(self):
        pass
    def _probe(self):
        output = self.outputDirectory()
        output.mkdir(parents=True)
        record = dict(pid=os.getpid())
        (output / "probe.json").write_text(json.dumps(record))
        deadline = time.monotonic() + 10
        while len(list(output.parent.glob("Workers.test*/probe.json"))) < 2:
            assert time.monotonic() < deadline, "workers did not overlap"
            time.sleep(0.01)
        self.evidence = record
""")
        runner = Path(__file__).resolve().parents[1] / "Framework/Runner.py"
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(runner),
                "--directory",
                str(root),
                "--top-level",
                str(root),
                "--artifacts",
                str(artifacts.manifest),
                "--jobs",
                "2",
                *(("--output-name", runName, "-v") if runName is not None else ()),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 1, result.stdout + result.stderr
        assert "expected worker failure" in result.stderr
        assert "Traceback" in result.stderr
        assert ("PASS   Workers.testA (" in result.stderr) == (runName is not None)
        assert ("Running 4 tests..." in result.stderr) == (runName is None)
        assert "Failed  4 tests run, 1 failure, 1 skipped" in result.stdout
        assert "WorkerFixtureTests.Workers.testA" not in result.stdout
        directory = artifacts.outputDirectory(*((runName,) if runName is not None else ()))
        log = (directory / "report.log").read_text()
        assert "PASS   Workers.testA (" in log and "SKIP   Workers.testSkip (" in log
        assert "expected worker skip" in log and "expected worker failure" in log
        assert "FAIL   Workers.testFailure (" in log and "\r" not in log
        report = json.loads((directory / "report.json").read_text())
        assert report["tests"] == len(set(report["test_ids"])) == 4
        assert len(report["failures"]) == len(report["skipped"]) == 1
        assert "expected worker failure" in report["failures"][0]["traceback"]
        assert report["skipped"][0]["reason"] == "expected worker skip"
        assert "errors" not in report
        records = list(report["evidence"].values())
        assert len(records) == len({record["pid"] for record in records}) == 2
        # Both bodies must reach the barrier before either can finish.
        assert {path.parent.name for path in directory.glob("Workers.test*/probe.json")} == {
            "Workers.testA",
            "Workers.testB",
        }
