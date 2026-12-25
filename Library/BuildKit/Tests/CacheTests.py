"""CacheTests.py
LadyBug BuildKit tests

Verify reusable stage results and automatic dependency freshness without tools.

Ownership: Incremental DAG, persistence, failure and file-inventory contracts.
Dependencies: Temporary files, synthetic transformations and the shared executor.
"""

import json
import os
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from unittest.mock import patch

from Library.BuildKit.Builder import Executor, Output
from Library.BuildKit.Builder.Builds import Build, Graph
from Library.BuildKit.Builder.Cache import Cache
from Library.BuildKit.Builder.Metadata import Metadata
from Library.BuildKit.Builder.Nodes import Files, Ref
from Library.BuildKit.Operations.Transformations import Ca65Assemble, Ld65Link
from Library.BuildKit.Tests.Fixtures import sampleLayout
from Library.TestKit import IntegrationTestCase, TestCase


@dataclass(frozen=True)
class Bundle:
    files: tuple[Path, ...]
    count: int


@dataclass(frozen=True)
class Prepare:

    @dataclass(frozen=True)
    class Inputs:
        source: Files

    input_type = Inputs
    output_type = Bundle
    suffix: str = ""

    def validate(self, inputs, context):
        if inputs.source is not None:
            inputs.source.validate()

    def metadata(self, inputs, context):
        return Metadata(outputs=(context.directory,))

    def transform(self, inputs, context):
        directory = context.directory
        directory.mkdir(parents=True, exist_ok=True)
        output = directory / "data.txt"
        contents = "".join(path.read_text() for path in sorted(inputs.source.path.glob("*.txt")))
        output.write_text(contents + self.suffix)
        return Bundle((output,), len(contents))


@dataclass(frozen=True)
class Finish:

    @dataclass(frozen=True)
    class Inputs:
        bundle: Bundle

    input_type = Inputs
    output_type = Path
    fail: bool = False

    def validate(self, inputs, context):
        pass

    def metadata(self, inputs, context):
        return Metadata()

    def transform(self, inputs, context):
        if self.fail:
            raise ValueError("expected failure")
        context.paths.staging.write_bytes(inputs.bundle.files[0].read_bytes())
        return context.paths.staging


@dataclass(frozen=True)
class Read:
    @dataclass(frozen=True)
    class Inputs:
        executable: Path

    input_type = Inputs
    output_type = str

    def validate(self, inputs, context):
        pass

    def transform(self, inputs, context):
        return inputs.executable.read_text()


