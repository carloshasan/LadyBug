"""CompilationTests.py
LadyBug build tests

Verify compiler metadata exports and their order relative to storage processing.

Ownership: Generic compilation export contracts.
Dependencies: Synthetic Swift8 assembly and mocked external tools.
"""

import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from Library.BuildKit import BindStorage, ExportFieldMetadata, Swift8Compiler
from Library.BuildKit.Builder.Cache import Cache
from Library.BuildKit.Builder.Executor import BuildContext, resolve_paths
from Library.BuildKit.Builder.Nodes import Files
from Library.BuildKit.Builder.Metadata import Metadata
from Library.BuildKit.Builder.Output import Layout
from Library.BuildKit.Operations.Transformations import Swift8Compile
from Library.BuildKit.Toolchain import Swift8
from Library.BuildKit.Toolchain.Swift8 import declared_fields
from Library.TestKit import TestCase


class CompilationTests(TestCase):

    def testInvocationEnvironmentPreservesTheReusableCompiler(self):
        compiler = Swift8Compiler(executable="custom-swift8", runtime=Path("runtime"))
        rule = Swift8Compile(compiler=compiler, environment={"SWIFT8": "local"})
        with patch.dict("os.environ", {"SWIFT8": "global"}):
            assert rule.effective_environment()["SWIFT8"] == "local"
            assert Swift8Compile(compiler=compiler).effective_environment()["SWIFT8"] == "global"
        assert rule.environment == {"SWIFT8": "local"}
        assert compiler == Swift8Compiler(executable="custom-swift8", runtime=Path("runtime"))

    def testInvalidZeroPageBudgetsAreRejected(self):
        for budget in (-1, 257, True, 1.5, "128"):
            with self.subTest(budget=budget), self.assertRaisesRegex(ValueError, "0 to 256"):
                Swift8Compile(zero_page_budget=budget)

    def testZeroPageBudgetIsACacheSetting(self):
        root = self.temporaryDirectory()
        cache = Cache(Layout(root, "sample"))
        inputs = Swift8Compile.Inputs(Files(root))
        with patch.object(Swift8, "find_runtime", return_value=root):
            metadata = Swift8Compiler().dependencies()
        assert set(dict(metadata.environment)) == {"PATH", "SWIFT8", "SWIFT8_RUNTIME"}
        signatures = {cache.signature(Swift8Compile(zero_page_budget=n), inputs, metadata) for n in (None, 0, 228)}
        assert len(signatures) == 3

    def testAssemblyProcessorOutputsUseTheStageDirectory(self):
        def processor(source, reports):
            return source

        compiler, assembler = Mock(), Mock()
        compiler.dependencies.return_value = Metadata()
        assembler.dependencies.return_value = Metadata()
        rule = Swift8Compile(compiler=compiler, assembler=assembler, assembly_processor=processor)
        root = self.temporaryDirectory()
        context = replace(BuildContext(root, Layout(root / "output", "sample")), name="assembly")
        assert rule.metadata(rule.Inputs(Files(root)), context).outputs == (context.directory,)
        compiler.dependencies.assert_called_once()
        assembler.dependencies.assert_called_once()

    def testCompilerTracksSwiftSourcesAndOnlyExplicitAssembly(self):
        root = self.temporaryDirectory()
        tree = root / "Sources"
        tree.mkdir()
        backend, leaf = tree / "Backend.s", tree / "Leaf.s"
        backend.write_text('.include "Leaf.s"')
        leaf.write_text("rts")
        source = tree / "Program.swift8"
        source.touch()
        rule = Swift8Compile(assembly_includes=(backend,))
        context = BuildContext(root, Layout(root / "output", "sample"), name="compile")
        cache = Cache(context.paths)
        inputs = rule.Inputs(Files(tree))

        def snapshot():
            return cache.snapshot(cache.metadata(rule, inputs, context).inputs)

        with patch.object(Swift8Compiler, "dependencies", return_value=Metadata()), patch.object(
            type(rule.assembler), "dependencies", return_value=Metadata()
        ):
            metadata = cache.metadata(rule, inputs, context)
            assert metadata.inventory == (source,)
            assert metadata.environment == ()
            first = snapshot()
            assert str(source) in first and str(backend) in first
            leaf.write_text("nop")
            assert snapshot() == first
            extra = tree / "Extra.swift8"
            extra.touch()
            assert str(extra) in snapshot()
            extra.unlink()
            assert snapshot() == first
            backend.write_text("rts")
            assert snapshot() != first

    def testCaptureSelectsDeclaredFieldsOnly(self):
        assembly = "; === STRUCT OldActor: one slot ===\nOldActor__x: .res 1\n; === STRUCT OtherLayer: one slot ===\nOtherLayer__y: .res 2\n; === HAND-WRITTEN ===\ntemporary: .res 3\n"
        assert declared_fields(assembly, {"OldActor"}) == {"OldActor__x": 1}
        with self.assertRaisesRegex(ValueError, "No declared fields"):
            declared_fields(assembly, {"MissingActor"})

    def testFieldExportUsesConfiguredSourcesAndPreservesAssembly(self):
        root = self.temporaryDirectory()
        sources = root / "Model"
        sources.mkdir()
        (sources / "Example.swift8").write_text("")
        source = root / "program.s"
        original = "; === STRUCT Example: one slot ===\nExample__x: .res 1\n"
        source.write_text(original)
        export = ExportFieldMetadata(sources=sources)
        export.validate()
        assert export(source, root / "reports") is None
        assert source.read_text() == original
        assert json.loads((root / "reports/field-sizes.json").read_text()) == {"Example__x": 1}

    def testExportsRunBeforeStorageProcessing(self):
        root = self.temporaryDirectory()
        (root / "Actor.swift8").write_text("")
        destination = root / "work/program.s"
        reports = root / "reports"
        order = []
        export = Mock(report_filenames=(), side_effect=lambda source, path: order.append(("export", source, path)))

        def process(source, path):
            order.append(("process", source, path))
            return source

        processor = Mock(report_filenames=(), side_effect=process)
        stage = Swift8Compile(assembly_processor=processor, exports=(export,), assembler=Mock())
        stage_inputs = stage.input_type(sources=Files(root))
        paths = Layout(root, "program")
        destination = paths.work / "assembly/program.sim"
        reports = destination.parent
        with patch("Library.BuildKit.Operations.Transformations.Swift8.find_runtime", return_value=root), patch(
            "Library.BuildKit.Operations.Transformations.Swift8.compile", return_value=destination
        ):
            context = replace(BuildContext(root, paths), name="assembly")
            stage.validate(stage_inputs, context)
            result = stage.transform(stage_inputs, context)
        assert result.sources == (destination,)
        assert result.include_directories == (root,)
        assert order == [("export", destination, reports), ("process", destination, reports)]
        export.validate.assert_called_once_with()
        processor.validate.assert_called_once_with()

    def testExportValidationAndRelativePaths(self):
        root = self.temporaryDirectory()
        export = Mock()
        export.validate.side_effect = ValueError("Invalid export")
        stage = Swift8Compile(exports=(export,), compiler=Mock(), assembler=Mock())
        stage_inputs = stage.input_type(sources=Files(root))
        (root / "Actor.swift8").write_text("")
        with self.assertRaisesRegex(ValueError, "Invalid export"):
            stage.validate(stage_inputs, BuildContext(root, Layout(root, "program")))
        assert resolve_paths(ExportFieldMetadata(Path("Model")), root).sources == root / "Model"

    def testConflictingExportReportsAreRejectedBeforeCompilation(self):
        root = self.temporaryDirectory()
        (root / "Actor.swift8").write_text("")
        stage = Swift8Compile(
            exports=(ExportFieldMetadata(root), ExportFieldMetadata(root)), compiler=Mock(), assembler=Mock()
        )
        stage_inputs = stage.input_type(sources=Files(root))
        with self.assertRaisesRegex(ValueError, "Conflicting metadata export report"):
            stage.validate(stage_inputs, replace(BuildContext(root, Layout(root, "program")), name="assembly"))
        assert not (root / "work").exists()

    def testCompilerVerbosityIsOptIn(self):
        root = self.temporaryDirectory()
        (root / "Actor.swift8").touch()
        stage = Swift8Compile(compiler=Mock(), assembler=Mock())
        inputs = stage.Inputs(Files(root))
        context = BuildContext(root, Layout(root / ".build", "sample"), name="compile")
        with self.assertRaisesRegex(ValueError, "Unknown compiler option"):
            stage.validate(inputs, replace(context, arguments=("--unknown",)))
        for arguments in ((), ("-v",), ("--verbose",)):
            with patch.object(Swift8, "find_runtime", return_value=root), patch.object(Swift8.Commands, "run") as run:
                invocation = replace(context, arguments=arguments)
                stage.validate(inputs, invocation)
                stage.transform(inputs, invocation)
                assert ("--verbose" in run.call_args.args[0]) == bool(arguments)
                assert run.call_args.kwargs["stream"] == bool(arguments)

    def testAssemblyOnlyCompileDiscardsUnusedSimulatorConfiguration(self):
        destination = self.temporaryDirectory() / "program.sim"
        configuration = destination.with_suffix(".cfg")
        source = destination.with_suffix(".s")

        def emit(command, **options):
            assert "--zero-page-budget" not in command and "-Z" not in command
            configuration.write_text("unused simulator layout")
            source.write_text("generated assembly")

        with patch.object(Swift8.Commands, "run", side_effect=emit):
            assert Swift8.compile((), destination, compiler="swift8") == source
        assert source.read_text() == "generated assembly"
        assert not configuration.exists()

    def testCompilePassesTheConfiguredZeroPageBudget(self):
        root = self.temporaryDirectory()
        (root / "Actor.swift8").touch()
        context = BuildContext(root, Layout(root / ".build", "sample"), name="compile")
        for budget in (0, 128, 228, 256):
            stage = Swift8Compile(zero_page_budget=budget, assembler=Mock())
            with self.subTest(budget=budget), patch.object(Swift8, "find_runtime", return_value=root), patch.object(
                Swift8.Commands, "run"
            ) as run:
                stage.transform(stage.Inputs(Files(root)), context)
                command = run.call_args.args[0]
                assert command.count("--zero-page-budget") == 1
                assert command[command.index("--zero-page-budget") + 1] == str(budget)
                assert "--zero-page" not in command and "-S" in command

    def testFailedCompileKeepsConfigurationForDiagnostics(self):
        destination = self.temporaryDirectory() / "program.sim"
        configuration = destination.with_suffix(".cfg")
        configuration.write_text("diagnostic configuration")
        with patch.object(Swift8.Commands, "run", side_effect=RuntimeError("compile failed")):
            with self.assertRaisesRegex(RuntimeError, "compile failed"):
                Swift8.compile((), destination, compiler="swift8")
        assert configuration.read_text() == "diagnostic configuration"

    def testStorageReportMustBeALocalJsonFilename(self):
        for name in (None, "", "../sizes.json", "sizes.txt"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "JSON filename"):
                BindStorage(layout=Path("State.s"), report=name)

    def testInvalidStorageDeclarationsFailPreflightWithoutChangingInputs(self):
        root = self.temporaryDirectory()
        storage = root / "State.s"
        source = root / "program.s"
        source.write_text("Example__field: .res 2\n")
        original = source.read_bytes()
        bindings = BindStorage(layout=storage, report="sample.json")
        for contents in ("; no compiler-owned declarations\n", "Example__field:\n.res 2 ; compiler-owned\n" * 2):
            storage.write_text(contents)
            for operation in (bindings.validate, lambda: bindings(source, root / "reports")):
                with self.subTest(contents=contents), self.assertRaisesRegex(ValueError, "unique compiler-owned"):
                    operation()
                assert storage.read_text() == contents
                assert source.read_bytes() == original
                assert not (root / "reports").exists()

    def testBindsStorageAndReportsReservations(self):
        root = self.temporaryDirectory()
        storage = root / "State.s"
        storage.write_text("Example__field:\n        .res 2 ; compiler-owned\n")
        source = root / "program.s"
        source.write_text("Example__field: .res 2\n")
        bindings = BindStorage(layout=storage, report="sample.json")
        bindings.validate()
        assert bindings.report_filenames == ("sample.json",)
        assert bindings(source, root / "reports") == source
        assert "Example__field: .res" not in source.read_text()
        assert '.assert 2 = 2, error, "Example__field reservation size"' in source.read_text()
        report = root / "reports/sample.json"
        assert json.loads(report.read_text()) == {"Example__field": 2}
        assert not (root / "reports/field-sizes.json").exists()
