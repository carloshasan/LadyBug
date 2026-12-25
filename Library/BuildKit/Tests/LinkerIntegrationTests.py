"""LinkerIntegrationTests.py
LadyBug build integration tests

Verify portable declarations through actual assembly and linking.

Ownership: Main-image, source-pass and same-name backend contracts.
Dependencies: ca65/ld65 and temporary assembly data; no game or Swift8.
"""

import json
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch

from Library.BuildKit import Block, ImageData
from Library.BuildKit.Builder import Executor, Output
from Library.BuildKit.Builder.Builds import Build, Graph
from Library.BuildKit.Builder.Nodes import Files, Ref
from Library.BuildKit.Declarations.MemoryLayout import LinkedImage, MemoryRegion
from Library.BuildKit.Operations import Artifacts, Xex
from Library.BuildKit.Operations.Transformations import AssetFiles, Ca65Assemble, Ld65Link, PreparedAssembly
from Library.BuildKit.Tests.Fixtures import sampleLayout
from Library.BuildKit.Toolchain.CC65 import Assembler, Linker
from Library.TestKit import IntegrationTestCase


class LinkerIntegrationTests(IntegrationTestCase):

    def setUp(self):
        self.root = self.temporaryDirectory()
        source = self.root / "sample.s"
        source.write_text('.segment "CODE"\n.byte $60\n.segment "SCENE"\n.byte $12,$34,$56\n')
        self.objects = Assembler().assemble_sources((source,), self.root / "objects")

    def testProgramPlacement(self):
        program = Linker().link(
            self.objects, self.root / "program.bin", self.root / "program.labels", layout=sampleLayout()
        )
        self._checkProgram(program.path.read_bytes())

    def testRegionAndSegmentMayShareNames(self):
        original = sampleLayout()
        sameNames = replace(
            original,
            regions=(MemoryRegion("CODE", 0, 65536, fill=True),),
            segments=tuple((replace(segment, region="CODE") for segment in original.segments)),
        )
        program = Linker().link(self.objects, self.root / "same.bin", self.root / "same.labels", layout=sameNames)
        self._checkProgram(program.path.read_bytes())

    def testSourcePassStartsAtFileOffsetZero(self):
        destination = self.root / "source.bin"
        extraction = Linker().link(
            self.objects,
            destination,
            self.root / "source.labels",
            layout=sampleLayout().source_pass("SCENE", destination),
        )
        assert extraction.regions["SCENE"]["start"] == 0
        assert extraction.path.read_bytes()[:3] == b"\x124V"

    def testAssemblyIncludesAndDefinesBelongToTheInvocation(self):
        shared, local = (self.root / "shared", self.root / "local")
        shared.mkdir()
        local.mkdir()
        (shared / "Shared.inc").write_text(".byte $12\n")
        (local / "Local.inc").write_text(".byte $34\n")
        source = self.root / "stage.s"
        source.write_text(
            '.segment "CODE"\n.ifndef SHARED\n.error "missing shared define"\n.endif\n.ifndef LOCAL\n.error "missing local define"\n.endif\n.include "Shared.inc"\n.include "Local.inc"\n.segment "SCENE"\n.byte 0\n'
        )
        assembler = Assembler()
        prepared = PreparedAssembly((source,))
        rule = Ca65Assemble(assembler=assembler, includes=(shared, local), defines=["SHARED=1", "LOCAL=1"])
        context = Executor.BuildContext(self.root, Output.Layout(self.root / ".build/sample", "sample"), name="objects")
        objects = rule.transform(rule.Inputs(prepared), context).files
        linked = Linker().link(objects, self.root / "stage.bin", self.root / "stage.lbl", layout=sampleLayout())
        assert linked.path.read_bytes()[512:514] == bytes((18, 52))
        assert assembler == Assembler()

    def _checkProgram(self, data):
        assert len(data) == 65536
        assert data[512] == 96
        assert data[4096:4099] == b"\x124V"

    def testIncrementalLinkMatchesCleanBuildAfterEachChange(self):
        source = self.root / "sample.s"
        binary = self.root / "Pixels.bin"
        includes = self.root / "includes"
        shadow = includes / "first/Colors.inc"
        colors = includes / "second/Colors.inc"
        shadow.parent.mkdir(parents=True)
        colors.parent.mkdir()
        unused = shadow.with_name("Unused.inc")
        unused.touch()
        colors.write_text(".byte 1\n")
        binary.write_bytes(bytes([2]))
        source.write_text('.segment "CODE"\n.include "Colors.inc"\n.incbin "Pixels.bin"\n.segment "SCENE"\n.byte 3\n')
        graph = Graph(
            name="sample",
            root=self.root,
            output_root=Path("products"),
            builds=(
                Build("objects", Ca65Assemble(includes=includes), {"sources": Files(source)}),
                Build("link", Ld65Link(layout=sampleLayout()), {"objects": Ref("objects")}),
            ),
        )
        incremental = Output.Layout(self.root / "products/incremental", "sample")
        clean = Output.Layout(self.root / "products/clean", "sample")

        def check(color, pixel, scene, stages=("objects", "link")):
            completed = []
            actual = Executor.execute(
                graph, incremental, "link", on_completed=lambda name, elapsed: completed.append(name)
            )
            expected = Executor.execute(graph, clean, "link", rebuild=True)
            assert tuple(completed) == stages, completed
            data = actual.path.read_bytes()
            assert data == expected.path.read_bytes()
            assert data[0x200:0x202] == bytes([color, pixel])
            assert data[0x1000] == scene
            assert actual.regions == expected.regions

        check(1, 2, 3)
        check(1, 2, 3, ())
        unused.write_text(".byte 9\n")
        check(1, 2, 3, ())
        colors.write_text(".byte 4\n")
        check(4, 2, 3)
        binary.write_bytes(bytes([5]))
        check(4, 5, 3)
        shadow.write_text(".byte 6\n")
        check(6, 5, 3)
        local = source.with_name("Colors.inc")
        local.write_text(".byte 8\n")
        check(8, 5, 3)
        shadow.write_text(".byte 9\n")
        check(8, 5, 3, ())
        local.unlink()
        check(9, 5, 3)
        shadow.unlink()
        check(4, 5, 3)
        source.write_text(source.read_text().replace(".byte 3", ".byte 7"))
        check(4, 5, 7)
        (incremental.stage("link") / "layout.json").unlink()
        check(4, 5, 7, ("link",))

    @IntegrationTestCase.cases(preparedInput=(True, False))
    def testIncludeDirectoryTracksOnlyConsumedContents(self, preparedInput):
        root = self.temporaryDirectory()
        includes = root / "shared/includes"
        headers = includes / "headers"
        headers.mkdir(parents=True)
        source = root / "src/sample.s"
        source.parent.mkdir()
        source.write_text('.segment "CODE"\n.include "headers/Colors.inc"\n')
        used = headers / "Colors.inc"
        used.write_text(".byte 1\n")
        if preparedInput:
            sources = PreparedAssembly((source,), include_directories=(includes,))
            rule = Ca65Assemble(includes=includes.parent)
            unused = headers / "Unused.inc"
        else:
            sources = Files(source.parent)
            rule = Ca65Assemble(include_directories=(includes,))
            unused = source.with_name("Unused.inc")
        unused.touch()
        graph = Graph(name="sample", root=root, builds=(Build("objects", rule, {"sources": sources}),))
        paths = Output.Layout(root / ".build/sample", "sample")

        def build():
            completed = []
            Executor.execute(graph, paths, "objects", on_completed=lambda name, elapsed: completed.append(name))
            return completed

        assert build() == ["objects"]
        unused.write_text(".byte 2\n")
        assert build() == []
        used.write_text(".byte 3\n")
        assert build() == ["objects"]
        local = source.parent / "headers/Colors.inc"
        local.parent.mkdir()
        local.write_text(".byte 4\n")
        assert build() == ["objects"]
        used.write_text(".byte 5\n")
        assert build() == []

    def testNestedIncludeCanShadowAnotherSourceDirectory(self):
        sources = self.root / "src"
        other = sources / "other"
        (other / "palette").mkdir(parents=True)
        (other / "palette/Colors.inc").write_text(".byte 1\n")
        (other / "scene.s").write_text('.segment "SCENE"\n.byte 0\n')
        (sources / "main.s").write_text('.segment "CODE"\n.include "palette/Colors.inc"\n')
        graph = Graph(
            name="sample",
            root=self.root,
            builds=(
                Build("objects", Ca65Assemble(), {"sources": Files(sources)}),
                Build("link", Ld65Link(layout=sampleLayout()), {"objects": Ref("objects")}),
            ),
        )
        paths = Output.Layout(self.root / ".build/sample", "sample")
        assert Executor.execute(graph, paths, "link").path.read_bytes()[0x200] == 1
        (sources / "palette").mkdir()
        (sources / "palette/Colors.inc").write_text(".byte 2\n")
        updated = Executor.execute(graph, paths, "link").path.read_bytes()
        assert updated[0x200] == 2
        assert updated == Executor.execute(graph, paths, "link", rebuild=True).path.read_bytes()

    @IntegrationTestCase.cases(search=("nested", "assets", "environment"))
    def testNewOverrideMatchesCleanLinkAcrossSearchPaths(self, search):
        root = self.temporaryDirectory()
        src, shared = root / "src", root / "shared"
        src.mkdir()
        shared.mkdir()
        source = src / "main.s"
        inputs = {"sources": Files(source)}
        rule = Ca65Assemble(includes=shared)
        name = "Colors.inc"
        fallback = shared / name
        environment = {}
        if search == "nested":
            name = "local/Wrapper.inc"
            (src / "local").mkdir()
            (src / name).write_text('.include "Colors.inc"\n')
            override = src / "local/Colors.inc"
        elif search == "assets":
            assets = root / ".build/generated"
            assets.mkdir(parents=True)
            data = assets / "data.bin"
            data.write_bytes(b"data")
            inputs["assets"] = AssetFiles((data,))
            override = assets / name
        else:
            rule = Ca65Assemble()
            environment["CA65_INC"] = str(shared)
            name = "palette/Colors.inc"
            fallback = shared / name
            fallback.parent.mkdir()
            override = src / name
            override.parent.mkdir()
        source.write_text(f'.segment "CODE"\n.include "{name}"\n.segment "SCENE"\n.byte 0\n')
        fallback.write_text(".byte 1\n")
        graph = Graph(
            name="sample",
            root=root,
            builds=(
                Build("objects", rule, inputs),
                Build("link", Ld65Link(layout=sampleLayout()), {"objects": Ref("objects")}),
            ),
        )
        paths = Output.Layout(root / ".build/sample", "sample")
        with patch.dict("os.environ", environment):
            assert Executor.execute(graph, paths, "link").path.read_bytes()[0x200] == 1
            override.write_text(".byte 2\n")
            updated = Executor.execute(graph, paths, "link").path.read_bytes()
            assert updated == Executor.execute(graph, paths, "link", rebuild=True).path.read_bytes()
            assert updated[0x200] == 2
            override.unlink()
            assert Executor.execute(graph, paths, "link").path.read_bytes()[0x200] == 1

    def testNativeProgramBuildsWithoutCompilerAndExportsArtifacts(self):

        @dataclass(frozen=True)
        class RawXex:

            @dataclass(frozen=True)
            class Inputs:
                program: LinkedImage

            input_type = Inputs
            output_type = Path

            def validate(self, inputs, context):
                pass

            def transform(self, inputs, context):
                paths = context.paths
                program = inputs.program
                data = program.path.read_bytes()
                Xex.write(ImageData((Block(512, data[512:513]),), 512), paths.staging)
                Output.write_json(context.directory / "private.json", {})
                Artifacts.export(context, program)
                return paths.staging

        project = Graph(
            name="native",
            root=self.root,
            result=Ref("native"),
            nodes={"source": Files(self.root / "sample.s")},
            builds=(
                Build("objects", Ca65Assemble(), {"sources": Ref("source")}),
                Build("program", Ld65Link(layout=sampleLayout()), {"objects": Ref("objects")}),
                Build("native", RawXex(), {"program": Ref("program")}),
            ),
        )
        paths = Output.Layout(self.root / ".build/native", "native")
        paths.prepare()
        Output.write_json(paths.stage("retired") / "layout.json", {})
        with patch.dict("os.environ", {"SWIFT8": "unused-missing-swift8"}):
            executable = Executor.execute(project, paths, "native")
        assert executable == paths.executable
        assert executable.read_bytes() == bytes.fromhex("ffff 0002 0002 60 e002 e102 0002")
        assert paths.artifact_manifest.is_file()
        manifest = json.loads(paths.artifact_manifest.read_text())
        assert manifest["symbols"] == "work/native/symbols.json"
        assert manifest["xex"] == paths.artifact
        assert not paths.staging.exists()
        assert "symbols" not in manifest["metadata"]
        symbols = json.loads((paths.directory / manifest["symbols"]).read_text())
        assert symbols.keys() == {"labels", "constants"}
        assert symbols["labels"].keys().isdisjoint(symbols["constants"])
        assert manifest["metadata"] == {"layout": "work/program/layout.json"}
        assert {path.name for path in paths.state.iterdir()} == {"owner.json", "cache.json"}
        assert not (paths.work / "swift8rt.o").exists()

    def testDuplicateArtifactReportsNameBothPathsAndPreserveOutput(self):
        paths = Output.Layout(self.root / "artifacts", "sample")
        paths.prepare()
        program = Linker().link(
            self.objects, paths.work / "program.bin", paths.work / "program.lbl", layout=sampleLayout()
        )
        context = Executor.BuildContext(self.root, paths, name="build")
        Artifacts.export(context, program)
        before = paths.artifact_manifest.read_bytes()
        reports = tuple(paths.stage(name) / "layout.json" for name in ("first", "second"))
        context = replace(context, reports=reports)
        with self.assertRaisesRegex(ValueError, "Missing artifact report"):
            Artifacts.export(context, program)
        assert paths.artifact_manifest.read_bytes() == before
        for report in reports:
            Output.write_json(report, {})
        with self.assertRaisesRegex(ValueError, "Duplicate report layout") as failure:
            Artifacts.export(context, program)
        assert "work/first/layout.json" in str(failure.exception)
        assert "work/second/layout.json" in str(failure.exception)
        assert paths.artifact_manifest.read_bytes() == before

    def testNamedObjectBuildStopsBeforeLinkingAndPackaging(self):
        from Library.BuildKit.Operations.Transformations import ObjectFiles

        project = Graph(
            name="objects",
            root=self.root,
            nodes={"source": Files(self.root / "sample.s")},
            builds=(Build("objects", Ca65Assemble(), {"sources": Ref("source")}),),
        )
        paths = Output.Layout(self.root / ".build/objects", "objects")
        result = Executor.execute(project, paths, "objects")
        assert isinstance(result, ObjectFiles)
        assert len(result.files) == 1 and result.files[0].is_file()
        assert not paths.executable.exists()
        assert not paths.artifact_manifest.exists()
