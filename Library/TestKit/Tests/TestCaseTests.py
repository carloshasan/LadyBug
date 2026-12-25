"""TestCaseTests.py
LadyBug test kit tests

Verify labeled parameter cases and isolated filesystem fixtures.

Ownership: Case execution, evidence and temporary-directory lifecycle contracts.
Dependencies: unittest and the TestKit base case; no build artifacts.
"""

import unittest

from Library.TestKit import TestCase


class TestCaseTests(unittest.TestCase):
    def testCasesKeepDiscoveryIdentityAndContinueAfterLabeledFailures(self):
        visited = []
        setups = []

        class Probe(TestCase):
            def setUp(self):
                setups.append(True)

            @TestCase.cases(standard=("ntsc", "pal"), level=(1, 2))
            def testBody(self, standard, level):
                visited.append((standard, level))
                assert (standard, level) != ("pal", 1), "expected case failure"
                self.evidence = level

        case = Probe("testBody")
        result = unittest.TestResult()
        case.run(result)
        assert visited == [("ntsc", 1), ("ntsc", 2), ("pal", 1), ("pal", 2)]
        assert setups == [True] and result.testsRun == 1 and len(result.failures) == 1
        assert "standard='pal'" in result.failures[0][0].id()
        assert "level=1" in result.failures[0][0].id()
        assert Probe.testBody.__name__ == "testBody"
        assert case.evidence == [
            dict(parameters=dict(standard=standard, level=level), evidence=level)
            for standard, level in (("ntsc", 1), ("ntsc", 2), ("pal", 2))
        ]

    def testSkippedCasesDoNotPreventLaterCasesOrReuseEarlierEvidence(self):
        class Probe(TestCase):
            @TestCase.cases(value=(1, 2, 3))
            def testBody(self, value):
                if value == 2:
                    self.skipTest("expected skip")
                if value == 1:
                    self.evidence = "first"

        case = Probe("testBody")
        result = unittest.TestResult()
        case.run(result)
        assert result.wasSuccessful() and len(result.skipped) == 1
        assert "value=2" in result.skipped[0][0].id()
        assert case.evidence == [dict(parameters=dict(value=1), evidence="first")]

    def testEmptyCaseDeclarationsAreRejected(self):
        for parameters in ({}, {"value": ()}):
            with self.subTest(parameters=parameters), self.assertRaisesRegex(ValueError, "nonempty"):
                TestCase.cases(**parameters)

    def testDirectoriesAreIsolatedAndCleanedAfterFailures(self):
        for failingStage in ("setup", "test"):
            directories = []

            class Probe(TestCase):
                def setUp(self):
                    directories.extend((self.temporaryDirectory(), self.temporaryDirectory(prefix="fixture ")))
                    assert directories[0] != directories[1]
                    for directory in directories:
                        assert directory.is_absolute() and directory.is_dir()
                        (directory / "data").write_text("fixture")
                    if failingStage == "setup":
                        raise RuntimeError("expected setup failure")

                def testBody(self):
                    raise RuntimeError("expected test failure")

            with self.subTest(stage=failingStage):
                result = unittest.TestResult()
                Probe("testBody").run(result)
                assert len(result.errors) == 1
                assert f"expected {failingStage} failure" in result.errors[0][1]
                assert all(not directory.exists() for directory in directories)
