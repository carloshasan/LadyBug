"""ExecutorLifecycleTests.py
LadyBug build tests

Verify generic build selection, path protection and publication boundaries.

Ownership: Graph lifecycle contracts independent of tool-specific operations.
Dependencies: Temporary managed output and small dataclass transformations.
"""

import io
from collections import UserDict, UserList
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch

from Library.BuildKit import LabeledRanges, TestSuite
from Library.BuildKit.Builder import Executor, Output
from Library.BuildKit.Builder.Builds import Build, Graph
from Library.BuildKit.Builder.Metadata import Metadata
from Library.BuildKit.Builder.Nodes import Files, Ref
from Library.BuildKit.Operations.Transformations import (
    Ca65Assemble,
    CompressAssemblyAssets,
    Ld65Link,
    ObjectFiles,
    PreparedAssembly,
    RunTests,
    Swift8Compile,
)
from Library.BuildKit.Tests.Fixtures import sampleLayout
from Library.TestKit import TestCase


@dataclass(frozen=True)
class Candidate:

    @dataclass(frozen=True)
    class Inputs:
        source: Files

    input_type = Inputs
    output_type = Path

    def validate(self, inputs, context):
        if inputs.source is not None:
            inputs.source.validate()

    def metadata(self, inputs, context):
        return Metadata(outputs=(context.directory,))

    def transform(self, inputs, context):
        context.directory.mkdir(parents=True, exist_ok=True)
        output = context.directory / "artifact.bin"
        output.write_bytes(b"candidate")
        return output


@dataclass(frozen=True)
class Consume:

    @dataclass(frozen=True)
    class Inputs:
        executable: Path

    input_type = Inputs
    output_type = int

    def validate(self, inputs, context):
        pass

    def transform(self, inputs, context):
        assert inputs.executable.read_bytes() == b"candidate"
        return 0


