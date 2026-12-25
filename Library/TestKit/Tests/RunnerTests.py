"""RunnerTests.py
LadyBug unit tests

Verify discovery rejects duplicate/empty suites and executes each selected test once.

Ownership: Shared unittest discovery and reporting regression tests.
Dependencies: unittest and mocked collection; no game or emulator.
"""

import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from Library.TestKit import (
    ArtifactTestCase,
    Artifacts,
    EmulatorTestCase,
    IntegrationTestCase,
    Machine,
    MachineTestCase,
    Runner,
    TestCase,
)
from Library.TestKit.Framework.Fixtures import makeArtifacts
from Library.TestKit.Framework.Runner import main


class UnitTestDiscoveryTests(TestCase):
    def testOptimizedExecutionIsRejectedBeforeAnyTestRuns(self):
        called = []
        suite = unittest.TestSuite((unittest.FunctionTestCase(lambda: called.append(True)),))
        with patch("Library.TestKit.Framework.Runner.sys.flags", SimpleNamespace(optimize=1)):
            with self.assertRaisesRegex(RuntimeError, "without Python -O"):
                Runner().run(suite)
        assert called == []

    def testInvalidWorkerCountIsRejectedBeforeExecution(self):
        called = []
        suite = unittest.TestSuite((unittest.FunctionTestCase(lambda: called.append(True)),))
        with self.assertRaisesRegex(ValueError, "jobs must be positive"):
            Runner(SimpleNamespace(jobs=0)).run(suite)
        assert called == []

    def testDuplicateIdsAreRejectedBeforeExecution(self):
        called = []
        case = unittest.FunctionTestCase(lambda: called.append(True))
        suite = unittest.TestSuite((case, case))
        with patch.object(unittest.TestLoader, "discover", return_value=suite):
            with self.assertRaisesRegex(ValueError, "Duplicate tests"):
                Runner.discover(Path("tests"), Path("root"))
        assert called == []

    def testEmptyDiscoveryIsRejected(self):
        with patch.object(unittest.TestLoader, "discover", return_value=unittest.TestSuite()):
            with self.assertRaisesRegex(ValueError, "No tests found"):
                Runner.discover(Path("tests"), Path("root"))

    def testEachDiscoveredTestRunsOnceAndIsReported(self):
        called = []

        def first():
            called.append("first")

        def second():
            called.append("second")

        suite = unittest.TestSuite(unittest.FunctionTestCase(case) for case in (first, second))
        with patch.object(unittest.TestLoader, "discover", return_value=suite):
            with patch("sys.stderr", new=io.StringIO()):
                report = Runner().run(Runner.discover(Path("tests"), Path("root")))
        assert report["passed"]
        assert report["tests"] == 2
        assert called == ["first", "second"]
        assert len(set(report["test_ids"])) == 2

    def testFailedTestIsReportedAsFailure(self):
        def fail():
            raise AssertionError("expected failure")

        case = unittest.FunctionTestCase(fail)
        suite = unittest.TestSuite((case,))
        with patch.object(unittest.TestLoader, "discover", return_value=suite):
            with patch("sys.stderr", new=io.StringIO()):
                report = Runner().run(Runner.discover(Path("tests"), Path("root")))
        assert not report["passed"]
        assert report["tests"] == 1
        assert report["failures"][0]["test"] == case.id()
        assert "expected failure" in report["failures"][0]["traceback"]
        assert "errors" not in report

    def testErrorsAreReportedSeparatelyFromAssertions(self):
        def brokenSetup():
            raise ValueError("invalid fixture")

        case = unittest.FunctionTestCase(brokenSetup)
        with patch("sys.stderr", new=io.StringIO()):
            report = Runner().run(unittest.TestSuite((case,)))
        assert not report["passed"]
        assert "failures" not in report
        assert report["errors"][0]["test"] == case.id()
        assert "invalid fixture" in report["errors"][0]["traceback"]

    def testSubcaseFailureIncludesItsParameters(self):
        class Samples(unittest.TestCase):
            def testSamples(self):
                with self.subTest(level=3):
                    assert False, "sample invariant"

        with patch("sys.stderr", new=io.StringIO()):
            report = Runner().run(unittest.TestSuite((Samples("testSamples"),)))
        assert not report["passed"]
        assert "level=3" in report["failures"][0]["test"]
        assert "sample invariant" in report["failures"][0]["traceback"]

    def testShortSelectorsChooseClassesAndMethodsWithoutChangingIds(self):
        class Samples(unittest.TestCase):
            def testFirst(self):
                pass

            def testSecond(self):
                pass

        for name, methods in (("Samples", ("testFirst", "testSecond")), ("Samples.testSecond", ("testSecond",))):
            cases = unittest.TestSuite(Samples(method) for method in ("testFirst", "testSecond"))
            with patch.object(unittest.TestLoader, "discover", return_value=cases) as discover:
                suite = Runner.discover(Path("tests"), Path("."), selection=name)
                discover.assert_called_once()
            assert [case.id() for case in Runner._cases(suite)] == [Samples(method).id() for method in methods]

    def testAmbiguousShortClassNamesRequireFullPaths(self):
        first = type("Samples", (unittest.TestCase,), {"__module__": "first", "testOne": lambda self: None})
        second = type("Samples", (unittest.TestCase,), {"__module__": "second", "testOne": lambda self: None})
        with patch.object(
            unittest.TestLoader, "discover", return_value=unittest.TestSuite((first("testOne"), second("testOne")))
        ):
            with self.assertRaisesRegex(ValueError, "Ambiguous short test name.*first.Samples.*second.Samples"):
                Runner.discover(Path("tests"), Path("."), selection="Samples")

    def testShortSelectionReportsDiscoveryErrorsWithoutSelectingUnrelatedTests(self):
        loader = unittest.TestLoader()
        failed = loader.loadTestsFromName("NonexistentSelectionFixture")
        failures = list(Runner._cases(failed))
        healthy = unittest.FunctionTestCase(lambda: None)
        with patch.object(unittest.TestLoader, "discover", return_value=unittest.TestSuite((*failures, healthy))):
            selected = Runner.discover(Path("tests"), Path("."), selection="Samples")
        assert [case.id() for case in Runner._cases(selected)] == [case.id() for case in failures]

    def testConsoleUsesShortNamesWhileReportsKeepFullIds(self):
        class Samples(unittest.TestCase):
            def testExample(self):
                pass

        case = Samples("testExample")
        output = io.StringIO()
        with patch("sys.stderr", output):
            report = Runner().run(unittest.TestSuite((case,)))
        assert "PASS   Samples.testExample (" in output.getvalue()
        assert case.id() not in output.getvalue()
        assert report["test_ids"] == [case.id()]
        assert Runner._consoleName("root.Samples.testExample (value=3.5)") == "Samples.testExample (value=3.5)"

    def testQuietTerminalUpdatesOneLineAndVerboseShowsEachTest(self):
        class Samples(unittest.TestCase):
            def testOne(self):
                pass

            def testTwo(self):
                pass

        for verbose in (False, True):
            with patch("sys.stderr", io.StringIO()) as output, patch.object(output, "isatty", return_value=True):
                Runner(SimpleNamespace(verbose=verbose)).run(unittest.defaultTestLoader.loadTestsFromTestCase(Samples))
            text = output.getvalue()
            if verbose:
                assert "PASS   Samples.testOne (" in text and "PASS   Samples.testTwo (" in text
                assert "\r" not in text
            else:
                assert text == "\rTests  0/2\rTests  1/2\rTests  2/2"

    def testQualifiedSelectionCannotEscapeDiscoveryScope(self):
        with patch.object(
            unittest.TestLoader, "discover", return_value=unittest.TestSuite((unittest.FunctionTestCase(lambda: None),))
        ):
            with self.assertRaisesRegex(ValueError, "No tests match"):
                Runner.discover(Path("tests"), Path("."), selection="outside.Case.testOne")

    def testWorkerImportFailureRetainsOriginalTraceback(self):
        directory = self.temporaryDirectory()
        (directory / "BrokenWorkerFixture.py").write_text("import MissingWorkerDependencyMarker\n")
        with patch.object(sys, "path", [str(directory), *sys.path]):
            report, _ = Runner._runCase("BrokenWorkerFixture.Sample.testCase", SimpleNamespace(jobs=1))
        assert not report["passed"]
        assert report["tests"] == 1
        assert "MissingWorkerDependencyMarker" in report["errors"][0]["traceback"]