class CacheTests(TestCase):
    def setUp(self):
        self.root = self.temporaryDirectory()
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "first.txt").write_text("one")
        self.paths = Output.Layout(self.root / ".build/sample", "sample", "sample.xex")
        self.graph = Graph(
            name="sample",
            root=self.root,
            artifact="sample.xex",
            result=Ref("build"),
            nodes=dict(source=Files(self.source)),
            builds=(
                Build("prepare", Prepare(), {"source": Ref("source")}),
                Build("build", Finish(), {"bundle": Ref("prepare")}),
            ),
        )

    def runBuild(self, graph=None, **options):
        completed = []
        result = Executor.execute(
            graph or self.graph,
            self.paths,
            "build",
            on_completed=lambda name, elapsed: completed.append(name),
            **options
        )
        return result, completed

    def testFreshResultsPersistAndRestoreWithoutRewritingOutputs(self):
        result, steps = self.runBuild()
        assert steps == ["prepare", "build"]
        before = result.stat().st_mtime_ns
        with patch.object(Prepare, "transform", side_effect=AssertionError("prepare ran")), patch.object(
            Finish, "transform", side_effect=AssertionError("finish ran")
        ):
            result, steps = self.runBuild()
        assert steps == [] and result == self.paths.executable
        assert result.stat().st_mtime_ns == before
        assert result.read_text() == "one"

    def testExplicitArgumentsExecuteOnlyTheSelectedRuleAgain(self):
        with patch.object(Finish, "accepts_arguments", True, create=True), patch.object(
            Prepare, "validate", autospec=True
        ) as prepare, patch.object(Finish, "validate", autospec=True) as finish:
            assert self.runBuild(arguments=("-v",))[1] == ["prepare", "build"]
            assert prepare.call_args.args[-1].arguments == ()
            assert finish.call_args.args[-1].arguments == ("-v",)
            assert self.runBuild(arguments=("-v",))[1] == ["build"]
            assert self.runBuild()[1] == []

    def testSameSizeEditsSurviveTimestampRestoration(self):
        executable, _ = self.runBuild()
        source = self.source / "first.txt"
        intermediate = self.paths.stage("prepare") / "data.txt"
        for path, text, stages in (
            (source, "two", ["prepare", "build"]),
            (intermediate, "bad", ["prepare", "build"]),
            (executable, "bad", ["build"]),
        ):
            stamp = path.stat()
            path.write_text(text)
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            assert self.runBuild()[1] == stages
            assert executable.read_text() == "two"
        source.touch()
        assert self.runBuild()[1] == []

    def testPartialRebuildInvalidatesOnlyDependentPublication(self):
        executable, _ = self.runBuild()
        manifest = self.paths.artifact_manifest
        manifest.write_text("{}")
        extra = Build("extra", Prepare(), {"source": Ref("source")})
        graph = replace(self.graph, builds=(*self.graph.builds, extra))
        Executor.execute(graph, self.paths, "extra")
        Executor.execute(graph, self.paths, "prepare")
        assert executable.is_file() and manifest.is_file()
        (self.source / "first.txt").write_text("new")
        Executor.execute(graph, self.paths, "prepare")
        assert not executable.exists() and not manifest.exists()
        assert self.runBuild()[1] == ["build"]
        assert executable.read_text() == "new"

    def testUnsupportedResultsAreNeverSaved(self):
        class Mode(Enum):
            ACTIVE = 1

        @dataclass(frozen=True)
        class Nested(Prepare):
            output_type = tuple

        graph = replace(self.graph, builds=(replace(self.graph.builds[0], rule=Nested()),), result=None, artifact=None)
        for value in ((Mode.ACTIVE,), (Bundle((), 0),)):
            with patch.object(Nested, "transform", return_value=value):
                assert Executor.execute(graph, self.paths, "prepare") == value
                assert "prepare" not in Cache(self.paths).records

    def testFileEditsAdditionsAndDeletionsRebuildAffectedStages(self):
        self.runBuild()
        (self.source / "first.txt").write_text("two changed")
        assert self.runBuild()[1] == ["prepare", "build"]
        (self.source / "second.txt").write_text("three")
        assert self.runBuild()[1] == ["prepare", "build"]
        (self.source / "second.txt").unlink()
        assert self.runBuild()[1] == ["prepare", "build"]

    def testSettingsChangesAndMissingOutputsRebuildOnlyAffectedStages(self):
        self.runBuild()
        changed = replace(
            self.graph, builds=(self.graph.builds[0], replace(self.graph.builds[1], rule=Finish(fail=True)))
        )
        with self.assertRaisesRegex(ValueError, "expected failure"):
            self.runBuild(changed)
        assert not self.paths.executable.exists()
        assert self.runBuild()[1] == ["build"]
        self.paths.executable.unlink()
        assert self.runBuild()[1] == ["build"]
        (self.paths.work / "prepare/data.txt").unlink()
        assert self.runBuild()[1] == ["prepare", "build"]

    def testForceAndCorruptCacheRebuildSafely(self):
        self.runBuild()
        assert self.runBuild(rebuild=True)[1] == ["prepare", "build"]
        (self.paths.state / "cache.json").write_text("{")
        assert self.runBuild()[1] == ["prepare", "build"]
        path = self.paths.state / "cache.json"
        for stage in ("prepare", "build"):
            for roots in (42, None, "invalid", [42], [str(self.source)], [str(self.paths.state)]):
                data = json.loads(path.read_text())
                data["stages"][stage]["roots"] = roots
                path.write_text(json.dumps(data))
                with self.subTest(stage=stage, roots=roots):
                    assert self.runBuild()[1] == ["prepare", "build"]
                assert (self.source / "first.txt").read_text() == "one"

    def testRecordedToolDependenciesAndEnvironmentInvalidateCache(self):
        dependency = self.root / "tool.txt"
        dependency.write_text("version one")
        original = Prepare.metadata

        def metadata(rule, inputs, context):
            return original(rule, inputs, context) + Metadata(
                inputs=(dependency,),
                environment=(("LADYBUG_TEST_CACHE_OPTION", os.environ.get("LADYBUG_TEST_CACHE_OPTION")),),
            )

        with patch.object(Prepare, "metadata", metadata):
            self.runBuild()
            assert self.runBuild()[1] == []
            dependency.write_text("version two changed")
            assert self.runBuild()[1] == ["prepare", "build"]
            with patch.dict(os.environ, {"LADYBUG_TEST_CACHE_OPTION": "changed"}):
                assert self.runBuild()[1] == ["prepare", "build"]

    def testImplementationIgnoresTestsWhileDeclaredSourcesTrackThem(self):
        implementation = self.root / "implementation"
        implementation.mkdir()
        module = implementation / "Rule.py"
        module.write_text("version one")
        sourceTests = self.source / "Tests"
        sourceTests.mkdir()
        declared = sourceTests / "input.txt"
        declared.write_text("declared input")
        with patch("Library.BuildKit.Builder.Nodes.inspect.getfile", return_value=module):
            self.runBuild()
            for name in ("Tests", "tests", "__pycache__"):
                ignored = implementation / name
                ignored.mkdir()
                file = ignored / "fixture.py"
                for contents in ("created", "edited"):
                    file.write_text(contents)
                    assert self.runBuild()[1] == []
                file.unlink()
                ignored.rmdir()
                assert self.runBuild()[1] == []
            declared.write_text("changed declared input")
            assert self.runBuild()[1] == ["prepare", "build"]
            module.write_text("changed implementation")
            assert self.runBuild()[1] == ["prepare", "build"]
            resource = implementation / "shared.inc"
            resource.write_text("included data")
            assert self.runBuild()[1] == ["prepare", "build"]
            resource.unlink()
            assert self.runBuild()[1] == ["prepare", "build"]
            assert self.runBuild()[1] == []

    def testCleanRemovesCacheAndPreservesUnrelatedRootFiles(self):
        self.runBuild()
        unrelated = self.paths.directory / "keep.txt"
        unrelated.write_text("keep")
        assert self.paths.clean()
        assert not (self.paths.state / "cache.json").exists()
        assert unrelated.read_text() == "keep"
        assert self.runBuild()[1] == ["prepare", "build"]

    def testRuleCanDeclineReuseWithoutChangingItsExecutionContract(self):
        self.runBuild()
        with patch.object(Prepare, "metadata", return_value=None):
            assert self.runBuild()[1] == ["prepare", "build"]
            (self.source / "first.txt").write_text("updated")
            assert self.runBuild()[1] == ["prepare", "build"]
        assert self.paths.executable.read_text() == "updated"
        assert self.runBuild()[1] == ["prepare", "build"]
        assert self.runBuild()[1] == []

    def testOpaqueCallbackSettingsRunWithoutCaching(self):
        @dataclass(frozen=True)
        class WithCallback(Prepare):
            callback: object = lambda: None

        graph = replace(self.graph, builds=(replace(self.graph.builds[0], rule=WithCallback()), self.graph.builds[1]))
        assert self.runBuild(graph)[1] == ["prepare", "build"]
        assert self.runBuild(graph)[1] == ["prepare", "build"]
        assert self.paths.executable.read_text() == "one"

    def testActionsAlwaysRunButTheirPrerequisitesCanBeFresh(self):
        graph = replace(self.graph, builds=(*self.graph.builds, Build("run", Read(), {"executable": Ref("build")})))
        for expected in (["prepare", "build", "run"], ["run"], ["run"]):
            completed = []
            assert (
                Executor.execute(graph, self.paths, "run", on_completed=lambda name, elapsed: completed.append(name))
                == "one"
            )
            assert completed == expected
        (self.source / "first.txt").write_text("changed")
        completed = []
        assert (
            Executor.execute(graph, self.paths, "run", on_completed=lambda name, elapsed: completed.append(name))
            == "changed"
        )
        assert completed == ["prepare", "build", "run"]

    def testSourceChangeStopsBeforeDownstreamExecution(self):
        original = Prepare.transform

        def transform(rule, inputs, context):
            result = original(rule, inputs, context)
            (inputs.source.path / "first.txt").write_text("changed during build")
            return result

        with patch.object(Prepare, "transform", transform), patch.object(Finish, "transform") as finish:
            with self.assertRaisesRegex(ValueError, "Input changed during prepare"):
                self.runBuild()
            finish.assert_not_called()
        assert not self.paths.executable.exists()
        assert not Cache(self.paths).records
        assert self.runBuild()[1] == ["prepare", "build"]
        assert self.paths.executable.read_text() == "changed during build"

    def testChangesDuringPackagingPreventPublicationAndDiscardManifest(self):
        original = Finish.transform

        def transform(rule, inputs, context):
            result = original(rule, inputs, context)
            self.paths.artifact_manifest.write_text("{}")
            changed.write_text("edited")
            return result

        for changed in (self.source / "first.txt", self.paths.stage("prepare") / "data.txt"):
            self.runBuild()
            self.paths.executable.unlink()
            with self.subTest(path=changed), patch.object(Finish, "transform", transform), patch.object(
                Output.Layout, "publish"
            ) as publish:
                with self.assertRaisesRegex(ValueError, "changed during"):
                    self.runBuild()
                publish.assert_not_called()
                assert not self.paths.executable.exists()
                assert not self.paths.artifact_manifest.exists()
                assert not self.paths.staging.exists()
                assert "build" not in Cache(self.paths).records
            (self.source / "first.txt").write_text("one")
        assert self.runBuild()[0].read_text() == "one"

    def testChangedEnvironmentStopsBuild(self):
        original = Prepare.metadata

        def metadata(rule, inputs, context):
            return original(rule, inputs, context) + Metadata(environment=(context.directory.exists(),))

        with patch.object(Prepare, "metadata", metadata):
            with self.assertRaisesRegex(ValueError, "environment or source inventory changed"):
                self.runBuild()
        assert not self.paths.executable.exists()

    def testDamagedCachedResultsRebuildWithoutInterpretingNestedAnnotations(self):
        self.runBuild()
        path = self.paths.state / "cache.json"
        for field, value in (("count", "invalid count"), ("files", {"tuple": [123]})):
            data = json.loads(path.read_text())
            data["stages"]["prepare"]["value"]["fields"][field] = value
            path.write_text(json.dumps(data))
            assert self.runBuild()[1] == ["prepare", "build"]
        data = json.loads(path.read_text())
        record = data["stages"]["build"]
        record["value"] = 123
        record["value_digest"] = Cache.digest(123)
        path.write_text(json.dumps(data))
        assert self.runBuild()[1] == ["build"]

    def testValidationRunsOnceWithCompleteInputsAndIsSkippedForFreshStages(self):
        checks = []

        def validate(rule, inputs, context):
            assert isinstance(inputs.bundle, Bundle)
            assert inputs.bundle.files[0].is_file()
            checks.append(context.name)

        with patch.object(Finish, "validate", validate):
            self.runBuild()
            self.runBuild()
            self.runBuild(rebuild=True)
        assert checks == ["build", "build"]

    def testFailedPublicationCannotMarkTheFinalBuildFresh(self):
        with patch.object(Output.Layout, "publish", side_effect=OSError("publish failed")):
            with self.assertRaisesRegex(OSError, "publish failed"):
                self.runBuild()
        assert not self.paths.executable.exists()
        records = json.loads((self.paths.state / "cache.json").read_text())["stages"]
        assert "prepare" in records and "build" not in records
        assert self.runBuild()[1] == ["build"]
        assert self.paths.executable.read_text() == "one"

    def testChangedOutputDeclarationsRemoveOnlyPreviouslyOwnedFiles(self):
        @dataclass(frozen=True)
        class WithReport(Prepare):
            report: str = "old.json"

            def metadata(self, inputs, context):
                return super().metadata(inputs, context) + Metadata(outputs=(context.paths.work / self.report,))

            def transform(self, inputs, context):
                (context.paths.work / self.report).write_text("report")
                return super().transform(inputs, context)

        graph = replace(self.graph, builds=(replace(self.graph.builds[0], rule=WithReport()), self.graph.builds[1]))
        self.runBuild(graph)
        unrelated = self.paths.work / "unrelated.txt"
        unrelated.write_text("keep")
        changed = replace(graph, builds=(replace(graph.builds[0], rule=WithReport(report="new.json")), graph.builds[1]))
        self.runBuild(changed)
        assert not (self.paths.work / "old.json").exists()
        assert (self.paths.work / "new.json").is_file()
        assert unrelated.read_text() == "keep"
        assert self.runBuild(changed)[1] == []

    def testOutputMetadataCannotDeleteProjectInputsOrBuildState(self):
        for output in (
            self.source,
            self.paths.work,
            self.paths.tests,
            self.paths.state,
            self.paths.state / "owner.json",
            self.paths.state / "cache.json",
        ):
            with self.subTest(output=output), patch.object(
                Prepare, "metadata", return_value=Metadata(outputs=(output,))
            ):
                with self.assertRaisesRegex(ValueError, "outside managed storage"):
                    self.runBuild()
            assert (self.source / "first.txt").read_text() == "one"
            assert Output.load(self.paths.directory) == self.paths

    def testDependencySymlinkChangesAreDetected(self):
        first, second = self.root / "first-tool", self.root / "second-tool"
        for path in (first, second):
            path.write_text("same")
            os.utime(path, ns=(123456789, 123456789))
        link = self.root / "tool"
        link.symlink_to(first)
        original = Prepare.metadata

        def metadata(rule, inputs, context):
            return original(rule, inputs, context) + Metadata(inputs=(link,))

        with patch.object(Prepare, "metadata", metadata):
            self.runBuild()
            assert self.runBuild()[1] == []
            link.unlink()
            link.symlink_to(second)
            assert self.runBuild()[1] == ["prepare", "build"]