class ExecutorLifecycleTests(TestCase):

    def setUp(self):
        self.root = self.temporaryDirectory()
        self.source = self.root / "input.s"
        self.source.write_text(".byte 0")
        self.paths = Output.Layout(self.root / ".build/sample", "sample")
        self.config = Graph(
            name="sample",
            root=self.root,
            result=Ref("build"),
            nodes=dict(source=Files(self.source)),
            builds=(
                Build("build", Candidate(), {"source": Ref("source")}),
                Build("consume", Consume(), {"executable": Ref("build")}),
            ),
        )

    def testProjectKeepsInitialAndGeneratedSectionsDistinct(self):
        with self.assertRaisesRegex(ValueError, "Graph.nodes"):
            replace(self.config, nodes=self.config.builds)
        with self.assertRaisesRegex(ValueError, "Graph.builds"):
            replace(self.config, builds=self.config.nodes)
        with self.assertRaisesRegex(ValueError, "Graph.builds"):
            replace(self.config, builds=(Files(self.source),))

    def testProjectRejectsDuplicateNamesAcrossSections(self):
        config = replace(self.config, nodes=dict(build=Files(self.source)))
        with self.assertRaisesRegex(ValueError, "Duplicate node name"):
            Executor.execute(config, self.paths, "build")
        assert not self.paths.directory.exists()

    def testUnusedRuleSettingsProtectTheirSourcePathsBeforeCleanup(self):
        source = self.paths.directory / "settings.txt"
        config = replace(
            self.config,
            builds=(
                *self.config.builds,
                Build("unused", Swift8Compile(assembly_includes=(source,)), {"sources": Files(self.root)}),
            ),
        )
        with self.assertRaisesRegex(ValueError, "dedicated build directory"):
            Executor.execute(config, self.paths, "build")

    def testProjectDefaultsUseTheEntryScriptDirectory(self):
        script = self.root / "config" / "build.py"
        with patch("sys.argv", [str(script), "build"]):
            config = Graph(name="sample", nodes=dict())
        assert config.root == script.parent
        assert config.output_root == Path(".build")
        resolved = Executor.resolve(config)
        assert resolved.output_root == script.parent / ".build"

    def testProjectPathsCanOverrideTheDefaults(self):
        config = Graph(name="sample", nodes=dict(), root=self.root, output_root=Path("products"))
        resolved = Executor.resolve(config)
        assert resolved.root == self.root
        assert resolved.output_root == self.root / "products"

    def configure(self, initial=None, generated=None, **settings):
        initial = self.config.nodes if initial is None else initial
        generated = self.config.builds if generated is None else generated
        return replace(self.config, nodes=initial, builds=generated, **settings)

    def testNamedDeclarationsResolvePathsAndRemainImmutable(self):
        config = self.configure(root=Path("relative-game"), initial=dict(source=Files(Path("input.s"))))
        resolved = Executor.resolve(config)
        assert resolved.nodes["source"].path == Path("relative-game").resolve() / "input.s"
        assert isinstance(resolved.nodes, dict)
        assert isinstance(resolved.builds, tuple)
        assert resolved.builds[0].inputs["source"] == Ref("source")
        assert Executor.resolve(resolved) == resolved
        assert self.config.nodes["source"].path == self.source

    def testInvalidReferencePreservesPreviousOutput(self):
        self.paths.prepare()
        self.paths.executable.write_bytes(b"previous")
        previous = self.paths.work / "previous.bin"
        previous.write_bytes(b"data")
        config = self.configure(generated=(Build("build", Candidate(), {"source": Ref("missing")}),))
        with self.assertRaisesRegex(ValueError, "Unknown input"):
            Executor.execute(config, self.paths, "build")
        assert previous.read_bytes() == b"data"
        assert self.paths.executable.read_bytes() == b"previous"

    def testRulesReceiveLiteralOrBoundValuesAndPublishCandidate(self):
        for source in (Files(self.source), Ref("source")):
            config = self.configure(generated=(Build("build", Candidate(), {"source": source}),))
            assert Executor.execute(config, self.paths, "build") == self.paths.executable
            assert self.paths.executable.read_bytes() == b"candidate"
        assert self.paths.artifact_manifest.exists() is False

    def testNodeAndInlineRulePathsAreProtectedBeforeCleanup(self):
        self.paths.prepare()
        source = self.paths.work / "input.s"
        source.write_text("preserve")
        for config in (
            self.configure(initial=dict(source=Files(source))),
            self.configure(generated=(Build("build", Candidate(), {"source": Files(source)}),)),
        ):
            with self.assertRaisesRegex(ValueError, "outside project inputs"):
                Executor.execute(config, self.paths, "build")
            assert source.read_text() == "preserve"

    def testDictionaryKeyPathsAreProtectedBeforeCleanup(self):
        self.paths.prepare()
        source = self.paths.work / "input.s"
        source.write_text("preserve")
        config = self.configure(initial=dict(source=Files(self.source), mapping={source: "input"}))
        with self.assertRaisesRegex(ValueError, "outside project inputs"):
            Executor.execute(config, self.paths, "build")
        assert source.read_text() == "preserve"

    def testUnsupportedContainersAreRejectedBeforeCleanup(self):
        self.paths.prepare()
        source = self.paths.work / "input.s"
        source.write_text("preserve")
        for hidden in (UserList([source]), UserDict({"source": source}), {source}, frozenset((source,))):
            config = self.configure(initial=dict(source=Files(self.source), hidden=hidden))
            with self.subTest(hidden=hidden), self.assertRaisesRegex(ValueError, "Unsupported graph"):
                Executor.execute(config, self.paths, "build")
            assert source.read_text() == "preserve"

    def testLinkStagesRejectDeclaredRegionOutputs(self):
        self.paths.prepare()
        self.paths.executable.write_bytes(b"previous")
        before = self.source.read_bytes()
        for destination in (self.source, self.paths.work / "custom.bin"):
            original = sampleLayout()
            layout = replace(original, regions=(replace(original.regions[0], output=destination),))
            for factory in (
                lambda: Ld65Link(layout=layout),
                lambda: CompressAssemblyAssets(layout=layout, segment="SCENE", ranges=()),
            ):
                with self.subTest(destination=destination), self.assertRaisesRegex(
                    ValueError, "omit MemoryRegion.output"
                ):
                    factory()
            assert self.source.read_bytes() == before
            assert self.paths.executable.read_bytes() == b"previous"

    def testMissingPreparedInputsFailBeforeCleanup(self):
        self.paths.prepare()
        self.paths.executable.write_bytes(b"previous")
        missing = self.root / "missing"
        declarations = (
            (Ca65Assemble(), {"sources": PreparedAssembly((missing,))}),
            (Ca65Assemble(), {"sources": PreparedAssembly((self.source,), runtime_objects=(missing,))}),
            (Ca65Assemble(), {"sources": PreparedAssembly((self.source,), include_directories=(missing,))}),
            (Ld65Link(layout=sampleLayout()), {"objects": ObjectFiles((missing,), ())}),
            (Ld65Link(layout=sampleLayout()), {"objects": ObjectFiles((self.source,), (missing,))}),
            (
                CompressAssemblyAssets(
                    layout=sampleLayout(), segment="SCENE", ranges=LabeledRanges("*", "__START", "__END")
                ),
                {"sources": PreparedAssembly((missing,))},
            ),
        )
        for rule, inputs in declarations:
            graph = self.configure(initial=dict(), generated=(Build("check", rule, {**inputs}),), result=None)
            with self.subTest(rule=type(rule).__name__, inputs=inputs), self.assertRaisesRegex(ValueError, "not found"):
                Executor.execute(graph, self.paths, "check")
            assert self.paths.executable.read_bytes() == b"previous"

    def testCompletionCallbackTimesOnlyExecutedBuilds(self):
        Executor.execute(self.config, self.paths, "build")
        completed = []
        with patch("Library.BuildKit.Builder.Executor.time.perf_counter", side_effect=(10.0, 10.75)):
            assert (
                Executor.execute(
                    self.config,
                    self.paths,
                    "consume",
                    on_completed=lambda name, elapsed: completed.append((name, elapsed)),
                )
                == 0
            )
        assert completed == [("consume", 0.75)]

    def testMissingAssemblyIncludeRootFailsBeforeCleanup(self):
        from Library.BuildKit.Operations.Transformations import Ca65Assemble

        self.paths.prepare()
        self.paths.executable.write_bytes(b"previous")
        for setting in ("includes", "include_directories", "binary_include_directories"):
            rule = Ca65Assemble(**{setting: (self.root / "missing",)})
            config = self.configure(generated=(Build("objects", rule, {"sources": Files(self.source)}),), result=None)
            with self.subTest(setting=setting), self.assertRaisesRegex(
                ValueError, "Assembly include directory not found"
            ):
                Executor.execute(config, self.paths, "objects")
            assert self.paths.executable.read_bytes() == b"previous"

    def testPublishedBuildRemainsValidWhenConsumerFails(self):
        Executor.execute(self.config, self.paths, "build")
        with patch.object(Consume, "transform", side_effect=ValueError("consumer failed")):
            with self.assertRaisesRegex(ValueError, "consumer failed"):
                Executor.execute(self.config, self.paths, "consume", rebuild=True)
        assert self.paths.executable.read_bytes() == b"candidate"
        assert Executor.execute(self.config, self.paths, "consume", rebuild=True) == 0
        assert self.paths.executable.read_bytes() == b"candidate"

    def testPublicationUsesTheDeclaredFinalResultInsteadOfIntermediateCandidate(self):
        @dataclass(frozen=True)
        class Finish:
            @dataclass(frozen=True)
            class Inputs:
                intermediate: Path

            input_type = Inputs
            output_type = Path

            def validate(self, inputs, context):
                pass

            def transform(self, inputs, context):
                final = context.paths.work / "completed.bin"
                final.write_bytes(b"final")
                return final

        graph = self.configure(
            generated=(
                Build("partial", Candidate(), {"source": Ref("source")}),
                Build("final", Finish(), {"intermediate": Ref("partial")}),
            ),
            result=Ref("final"),
            artifact="custom.rom",
        )
        paths = Output.Layout(self.root / ".build/final", "sample", graph.artifact)
        result = Executor.execute(graph, paths, "final")
        assert result == paths.executable
        assert result.read_bytes() == b"final"
        assert (paths.stage("partial") / "artifact.bin").read_bytes() == b"candidate"
        assert (paths.work / "completed.bin").read_bytes() == b"final"
        assert not paths.staging.exists()
        assert not (paths.state / "results.json").exists()

    def testArtifactResultTypeIsCheckedBeforeCleanup(self):
        graph = self.configure(
            generated=(Build("build", Consume(), {"executable": self.source}),), artifact=self.paths.artifact
        )
        self.paths.prepare()
        self.paths.executable.write_bytes(b"previous")
        with self.assertRaisesRegex(ValueError, "artifact result must produce a Path"):
            Executor.execute(graph, self.paths, "build")
        assert self.paths.executable.read_bytes() == b"previous"

    def testIntermediateBuildDoesNotPublishAnExecutable(self):

        @dataclass(frozen=True)
        class Count:

            @dataclass(frozen=True)
            class Inputs:
                value: int

            input_type = Inputs
            output_type = int

            def validate(self, inputs, context):
                pass

            def transform(self, inputs, context):
                return inputs.value + 1

        config = self.configure(generated=(Build("objects", Count(), {"value": 4}),), result=None)
        assert Executor.execute(config, self.paths, "objects") == 5
        assert Executor.execute(replace(config, result=Ref("objects")), self.paths, "objects") == 5
        assert not self.paths.executable.exists()

    def testRuleFailureInvalidatesPreviousCandidateAndManifest(self):
        Executor.execute(self.config, self.paths, "build")
        self.paths.artifact_manifest.write_text("{}")
        with patch.object(Candidate, "transform", side_effect=ValueError("tool failed")):
            with self.assertRaisesRegex(ValueError, "tool failed"):
                Executor.execute(self.config, self.paths, "build", rebuild=True)
        assert not self.paths.executable.exists()
        assert not self.paths.artifact_manifest.exists()

    def testTestBuildHelpNeedsNoSavedArtifactsOrDependencyExecution(self):
        tests = self.root / "SampleTests"
        tests.mkdir()
        (tests / "__init__.py").touch()
        (tests / "ExampleTests.py").write_text(
            "from Library.TestKit import ArtifactTestCase\n"
            "class Example(ArtifactTestCase):\n"
            "    @staticmethod\n"
            "    def configureArguments(parser):\n"
            "        parser.add_argument('--sample', help='Select a sample')\n"
            "    def testExample(self): self.fail()\n"
        )
        config = self.configure(
            initial=dict(source=Files(self.source)),
            generated=(
                Build("build", Candidate(), {"source": Ref("source")}),
                Build("test", RunTests(suite=TestSuite(tests)), {"executable": Ref("build")}),
            ),
        )
        with patch.object(Candidate, "transform") as dependency, patch("sys.argv", ["tools/build.py"]), patch(
            "sys.stdout", io.StringIO()
        ) as output:
            assert Executor.execute(config, self.paths, "test", arguments=("--help",), help_only=True) is None
        dependency.assert_not_called()
        text = output.getvalue()
        assert text.startswith("TEST FLAGS\n")
        assert text.endswith(
            "\n\nEXAMPLES\n"
            "  $ python3 build.py test --preflight\n"
            "  $ python3 build.py test --test Example\n"
            "  $ python3 build.py test --test Example.testExample\n"
            "  $ python3 build.py test --jobs 1\n"
            "  $ python3 build.py test --output-name nightly\n"
        )
        assert "--test TEST" in text and "--sample SAMPLE" in text
        assert "Runner.py" not in text and "--help" not in text and "--artifacts" not in text
        assert not self.paths.directory.exists()

    def testMissingRequestedToolFailsBeforeOutputCleanup(self):
        sources = self.root / "sources"
        sources.mkdir()
        (sources / "Actor.swift8").write_text("")
        config = self.configure(
            initial=dict(source=Files(sources)),
            generated=(Build("assembly", Swift8Compile(), {"sources": Ref("source")}),),
            result=None,
        )
        self.paths.prepare()
        self.paths.executable.write_bytes(b"previous")
        for variable in ("CA65", "SWIFT8", "SWIFT8_RUNTIME"):
            with self.subTest(variable=variable), patch.dict(
                "os.environ", {variable: str(self.root / ("missing-" + variable))}
            ):
                with self.assertRaisesRegex(ValueError, "not found"):
                    Executor.execute(config, self.paths, "assembly")
            assert self.paths.executable.read_bytes() == b"previous"