class ArtifactFixtureTests(TestCase):
    def testIndependentDiscoveryExcludesArtifactAndIntegrationCases(self):
        called = []

        class NeedsBuild(ArtifactTestCase):
            def testBuild(self):
                called.append("build")

        class NeedsTools(IntegrationTestCase):
            def testTool(self):
                called.append("integration")

        class NeedsMachine(MachineTestCase):
            def testMachine(self):
                called.append("machine")

        suite = unittest.TestSuite(
            (
                NeedsBuild("testBuild"),
                NeedsTools("testTool"),
                NeedsMachine("testMachine"),
                unittest.FunctionTestCase(lambda: called.append("unit")),
            )
        )
        with patch.object(unittest.TestLoader, "discover", return_value=suite):
            with patch("sys.stderr", new=io.StringIO()):
                report = Runner().run(Runner.discover(Path("tests"), Path("root"), independentOnly=True))
        assert report["passed"]
        assert report["tests"] == 1
        assert called == ["unit"]

    def testMachineFixtureCreatesFreshMachinesAndForwardsExplicitFactorySettings(self):
        fixture = MachineTestCase()
        fixture.artifacts = object()
        expected = [object(), object()]
        assert fixture.requiresCpu
        with patch.object(Machine, "fromArtifacts", side_effect=expected) as factory:
            assert [fixture.createMachine() for _ in range(2)] == expected
        assert factory.call_args_list == [call(fixture.artifacts)] * 2
        custom = Mock()
        assert fixture.createMachine(custom, standard="pal") is custom.fromArtifacts.return_value
        custom.fromArtifacts.assert_called_once_with(fixture.artifacts, standard="pal")

    def testArtifactFixtureReceivesPathsOptionsAndRecordsEvidence(self):
        artifacts = makeArtifacts(self.temporaryDirectory() / "build")
        options = SimpleNamespace(artifacts=artifacts.manifest, value=123)

        class NeedsBuild(ArtifactTestCase):
            def testBuild(self):
                assert self.artifacts.directory == artifacts.directory
                assert self.options is not options
                assert self.options.artifacts == options.artifacts
                assert self.caseName == "NeedsBuild.testBuild"
                assert self.outputDirectory() == artifacts.directory / "tests/NeedsBuild.testBuild"
                self.evidence = dict(value=self.options.value)

        case = NeedsBuild("testBuild")
        with patch("sys.stderr", new=io.StringIO()):
            report = Runner(options).run(unittest.TestSuite((case,)))
        assert report["passed"]
        assert report["evidence"] == {case.id(): dict(value=123)}
        assert not hasattr(options, "case_name")

    def testEmulatorFixtureForwardsTheSelectedRunName(self):
        case = EmulatorTestCase()
        case.artifacts = object()
        case.options = SimpleNamespace(output_name="selected", emulator=None)
        for settings in ({}, {"outputName": "boot"}):
            with patch("Library.TestKit.Emulation.Atari800Emulator.Atari800Emulator.fromArtifacts") as factory:
                case.emulator("ntsc", **settings)
            factory.assert_called_once_with(
                case.artifacts,
                "ntsc",
                outputName=settings.get("outputName"),
                runName="selected",
                caseName="EmulatorTestCase.runTest",
                turbo=False,
                emulator=None,
            )

    def testDuplicateShortNamesUseQualifiedOutputFoldersWithoutChangingOptions(self):
        artifacts = makeArtifacts(self.temporaryDirectory() / "build")
        for runName in (None, "smoke"):
            paths = []

            def record(case):
                paths.append(case.outputDirectory("session"))

            cases = [
                type("Samples", (ArtifactTestCase,), {"__module__": module, "testDirectory": record})("testDirectory")
                for module in ("first", "second")
            ]
            options = SimpleNamespace(artifacts=artifacts.manifest, output_name=runName)
            with self.subTest(runName=runName), patch("sys.stderr", new=io.StringIO()):
                report = Runner(options).run(unittest.TestSuite(cases))
            assert report["passed"] and report["tests"] == 2
            directory = artifacts.outputDirectory(*((runName,) if runName is not None else ()))
            assert paths == [directory / f"{module}.Samples.testDirectory/session" for module in ("first", "second")]
            assert not hasattr(options, "case_name")

    def testMissingArtifactsFailInsteadOfSkipping(self):
        class NeedsBuild(ArtifactTestCase):
            def testBuild(self):
                raise AssertionError("fixture should fail first")

        with patch("sys.stderr", new=io.StringIO()):
            report = Runner().run(unittest.TestSuite((NeedsBuild("testBuild"),)))
        assert not report["passed"]
        assert report["tests"] == 1


