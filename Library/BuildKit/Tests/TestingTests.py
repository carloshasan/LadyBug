"""TestingTests.py
LadyBug build tests

Verify the independent test entry-point contract.

Ownership: Build-to-test process boundary tests.
Dependencies: unittest and mocked subprocess calls.
"""

from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from Library.BuildKit.Operations import Testing
from Library.TestKit import TestCase
from Library.TestKit.Framework.Fixtures import makeArtifacts


class TestingTests(TestCase):

    def testSuiteWorkerDefaultIsConfigurableAndPrecedesOverrides(self):
        root = self.temporaryDirectory()
        default = Testing.command(Testing.TestSuite(root), root)
        assert default[default.index("--jobs") + 1] == "1"
        command = Testing.command(Testing.TestSuite(root, jobs=2), root, ("--jobs", "4"))
        assert command[command.index("--jobs") + 1] == "2"
        assert command[-2:] == ["--jobs", "4"]
        for jobs in (0, -1, True, "2"):
            with self.subTest(jobs=jobs), self.assertRaisesRegex(ValueError, "positive integer"):
                Testing.TestSuite(Path("Tests"), jobs=jobs)

    def testMissingTestDirectoryIsRejected(self):
        directory = self.temporaryDirectory()
        with self.assertRaisesRegex(ValueError, "Test directory not found"):
            Testing.validate(Testing.TestSuite(directory / "missing"), directory)

    def testPreflightDoesNotRequireArtifacts(self):
        root = self.temporaryDirectory()
        with patch("Library.BuildKit.Operations.Testing.Commands.run") as command:
            Testing.validate(Testing.TestSuite(root), root)
        assert command.call_args.args[0][-1] == "--preflight"

    def testFailedPreflightClearsOnlyTheRequestedRun(self):
        root = self.temporaryDirectory()
        artifacts = makeArtifacts(root / "build")
        report = artifacts.outputDirectory("smoke") / "report.json"
        report.parent.mkdir(parents=True)
        log = report.with_suffix(".log")
        log.write_text("previous log")
        other = artifacts.outputDirectory() / "report.json"
        for path in (report, other):
            path.write_text('{"passed": true}')
        suite = Testing.TestSuite(root)
        args = ("--output-name", "smoke")
        with patch.object(Testing.Commands, "run", side_effect=Testing.Commands.CommandError("missing tool")):
            with self.assertRaises(Testing.Commands.CommandError):
                Testing.run(suite, root, artifacts.manifest, (*args, "--preflight"))
            assert report.is_file() and log.read_text() == "previous log"
            with self.assertRaises(Testing.Commands.CommandError):
                Testing.run(suite, root, artifacts.manifest, args)
        assert not report.exists()
        assert log.read_text().strip() == "missing tool"
        assert other.is_file()

    def testExplicitPreflightLeavesBothReportsIntact(self):
        root = self.temporaryDirectory()
        artifacts = makeArtifacts(root / "build")
        directory = artifacts.outputDirectory()
        directory.mkdir()
        report, log = directory / "report.json", directory / "report.log"
        report.write_text("{}")
        log.write_text("previous results")
        with patch.object(Testing.Commands, "run") as command:
            Testing.run(Testing.TestSuite(root), root, artifacts.manifest, ("--preflight",))
        command.assert_called_once()
        assert command.call_args.kwargs.get("log") is None
        assert report.read_text() == "{}" and log.read_text() == "previous results"

    def testRunPassesManifestToTheIndependentRunner(self):
        root = self.temporaryDirectory()
        artifacts = makeArtifacts(root / "build")
        for arguments in ((), ("--output-name", "smoke", "-v")):
            with self.subTest(arguments=arguments), patch(
                "Library.BuildKit.Operations.Testing.Commands.run"
            ) as preflight, patch.object(Testing, "_runTests") as command:
                command.return_value.returncode = 0
                Testing.run(Testing.TestSuite(root), root, artifacts.manifest, arguments)
            assert preflight.call_args.args[0][-1] == "--preflight"
            assert command.call_args.args[0][-2:] == ["--artifacts", str(artifacts.manifest)]
            assert all(arg in command.call_args.args[0] for arg in arguments)


class TestRuleTests(TestCase):

    def testTestRuleRejectsAnExecutableFromAnotherArtifactBundle(self):
        from Library.BuildKit.Operations.Transformations import RunTests
        from Library.BuildKit.Builder.Executor import BuildContext
        from Library.BuildKit.Builder.Output import Layout

        root = self.temporaryDirectory()
        paths = Layout(root, "sample")
        rule = RunTests(suite=Testing.TestSuite(root))
        rule_inputs = rule.input_type(executable=root / "other.xex")
        with self.assertRaisesRegex(ValueError, "must match this build's artifact bundle"):
            rule.validate(rule_inputs, BuildContext(root, paths))

    def testTestRuleDelegatesToTestKitWithTheBoundSuiteAndArguments(self):
        from Library.BuildKit.Operations.Transformations import RunTests
        from Library.BuildKit.Builder.Executor import BuildContext
        from Library.BuildKit.Builder.Output import Layout

        root = self.temporaryDirectory()
        paths = Layout(root, "sample")
        paths.prepare()
        paths.artifact_manifest.write_text("{}")
        suite = Testing.TestSuite(root)
        rule = RunTests(suite=suite)
        rule_inputs = rule.input_type(executable=paths.executable)
        context = BuildContext(root, paths, ("--test", "Example"))
        with patch.object(Testing, "run") as run:
            assert rule.transform(rule_inputs, replace(context, name="test")) == paths.artifact_manifest
        run.assert_called_once_with(suite, root, paths.artifact_manifest, context.arguments)

    def testEmulatorRuleUsesItsBoundExecutableAndEmulator(self):
        from Library.BuildKit.Operations.Transformations import RunEmulator
        from Library.BuildKit.Builder.Executor import BuildContext
        from Library.BuildKit.Toolchain.Emulator import Emulator
        from Library.BuildKit.Builder.Output import Layout

        root = self.temporaryDirectory()
        paths = Layout(root, "sample")
        rule = RunEmulator(emulator=Emulator("atari800"))
        rule_inputs = rule.input_type(executable=paths.executable)
        with patch.object(Emulator, "run") as run:
            assert rule.transform(rule_inputs, replace(BuildContext(root, paths), name="run")) == 0
        run.assert_called_once_with(paths.executable)
