"""TargetTests.py
LadyBug build tests

Verify target-owned declarations lower to the existing dependency graph.

Ownership: Pipeline connections, target independence and native-program configuration.
Dependencies: Synthetic settings, internal graph inspection and mocked tool execution.
"""

import io
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch

from Library.BuildKit import (
    Assembly,
    Bootstrap,
    CompressedAssemblyAssets,
    Emulator,
    LabeledRanges,
    Linking,
    MemoryLayout,
    MemoryRegion,
    Program,
    Project,
    Resource,
    Segment,
    SegmentKind,
    SelfExtractingImage,
    SelfExtractingXex,
    Swift8Compilation,
    TestSuite,
    Workspace,
)
from Library.BuildKit.Builder.Builds import Build, Graph
from Library.BuildKit.Builder.Executor import Executor, execute
from Library.BuildKit.Builder.Nodes import Ref, references
from Library.BuildKit.Builder.Output import Layout
from Library.TestKit import TestCase


@dataclass(frozen=True)
class TextEncoder:
    prefix: str = "0"

    def __call__(self, source, name):
        return f"{name}__PREFIX = {self.prefix}\n", f'        .incbin "{name}.bin"\n', source.read_bytes()


@dataclass(frozen=True)
class ReferencedFileEncoder:
    def dependencies(self, source):
        return (source.parent / source.read_text(),)

    def __call__(self, source, name):
        return TextEncoder()(self.dependencies(source)[0], name)


@dataclass(frozen=True)
class ValidatedReferenceEncoder(TextEncoder):
    def validate_references(self, source, payload, resolve):
        target, data = resolve(source.parent / payload.decode())
        if data != b"valid" or target.encoder.prefix != "1":
            raise ValueError(f"Invalid target: {target.source}")