class RunnerCliTests(TestCase):
    def setUp(self):

        self.root = self.temporaryDirectory()
        self.artifacts = makeArtifacts(self.root / "bundle")
        self.report = self.artifacts.outputDirectory() / "report.json"
        self.report.parent.mkdir(parents=True)
        self.report.write_text('{"passed": true}')
        source = self.root / "TestKitCliFixture.py"
        # A real module exercises unittest selection and traceback handling.
        source.write_text("""import unittest
from Library.TestKit.Framework.ArtifactTestCase import ArtifactTestCase
calls = []
class Independent(unittest.TestCase):
    def testIndependent(self):
        calls.append("independent")
class NeedsArtifacts(ArtifactTestCase):
    def testArtifacts(self):
        calls.append("artifacts")
class NeedsCpu(NeedsArtifacts):
    requiresCpu = True
""")
        spec = importlib.util.spec_from_file_location("TestKitCliFixture", source)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.calls = self.module.calls

    def testDefaultWorkerCountIsOne(self):
        report = dict(passed=True, tests=1, test_ids=["fixture"])
        with patch.object(Runner, "run", autospec=True, return_value=report) as execute:
            assert self._run("--test", "TestKitCliFixture.Independent", jobs=None) == 0
        assert execute.call_args.args[0].options.jobs == 1

    def testExplicitWorkerCountOverridesTheConfiguredDefault(self):
        report = dict(passed=True, tests=1, test_ids=["fixture"])
        with patch.object(Runner, "run", autospec=True, return_value=report) as execute:
            assert self._run("--test", "TestKitCliFixture.Independent", "--jobs", "4", jobs=2) == 0
        assert execute.call_args.args[0].options.jobs == 4

    def testImportFailureReplacesOldSuccessWithDiagnostics(self):

        (self.root / "BrokenFixture.py").write_text("import NonexistentTestKitModule\n")
        code = self._run("--test", "Independent")
        assert code == 1
        report = json.loads(self.report.read_text())
        assert not report["passed"]
        assert "NonexistentTestKitModule" in report["errors"][0]["traceback"]
        assert self.calls == []

    def testInvalidDirectoryRemovesOldReport(self):
        code = self._run("--directory", str(self.root / "missing"))
        assert code == 2
        assert not self.report.exists()

    def testPreflightPreservesReportAndDoesNotRunTests(self):
        code = self._run("--preflight", "--test", "TestKitCliFixture.Independent")
        assert code == 0
        assert self.report.read_text() == '{"passed": true}'
        assert self.calls == []

    def testOptimizedCliRejectsExecutionAndPreflightBeforeDiscovery(self):
        flags = SimpleNamespace(
            **{name: getattr(sys.flags, name) for name in dir(sys.flags) if not name.startswith("_")}
        )
        flags.optimize = 1
        with patch("Library.TestKit.Framework.Runner.sys.flags", flags), patch.object(
            Runner, "discover", side_effect=AssertionError("discovery called")
        ):
            for arguments in ((), ("--preflight",)):
                with self.subTest(arguments=arguments):
                    assert self._run(*arguments) == 2
        assert self._run("--help", "--test", "TestKitCliFixture.Independent") == 0
        assert self.report.read_text() == '{"passed": true}'
        assert self.calls == []

    def testMissingEmulatorPreflightUsesCliDiagnostics(self):
        from Library.TestKit import Atari800Emulator

        case = EmulatorTestCase("runTest")
        with patch.object(Runner, "discover", return_value=unittest.TestSuite((case,))), patch.object(
            Atari800Emulator, "validateEnvironment", side_effect=FileNotFoundError("emulator missing")
        ), patch("sys.stderr", new=io.StringIO()) as errors, patch.object(
            sys, "argv", ["Runner.py", "--directory", str(self.root), "--preflight"]
        ), patch.object(
            sys, "path", list(sys.path)
        ):
            with self.assertRaises(SystemExit) as failure:
                main()
        assert failure.exception.code == 2
        assert "emulator missing" in errors.getvalue()
        assert "Traceback" not in errors.getvalue()
        assert self.report.read_text() == '{"passed": true}'

    def testPreflightChecksOnlyExplicitCpuRequirements(self):
        from Library.TestKit import Machine

        with patch.object(Machine, "validateEnvironment", side_effect=ValueError("py65 missing")) as cpu:
            assert self._run("--preflight", "--test", "TestKitCliFixture.Independent") == 0
            cpu.assert_not_called()
            assert self._run("--preflight", "--test", "TestKitCliFixture.NeedsArtifacts") == 0
            cpu.assert_not_called()
            assert self._run("--preflight", "--test", "TestKitCliFixture.NeedsCpu") == 2
            cpu.assert_called_once_with()
        assert self.report.read_text() == '{"passed": true}'
        assert self.calls == []

    def testStandaloneHelpNeedsNoDirectoryOrArtifacts(self):
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag), patch.object(sys, "argv", ["Runner.py", flag]), patch(
                "sys.stdout", new=io.StringIO()
            ) as output, patch.object(Runner, "discover", side_effect=AssertionError("discovery called")), patch.object(
                Artifacts, "load", side_effect=AssertionError("artifacts loaded")
            ):
                assert main() is None
                assert "USAGE\n  python3 Runner.py --directory DIR [flags]" in output.getvalue()
                assert "FLAGS\n" in output.getvalue() and "--artifacts PATH" in output.getvalue()
                assert output.getvalue().count("--help") == 1 and "\033" not in output.getvalue()
                assert "Discover and run tests" in output.getvalue()
                assert "Ownership:" not in output.getvalue()
                assert "Dependencies:" not in output.getvalue()

    def testFailedPreflightReportsDiscoveryErrorWithoutRunningHealthyTests(self):
        failed = unittest.TestLoader().loadTestsFromName("NonexistentTestKitModule")
        healthy = self.module.Independent("testIndependent")
        suite = unittest.TestSuite((healthy, failed))
        with patch.object(Runner, "discover", return_value=suite):
            code = self._run("--preflight")
        assert code == 1
        assert self.calls == []
        assert self.report.read_text() == '{"passed": true}'

    def testHelpPreservesReportAndDoesNotRunTests(self):
        for flag in ("--help", "-vh"):
            with self.subTest(flag=flag):
                assert self._run(flag, "--test", "TestKitCliFixture.Independent") == 0
                assert self.report.read_text() == '{"passed": true}'
                assert self.calls == []

    def testExplicitSelectionHonorsIndependentOnly(self):
        assert self._run("--unit-only", "--test", "TestKitCliFixture.NeedsArtifacts") == 2
        assert self.calls == []
        assert not self.report.exists()

    def testIndependentSelectionRunsOnce(self):
        code = self._run("--unit-only", "--test", "TestKitCliFixture.Independent")
        assert code == 0
        assert self.calls == ["independent"]

    def _run(self, *arguments, jobs=1):

        arguments = [
            "Runner.py",
            "--directory",
            str(self.root),
            "--top-level",
            str(self.root),
            "--pattern",
            "*Fixture.py",
            "--artifacts",
            str(self.artifacts.manifest),
            *(("--jobs", str(jobs)) if jobs is not None else ()),
            *arguments,
        ]
        with patch.dict(sys.modules, {self.module.__name__: self.module}):
            with patch.object(sys, "argv", arguments), patch.object(sys, "path", list(sys.path)):
                with patch("sys.stderr", new=io.StringIO()), patch("sys.stdout", new=io.StringIO()):
                    try:
                        main()
                    except SystemExit as error:
                        return error.code
        return 0

    def testInheritedArgumentHookRegistersOnceForSiblingCases(self):
        self.module.calls = self.calls
        exec(
            """
class Configured(ArtifactTestCase):
    @staticmethod
    def configureArguments(parser):
        parser.add_argument("--shared-setting", type=int, default=1)
class First(Configured):
    def testFirst(self):
        calls.append(self.options.shared_setting)
class Second(Configured):
    def testSecond(self):
        calls.append(self.options.shared_setting)
""",
            self.module.__dict__,
        )
        assert self._run("--test", "TestKitCliFixture", "--shared-setting", "7") == 0
        assert self.calls.count(7) == 2