class CacheIntegrationTests(IntegrationTestCase):
    def testNewIncludeCanShadowAnEarlierDependency(self):
        root = self.temporaryDirectory()
        source = root / "program.s"
        source.write_text('.segment "CODE"\n.include "Rows.mac"\n')
        includes = root / "includes"
        first, second = includes / "first", includes / "second"
        for folder in (first, second):
            folder.mkdir(parents=True)
            (folder / "Config.inc").touch()
        (second / "Rows.mac").write_text(".byte 1\n")
        paths = Output.Layout(root / ".build/sample", "sample")
        graph = Graph(
            name="sample",
            root=root,
            builds=(Build("objects", Ca65Assemble(includes=includes), {"sources": Files(source)}),),
        )
        assemble = Ca65Assemble.transform

        def shadowAfterRead(rule, inputs, context):
            result = assemble(rule, inputs, context)
            (first / "Rows.mac").write_text(".byte 2\n")
            return result

        with patch.object(Ca65Assemble, "transform", shadowAfterRead):
            with self.assertRaisesRegex(ValueError, "source inventory changed during objects"):
                Executor.execute(graph, paths, "objects")
        assert "objects" not in Cache(paths).records
        Executor.execute(graph, paths, "objects")
        record = Cache(paths).records["objects"]
        assert str(first / "Rows.mac") in record["inputs"]
        assert str(second / "Rows.mac") not in record["inputs"]

        (first / "Rows.mac").unlink()
        Executor.execute(graph, paths, "objects")
        assert str(second / "Rows.mac") in Cache(paths).records["objects"]["inputs"]
        (first / "Rows.mac").write_text(".byte 2\n")
        Executor.execute(graph, paths, "objects")
        assert str(first / "Rows.mac") in Cache(paths).records["objects"]["inputs"]

    @IntegrationTestCase.cases(sourceRelative=(False, True))
    def testFirstIncludeEditAfterAssemblyCannotReachLinkOrCache(self, sourceRelative):
        root = self.temporaryDirectory()
        includes = root / "includes"
        includes.mkdir()
        unused = includes / "Unused.inc"
        unused.write_text(".byte 3\n")
        source = (includes if sourceRelative else root) / "program.s"
        assembler = Ca65Assemble() if sourceRelative else Ca65Assemble(includes=includes)
        source.write_text('.segment "CODE"\n.include "Colors.inc"\n.segment "SCENE"\n.byte 0\n')
        colors = includes / "Colors.inc"
        colors.write_text(".byte 1\n")
        paths = Output.Layout(root / ".build/sample", "sample")
        graph = Graph(
            name="sample",
            root=root,
            builds=(
                Build("objects", assembler, {"sources": Files(source)}),
                Build("link", Ld65Link(layout=sampleLayout()), {"objects": Ref("objects")}),
            ),
        )
        assemble = Ca65Assemble.transform

        def editAfterRead(rule, inputs, context):
            result = assemble(rule, inputs, context)
            stamp = colors.stat()
            colors.write_text(".byte 2\n")
            os.utime(colors, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            return result

        with patch.object(Ca65Assemble, "transform", editAfterRead), patch.object(Ld65Link, "transform") as link:
            with self.assertRaisesRegex(ValueError, "Input changed during objects: .*Colors.inc"):
                Executor.execute(graph, paths, "link")
            link.assert_not_called()
        assert not Cache(paths).records
        recovered = Executor.execute(graph, paths, "link").path.read_bytes()
        assert recovered[0x200] == 2
        assert str(unused) not in Cache(paths).records["objects"]["inputs"]
        unused.write_text(".byte 4\n")
        with patch.object(Ca65Assemble, "transform", side_effect=AssertionError("unexpected reassembly")):
            assert Executor.execute(graph, paths, "link").path.read_bytes() == recovered
        assert Executor.execute(graph, paths, "link", rebuild=True).path.read_bytes() == recovered

    def testQuotedProjectPathsTrackIncludeContents(self):
        root = self.temporaryDirectory() / "John's Atari Project"
        includes = root / "includes"
        includes.mkdir(parents=True)
        source = root / "program.s"
        source.write_text('.segment "CODE"\n.include "Colors.inc"\n.segment "SCENE"\n.byte 0\n')
        colors = includes / "Colors.inc"
        colors.write_text(".byte 1\n")
        graph = Graph(
            name="sample",
            root=root,
            builds=(
                Build("objects", Ca65Assemble(includes=includes), {"sources": Files(source)}),
                Build("link", Ld65Link(layout=sampleLayout()), {"objects": Ref("objects")}),
            ),
        )
        paths = Output.Layout(root / ".build/sample", "sample")
        # ca65 objects include timestamps. Compare the actual linked code.
        first = Executor.execute(graph, paths, "link").path.read_bytes()
        colors.write_text(".byte 2\n")
        updated = Executor.execute(graph, paths, "link").path.read_bytes()
        assert first[0x200] == 1 and updated[0x200] == 2
        assert updated == Executor.execute(graph, paths, "link", rebuild=True).path.read_bytes()

    def testInvalidNewDepfileCannotBeCached(self):
        root = self.temporaryDirectory()
        source = root / "program.s"
        source.write_text("rts")
        graph = Graph(name="sample", root=root, builds=(Build("objects", Ca65Assemble(), {"sources": Files(source)}),))
        paths = Output.Layout(root / ".build/sample", "sample")

        def assemble(command):
            Path(command[command.index("--create-dep") + 1]).write_text("invalid depfile")
            Path(command[command.index("-o") + 1]).touch()

        with patch("Library.BuildKit.Toolchain.CC65.Commands.run", side_effect=assemble):
            with self.assertRaisesRegex(ValueError, "Invalid ca65 dependency"):
                Executor.execute(graph, paths, "objects")
        assert "objects" not in Cache(paths).records
        assert Executor.execute(graph, paths, "objects").files[0].stat().st_size > 0

    def testAssemblerReportsIncludeAndBinaryDependencies(self):
        root = self.temporaryDirectory(prefix="cache includes ")
        source = root / "program.s"
        include = root / "Rows.inc"
        binary = root / "Pixels.bin"
        source.write_text('.segment "CODE"\n.include "Rows.inc"\n.incbin "Pixels.bin"\n')
        include.write_text(".byte 1\n")
        binary.write_bytes(b"\x02")
        paths = Output.Layout(root / ".build/sample", "sample")
        graph = Graph(
            name="sample",
            root=root,
            nodes=dict(source=Files(source)),
            builds=(Build("objects", Ca65Assemble(), {"sources": Ref("source")}),),
        )

        def build():
            completed = []
            Executor.execute(graph, paths, "objects", on_completed=lambda name, elapsed: completed.append(name))
            return completed

        assert build() == ["objects"]
        assert build() == []
        include.write_text(".byte 3, 4\n")
        assert build() == ["objects"]
        assert build() == []
        binary.write_bytes(b"\x05\x06")
        assert build() == ["objects"]
        next((paths.work / "objects").glob("*.d")).write_text("invalid depfile")
        assert build() == ["objects"]
        assert build() == []