class TargetTests(TestCase):
    def setUp(self):
        self.root = self.temporaryDirectory()
        self.layout = MemoryLayout(
            regions=(MemoryRegion("RAM", 0, 65536, fill=True),),
            segments=(Segment("CODE", "RAM", SegmentKind.READ_ONLY, start=512),),
        )
        compilation = Swift8Compilation(sources=Path("Sources"))
        self.program = Program(
            compilation=compilation,
            assets=CompressedAssemblyAssets(
                name="scenes", segment="CODE", ranges=LabeledRanges("*Assets", "__START", "__END")
            ),
            linking=Linking(layout=self.layout),
        )
        self.target = SelfExtractingXex(
            program=self.program,
            content=SelfExtractingImage.Content(("CODE",), "start"),
            placement=SelfExtractingImage.Placement(0x5000, 0xC000),
            bootstrap=Bootstrap(Workspace("start", "end"), source=Path("Bootstrap.s")),
        )
        self.project = Project(name="sample", root=self.root, target=self.target)

    def execution(self, project=None, target="build"):
        graph = (project or self.project)._graph()
        return Executor(graph, target)

    def testCompilationAssetsAndAssemblyFormTheExpectedForkAndJoin(self):
        execution = self.execution()
        assert execution.order == ("compile", "scenes", "assemble", "link", "build")
        assert references(execution.producers["scenes"].inputs) == (Ref("compile"),)
        assert references(execution.producers["assemble"].inputs) == (Ref("compile"), Ref("scenes"))
        assert execution.nodes["sources"].path == Path("Sources")
        assert execution.nodes["bootstrap"].source == Path("Bootstrap.s")
        assets = execution.producers["scenes"].rule
        linking = execution.producers["link"].rule
        assert assets.layout == linking.layout == self.layout
        assert self.program.assets.layout is None
        assert execution.nodes["bootstrap"] is self.target.bootstrap
        assert execution.producers["build"].inputs["bootstrap"] == Ref("bootstrap")

    def testBothAssemblyPassesConsumeGeneratedResources(self):
        resource = Resource(Path("sheet.txt"), TextEncoder())
        program = replace(self.program, resources=(resource,))
        stages = self.execution(replace(self.project, target=replace(self.target, program=program))).producers
        assert stages["resources"].inputs["resources"] == (resource,)
        assert stages["scenes"].inputs["resources"] == Ref("resources")
        assert stages["assemble"].inputs["resources"] == Ref("resources")
        assert "resources" not in stages["compile"].inputs

    def generateResources(self, *resources):
        program = replace(self.program, resources=resources)
        project = replace(self.project, target=replace(self.target, program=program))
        paths = Layout(self.root / ".build/sample", "sample", "sample.xex")
        return execute(project._graph(), paths, "resources").files

    def testResourcesTrackSourceAndEncoderSettings(self):
        source = self.root / "sheet.txt"
        source.write_bytes(b"one")
        resource = Resource(source, TextEncoder("1"))
        include, binary = self.generateResources(resource)
        assert include.name == "sheet.inc" and binary.name == "sheet.bin"
        assert include.read_text() == 'sheet__PREFIX = 1\n        .incbin "sheet.bin"\n'
        assert binary.read_bytes() == b"one"
        with patch.object(TextEncoder, "__call__", side_effect=AssertionError("encoder ran")):
            assert self.generateResources(resource) == (include, binary)
        source.write_bytes(b"two")
        assert self.generateResources(resource)[1].read_bytes() == b"two"
        changed = replace(resource, encoder=TextEncoder("2"))
        assert self.generateResources(changed)[0].read_text().startswith("sheet__PREFIX = 2")
        renamed = replace(resource, name="Logo")
        include, binary = self.generateResources(renamed)
        assert include.name == "Logo.inc" and binary.name == "Logo.bin"
        assert include.read_text() == 'Logo__PREFIX = 1\n        .incbin "Logo.bin"\n'
        assert binary.read_bytes() == b"two"

    def testResourcesTrackFilesReferencedBySource(self):
        manifest = self.root / "sprites.txt"
        manifest.write_text("sheet.txt")
        sheet = self.root / "sheet.txt"
        sheet.write_bytes(b"before")
        resource = Resource(manifest, ReferencedFileEncoder())
        assert self.generateResources(resource)[1].read_bytes() == b"before"
        with patch.object(ReferencedFileEncoder, "__call__", side_effect=AssertionError("encoder ran")):
            self.generateResources(resource)
        sheet.write_bytes(b"after")
        assert self.generateResources(resource)[1].read_bytes() == b"after"
        (self.root / "other.txt").write_bytes(b"replacement")
        manifest.write_text("other.txt")
        assert self.generateResources(resource)[1].read_bytes() == b"replacement"

    def testDeclaredReferencesRevalidateOnPayloadAndSettingsChanges(self):
        mapping = Resource(self.root / "mapping.txt", ValidatedReferenceEncoder())
        target = Resource(self.root / "data.txt", TextEncoder("1"))
        mapping.source.write_text("data.txt")
        target.source.write_bytes(b"valid")
        self.generateResources(mapping, target)
        with patch.object(ValidatedReferenceEncoder, "validate_references", side_effect=AssertionError("cache miss")):
            self.generateResources(mapping, target)
        target.source.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Invalid target"):
            self.generateResources(mapping, target)
        target.source.write_bytes(b"valid")
        self.generateResources(mapping, target)
        with self.assertRaisesRegex(ValueError, "Invalid target"):
            self.generateResources(mapping, replace(target, encoder=TextEncoder("2")))

    def testResourcePlacementModeTracksBothOutputs(self):
        source = self.root / "sheet.txt"
        source.write_bytes(b"pixels")
        resource = Resource(source, TextEncoder("1"), auto_incbin=False)
        include, binary = self.generateResources(resource)
        assert include.read_text() == "sheet__PREFIX = 1\n"
        assert binary.read_bytes() == b"pixels"
        binary.unlink()
        self.generateResources(resource)
        assert binary.read_bytes() == b"pixels"
        self.generateResources(replace(resource, auto_incbin=True))
        assert '.incbin "sheet.bin"' in include.read_text()
        self.generateResources(resource)
        assert include.read_text() == "sheet__PREFIX = 1\n"
        assert binary.read_bytes() == b"pixels"

    def testDefaultFilenameFollowsTheSourceUnlessOverridden(self):
        resource = Resource(Path("first.png"), TextEncoder())
        second = Path("second.png")
        assert replace(resource, source=second).base_name == "second"
        named = replace(resource, name="custom")
        assert replace(named, source=second).base_name == "custom"

    def testInvalidResourcesFailBeforeGeneration(self):
        resource = Resource(self.root / "sheet.txt", TextEncoder())
        with self.assertRaisesRegex(ValueError, "Resource not found"):
            self.generateResources(resource)
        resource.source.write_bytes(b"one")
        for name in ("", ".", "..", "../sheet", "dir/sheet", "sheet.bin", "1sheet", "ä"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "ca65 identifier"):
                self.generateResources(replace(resource, name=name))
        other = self.root / "Maps" / "Sheet.json"
        other.parent.mkdir()
        other.write_text("[]")
        with self.assertRaisesRegex(ValueError, "unique.*sheet.txt.*Maps/Sheet.json"):
            self.generateResources(resource, Resource(other, TextEncoder()))
        assert not (self.root / ".build").exists()

    def testVersionNamesTheArtifactWithoutChangingProjectOrGraph(self):
        original = self.project._graph()
        versioned = replace(self.project, version="1.1")._graph()
        assert original.artifact == "sample.xex"
        assert versioned.artifact == "sample-1.1.xex"
        assert replace(versioned, artifact=original.artifact) == original

    def testVersionRejectsUnsafeOrEmptyValues(self):
        for version in ("", "../1.1", "1/1", "1\\1", "1.1 beta", 1.1):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "version"):
                replace(self.project, version=version)
        assert replace(self.project, version="1.2.0-rc.1+build2").version == "1.2.0-rc.1+build2"

    def testNativeProgramNeedsNoCompilerOrAssetStage(self):
        program = Program(assembly=Assembly(sources=Path("native.s")), linking=self.program.linking)
        project = replace(self.project, target=replace(self.target, program=program))
        execution = self.execution(project)
        assert execution.order == ("assemble", "link", "build")
        assert execution.nodes["sources"].path == Path("native.s")
        assert "compile" not in execution.producers and "scenes" not in execution.producers
        source = self.root / "native.s"
        source.write_text('.segment "CODE"\n.byte $60\n')
        native = replace(
            project, target=replace(project.target, program=replace(program, assembly=Assembly(sources=source)))
        )
        with patch.dict("os.environ", {"SWIFT8": "missing-unused-compiler"}):
            objects = execute(
                native._graph(), Layout(self.root / ".build/native", "sample", "sample.xex"), "assemble"
            )
        assert len(objects.files) == 1 and objects.files[0].is_file()

    def testProgramRequiresOneSourceOwner(self):
        with self.assertRaisesRegex(ValueError, "either compilation or native"):
            Program(linking=self.program.linking)
        with self.assertRaisesRegex(ValueError, "either compilation or native"):
            replace(self.program, assembly=Assembly(sources=Path("other.s")))

    def testCommandsDependOnTheTargetForFreshnessChecks(self):
        project = replace(self.project, tests=TestSuite(Path("Tests")), launcher=Emulator("atari800"))
        graph = project._graph()
        for command in ("test", "run"):
            execution = Executor(graph, command)
            assert execution.producers[command].inputs["executable"] == Ref("build")
        assert graph.commands == ("build", "test", "run")

    def testProjectDoesNotAssumeAProgramOrXexTarget(self):
        @dataclass(frozen=True)
        class WriteArtifact:
            @dataclass(frozen=True)
            class Inputs:
                pass

            input_type = Inputs
            output_type = Path

            def validate(self, inputs, context):
                pass

            def transform(self, inputs, context):
                context.paths.staging.write_bytes(b"arbitrary artifact")
                return context.paths.staging

        class OtherTarget:
            def _graph(self, name):
                return Graph(
                    builds=(Build("another_result", WriteArtifact()),),
                    result=Ref("another_result"),
                    artifact=f"{name}.dat",
                )

        project = replace(self.project, target=OtherTarget())
        graph = project._graph()
        paths = Layout(self.root / ".build/custom", graph.name, graph.artifact)
        assert graph.target_name == "OtherTarget"
        assert graph.commands == ("another_result",)
        result = execute(graph, paths, "another_result")
        assert result == paths.directory / "sample.dat"
        assert result.read_bytes() == b"arbitrary artifact"
        command_graph = replace(project, launcher=Emulator("atari800"))._graph()
        assert dict(command_graph.builds[-1].inputs)["executable"] == Ref("another_result")

    def testMissingTargetResultIsRejectedBeforeExecution(self):
        class MissingResult:
            def _graph(self, name):
                return Graph(result=Ref("missing"))

        with self.assertRaisesRegex(ValueError, "result must name a generated build"):
            replace(self.project, target=MissingResult())._graph()

        class NoResult:
            def _graph(self, name):
                return Graph()

        with self.assertRaisesRegex(ValueError, "Graph with a result"):
            replace(self.project, target=NoResult())._graph()

    def testMainLowersWithoutExecutingAnyToolBeforeTheRunner(self):
        with patch("Library.BuildKit.Toolchain.Commands.run", side_effect=AssertionError("tool invoked")), patch(
            "Library.BuildKit.Builder.Runner.run", return_value=7
        ) as runner:
            assert self.project.main() == 7
        graph = runner.call_args.args[0]
        assert graph.name == "sample" and graph.root == self.root
        assert graph.builds[-1].name == "build"

    def testGraphCommandShowsLoweredConnectionsWithoutRunningTools(self):
        project = replace(self.project, tests=TestSuite(Path("Tests")), launcher=Emulator("atari800"))
        capture = io.StringIO()
        with patch("sys.argv", ["build.py", "graph"]), patch("sys.stdout", capture), patch(
            "Library.BuildKit.Toolchain.Commands.run", side_effect=AssertionError("tool invoked")
        ):
            project.main()
        text = capture.getvalue()
        rows = [tuple(line.split("→")) for line in text.splitlines() if "→" in line]
        rows = [tuple(column.strip() for column in row) for row in rows]
        assert ("compile + scenes", "Ca65Assemble", "assemble") in rows
        assert ("link + bootstrap", "PackXex", "build") in rows
        assert ("build", "RunTests", "test") in rows
        assert text.startswith("Target: SelfExtractingXex\nOutput: sample.xex\n")
        assert "LadyBug BuildKit" not in text and "Project:" not in text
        assert "Inputs:" in text and "Dependencies:" in text
        assert "* Reuses existing output" not in text
        assert not (self.root / ".build").exists()

    def testInvalidTargetFailsClearly(self):
        with self.assertRaisesRegex(ValueError, "describe a build graph"):
            replace(self.project, target=object())._graph()
