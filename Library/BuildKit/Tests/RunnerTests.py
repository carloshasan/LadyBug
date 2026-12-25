"""RunnerTests.py
LadyBug build tests

Verify arbitrary named-build dispatch without transformation execution.

Ownership: Generic CLI selection, argument forwarding and help behavior.
Dependencies: Temporary project roots and mocked project execution.
"""

import io
import os
from dataclasses import dataclass, replace
from unittest.mock import patch

from Library.BuildKit.Builder import Output, Runner
from Library.BuildKit.Builder.Builds import Build, Graph
from Library.BuildKit.Builder.Nodes import Files, Ref
from Library.BuildKit.Toolchain import Commands
from Library.TestKit import TestCase


@dataclass(frozen=True)
class Action:
    description = "Perform sample work"

    @dataclass(frozen=True)
    class Inputs:
        pass

    input_type = Inputs
    output_type = int

    def validate(self, inputs, context):
        pass

    def transform(self, inputs, context):
        return 0


class RunnerTests(TestCase):

    def setUp(self):
        self.root = self.temporaryDirectory()
        self.project = Graph(
            name="sample", root=self.root, builds=(Build("objects", Action(), {}), Build("test", Action(), {}))
        )

    def testNoArgumentsAndRootHelpShowTheSameBuildList(self):
        outputs = []
        with patch("Library.BuildKit.Builder.Executor.execute") as execute:
            for arguments in (["build.py"], ["build.py", "--help"]):
                capture = io.StringIO()
                with patch("sys.argv", arguments), patch("sys.stdout", capture):
                    assert Runner.run(self.project) is None
                outputs.append(capture.getvalue())
            execute.assert_not_called()
        assert outputs[0] == outputs[1]
        text = outputs[0]
        assert "\033" not in text
        assert "USAGE\n  python3 build.py <command> [flags]" in text
        assert "CORE COMMANDS" in text and "ADDITIONAL COMMANDS" not in text
        assert "EXAMPLES\n  $ python3 build.py graph" in text
        assert "LEARN MORE" in text and "python3 build.py <command> --help" in text
        lines = text.splitlines()
        command = next(line for line in lines if line.startswith("  objects:"))
        option = next(line for line in lines if line.startswith("  --output DIR "))
        assert command.index("Perform") == option.index("Output")

    def testTerminalHelpHighlightsOnlyHeadingsUnlessColorDisabled(self):
        graph = replace(self.project, commands=("objects",))
        titles = ["USAGE", "CORE COMMANDS", "ADDITIONAL COMMANDS", "FLAGS", "EXAMPLES", "LEARN MORE"]
        for disable in ("", "1"):
            capture = io.StringIO()
            with patch("sys.argv", ["build.py"]), patch("sys.stdout", capture), patch.object(
                capture, "isatty", return_value=True
            ), patch.dict(os.environ, TERM="xterm", NO_COLOR=disable):
                Runner.run(graph)
            colored = [line for line in capture.getvalue().splitlines() if "\033" in line]
            assert colored == ([] if disable else [f"\033[97m{title}\033[0m" for title in titles])

    def testUnknownOptionsWithoutACommandFailBeforeExecution(self):
        for arguments in (("--unknown",), ("--help", "--unknown")):
            with self.subTest(arguments=arguments), patch("sys.argv", ["build.py", *arguments]), patch(
                "sys.stderr", io.StringIO()
            ) as errors, patch("Library.BuildKit.Builder.Executor.execute") as execute:
                with self.assertRaises(SystemExit) as failure:
                    Runner.run(self.project)
                assert failure.exception.code == 2
                assert "unrecognized arguments: --unknown" in errors.getvalue()
                execute.assert_not_called()
        assert not (self.root / ".build").exists()

    def testCommandsReportStageAndTotalTime(self):
        def execute(*args, **options):
            options["on_completed"]("objects", 1.25)
            return self.root / "result.bin"

        for name in ("objects", "graph", "clean"):
            with self.subTest(name=name), patch("sys.argv", ["build.py", name]), patch(
                "sys.stdout", io.StringIO()
            ) as output, patch("Library.BuildKit.Builder.Runner.time.perf_counter", side_effect=(10.0, 12.5)), patch(
                "Library.BuildKit.Builder.Executor.execute", side_effect=execute
            ), patch.object(
                Runner, "_show_graph"
            ), patch.object(
                Output.Layout, "clean", return_value=False
            ):
                Runner.run(self.project)
            text = output.getvalue()
            assert text.endswith("Elapsed: 2.50s\n")
            assert text.count("Elapsed:") == 1
            if name == "objects":
                assert "✓ Perform sample work" in text and "1.25s" in text
                assert f"Output: {self.root / 'result.bin'}" in text
            else:
                assert "✓ " not in text

    def testBuildSummaryDistinguishesFreshAndCachedArtifacts(self):
        project = replace(self.project, result=Ref("objects"), artifact="sample.xex")
        output = self.root / ".build" / "sample" / "sample.xex"
        output.parent.mkdir(parents=True)
        output.write_bytes(bytes(1234))
        for cached in (False, True):

            def execute(*args, **options):
                if not cached:
                    options["on_completed"]("objects", 1.25)
                return output

            with patch("sys.argv", ["build.py", "objects"]), patch("sys.stdout", io.StringIO()) as capture, patch(
                "Library.BuildKit.Builder.Executor.execute", side_effect=execute
            ):
                Runner.run(project)
            text = capture.getvalue()
            assert "1,234 bytes" in text and "\033" not in text
            assert ("Up to date" in text) == cached
            assert ("✓ Perform sample work" in text) != cached

    def testVerboseTraceShowsToolSelectionOnceAndKeepsNormalCachePolicy(self):
        tool = self.root / "tool with spaces"
        tool.symlink_to("/bin/echo")

        def execute(*args, **options):
            assert options["arguments"] == () and not options["rebuild"]
            for _ in range(2):
                Commands.run([tool, "input file", "-o", "output"])
            options["on_completed"]("objects", 0.1)

        for flag in ("-v", "--verbose"):
            with patch("sys.argv", ["build.py", "objects", flag]), patch("sys.stdout", io.StringIO()) as output, patch(
                "Library.BuildKit.Builder.Executor.execute", side_effect=execute
            ):
                Runner.run(self.project)
            text = output.getvalue()
            assert text.count(f"$ '{tool}' 'input file' -o output") == 1
            assert text.index("$ ") < text.index("✓ ")
            assert "TOOLS" not in text
        with patch("sys.stdout", io.StringIO()) as quiet:
            Commands.run([tool, "quiet"])
        assert not quiet.getvalue()

    def testHelpNeverReportsTiming(self):
        for arguments in ((), ("--help",), ("objects", "--help"), ("graph", "--help"), ("clean", "--help")):
            with self.subTest(arguments=arguments), patch("sys.argv", ["build.py", *arguments]), patch(
                "sys.stdout", io.StringIO()
            ) as output, patch("Library.BuildKit.Builder.Executor.execute", return_value=None):
                Runner.run(self.project)
            if len(arguments) == 2:
                text = output.getvalue()
                assert f"USAGE\n  python3 build.py {arguments[0]} [flags]" in text
                assert "CORE COMMANDS" not in text
                assert ("--build" in text) == (arguments[0] == "objects")
                assert ("--output" in text) == (arguments[0] != "graph")
            assert "Elapsed:" not in output.getvalue()
            assert "✓ " not in output.getvalue()

    def testCommandDescriptionsComeFromRuleInstances(self):
        graph = replace(self.project, builds=(Build("inline", Action()), Build("named", Action())))
        capture = io.StringIO()
        with patch("sys.argv", ["build.py"]), patch("sys.stdout", capture):
            Runner.run(graph)
        lines = capture.getvalue().splitlines()
        assert any(line.split() == ["inline:", "Perform", "sample", "work"] for line in lines)
        assert any(line.split() == ["named:", "Perform", "sample", "work"] for line in lines)
        assert any(line.split() == ["clean:", "Remove", "managed", "output"] for line in lines)

    def testDeclarationGroupsCommandsWithoutChangingDispatch(self):
        graph = replace(self.project, commands=("objects",))
        capture = io.StringIO()
        with patch("sys.argv", ["build.py"]), patch("sys.stdout", capture):
            Runner.run(graph)
        main, additional = capture.getvalue().split("ADDITIONAL COMMANDS", 1)
        assert "objects" in main and "graph" in main and "clean" in main
        assert "  test:" not in main and "  test:" in additional
        with patch("sys.argv", ["build.py", "test"]), patch("sys.stdout", io.StringIO()), patch(
            "Library.BuildKit.Builder.Executor.execute", return_value=0
        ) as execute:
            assert Runner.run(graph) == 0
        assert execute.call_args.args[2] == "test"

    def testCommandGroupsRejectUnknownAndDuplicateBuildNames(self):
        for names in (("missing",), ("test", "test")):
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, "unique generated"):
                replace(self.project, commands=names)

    def testGraphFormatsInlineRulesWithoutInventingFilesOrReuse(self):
        capture = io.StringIO()
        with patch("sys.argv", ["build.py", "graph"]), patch("sys.stdout", capture), patch(
            "Library.BuildKit.Builder.Executor.execute", side_effect=AssertionError("build executed")
        ):
            Runner.run(self.project)
        text = capture.getvalue()
        assert text.startswith("Dependencies:\n")
        assert "LadyBug BuildKit" not in text and "Project:" not in text
        assert "Dependencies:" in text
        assert "Inputs:" not in text and "Reuses existing" not in text
        assert "Target:" not in text
        assert "Output:" not in text
        rows = [tuple(part.strip() for part in line.split("→")) for line in text.splitlines() if "→" in line]
        assert rows == [("(literal inputs)", "Action", "objects"), ("(literal inputs)", "Action", "test")]
        assert not (self.root / ".build").exists()

    def testCleanUsesOnlySelectedOutputWithoutExecutingBuildsOrTools(self):
        default = Output.Layout(self.root / ".build/sample", "sample")
        selected = Output.Layout(self.root / ".build/selected", "sample")
        for paths in (default, selected):
            paths.prepare()
            paths.executable.write_bytes(b"artifact")
        with patch("sys.argv", ["build.py", "clean", "--output", str(selected.directory)]), patch(
            "Library.BuildKit.Builder.Executor.execute", side_effect=AssertionError("build executed")
        ), patch.object(Commands, "require_executable", side_effect=AssertionError("tool checked")):
            assert Runner.run(self.project) is None
        assert not selected.directory.exists()
        assert default.executable.read_bytes() == b"artifact"

    def testCleanHelpAndInvalidOptionsNeverDeleteOutput(self):
        paths = Output.Layout(self.root / ".build/sample", "sample")
        paths.prepare()
        paths.executable.write_bytes(b"artifact")
        for options in (("--help",), ("--build",), ("--unknown",)):
            with self.subTest(options=options), patch("sys.argv", ["build.py", "clean", *options]), patch(
                "sys.stdout", io.StringIO()
            ), patch("sys.stderr", io.StringIO()), patch.object(Output.Layout, "clean") as clean:
                if options == ("--help",):
                    assert Runner.run(self.project) is None
                else:
                    with self.assertRaises(SystemExit) as error:
                        Runner.run(self.project)
                    assert error.exception.code == 2
                clean.assert_not_called()
            assert paths.executable.read_bytes() == b"artifact"

    def testCleanAcceptsRecordedArtifactFromEarlierVersion(self):
        previous = Output.Layout(self.root / ".build/sample", "sample", "sample.xex")
        previous.prepare()
        previous.executable.write_bytes(b"previous build")
        graph = replace(self.project, artifact="sample-1.1.xex", result=Ref("objects"))
        with patch("sys.argv", ["build.py", "clean"]), patch("sys.stdout", io.StringIO()):
            assert Runner.run(graph) is None
        assert not previous.directory.exists()

    def testCleanRejectsOutputOutsideRootOrOverlappingInputs(self):
        source = self.root / ".build/source"
        graph = replace(self.project, nodes=dict(source=Files(source)))
        for directory in (self.root, self.root / "dist", source):
            with self.subTest(directory=directory), patch(
                "sys.argv", ["build.py", "clean", "--output", str(directory)]
            ), patch("sys.stderr", io.StringIO()), patch.object(Output.Layout, "clean") as clean:
                with self.assertRaises(SystemExit) as error:
                    Runner.run(graph)
                assert error.exception.code == 2
                clean.assert_not_called()

    def testReservedCleanBuildNameIsRejected(self):
        graph = replace(self.project, builds=(Build("clean", Action()),))
        with patch("sys.argv", ["build.py", "clean"]), patch("sys.stderr", io.StringIO()) as capture, patch.object(
            Output.Layout, "clean"
        ) as clean:
            with self.assertRaises(SystemExit) as error:
                Runner.run(graph)
        assert error.exception.code == 2
        assert "reserved for cleanup" in capture.getvalue()
        clean.assert_not_called()

    def testAnyNamedBuildCanBeSelected(self):
        for name in ("objects", "test"):
            with self.subTest(name=name), patch("sys.argv", ["build.py", name]), patch(
                "Library.BuildKit.Builder.Executor.execute", return_value=0
            ) as execute:
                assert Runner.run(self.project) == 0
            assert execute.call_args.args[2] == name

    def testArgumentsAndRebuildPolicyAreForwardedGenerically(self):
        with patch("sys.argv", ["build.py", "test", "--build", "--jobs", "2", "--test", "Example"]), patch(
            "Library.BuildKit.Builder.Executor.execute", return_value=0
        ) as execute:
            Runner.run(self.project)
        assert execute.call_args.kwargs["arguments"] == ("--jobs", "2", "--test", "Example")
        assert execute.call_args.kwargs["rebuild"] is True

    def testExpectedToolFailureUsesConciseCommandDiagnostics(self):
        with patch("sys.argv", ["build.py", "objects"]), patch(
            "Library.BuildKit.Builder.Executor.execute", side_effect=Commands.CommandError("compiler failed")
        ), patch("sys.stderr", io.StringIO()) as capture:
            with self.assertRaises(SystemExit) as error:
                Runner.run(self.project)
        assert error.exception.code == 2
        assert "compiler failed" in capture.getvalue()
        assert "Traceback" not in capture.getvalue()

    def testUnexpectedRuntimeErrorsRemainVisibleForDebugging(self):
        with patch("sys.argv", ["build.py", "objects"]), patch(
            "Library.BuildKit.Builder.Executor.execute", side_effect=RuntimeError("programming bug")
        ), self.assertRaisesRegex(RuntimeError, "programming bug"):
            Runner.run(self.project)

    def testReservedGraphBuildNameIsRejectedAtTheCliBoundary(self):
        graph = replace(self.project, builds=(Build("graph", Action()),))
        with patch("sys.argv", ["build.py", "graph"]), patch("sys.stderr", io.StringIO()) as capture, patch(
            "Library.BuildKit.Builder.Runner._show_graph"
        ) as show:
            with self.assertRaises(SystemExit) as error:
                Runner.run(graph)
        assert error.exception.code == 2
        assert "reserved for inspection" in capture.getvalue()
        show.assert_not_called()

    def testGraphErrorsUseTheNormalCommandDiagnostic(self):
        with patch("sys.argv", ["build.py", "graph"]), patch(
            "Library.BuildKit.Builder.Runner._show_graph", side_effect=ValueError("Unknown graph input")
        ), patch("sys.stderr", io.StringIO()) as capture:
            with self.assertRaises(SystemExit) as error:
                Runner.run(self.project)
        assert error.exception.code == 2
        assert "Unknown graph input" in capture.getvalue()
        assert "Traceback" not in capture.getvalue()

    def testUnknownBuildFailsBeforeExecution(self):
        with patch("sys.argv", ["build.py", "missing"]), patch("sys.stderr", io.StringIO()) as capture, patch(
            "Library.BuildKit.Builder.Executor.execute"
        ) as execute:
            with self.assertRaises(SystemExit) as error:
                Runner.run(self.project)
        assert error.exception.code == 2
        assert "Unknown build" in capture.getvalue()
        execute.assert_not_called()

    def testBuildHelpDelegatesWithoutRunningTheGraph(self):
        for flag in ("--help", "-vh"):
            with patch("sys.argv", ["build.py", "test", flag]), patch("sys.stdout", io.StringIO()), patch(
                "Library.BuildKit.Builder.Executor.execute", return_value=None
            ) as execute:
                assert Runner.run(self.project) is None
            assert execute.call_args.kwargs["help_only"] is True
            assert execute.call_args.kwargs["arguments"] == ("--help",)
