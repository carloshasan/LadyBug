"""OutputTests.py
LadyBug build tests

Verify managed cleanup and atomic artifact publication.

Ownership: Output lifecycle and input preservation contracts.
Dependencies: Temporary files and Layout; no compiler, linker or emulator.
"""

from Library.BuildKit.Builder.Output import Layout, load
from Library.TestKit import TestCase


class OutputTests(TestCase):
    def testCleanRemovesOnlyManagedOutputAndIsRepeatable(self):
        root = self.temporaryDirectory()
        paths = Layout(root / "build", "sample", "sample.xex")
        paths.prepare()
        paths.executable.write_bytes(b"executable")
        paths.artifact_manifest.write_text("manifest")
        for folder in (paths.work, paths.tests):
            (folder / "generated.bin").write_bytes(b"generated")
        unrelated = paths.directory / "keep.txt"
        unrelated.write_text("keep")
        release = root / "release.xex"
        release.write_bytes(b"release")
        assert paths.clean() is True
        for managed in (paths.work, paths.tests, paths.executable, paths.artifact_manifest):
            assert not managed.exists(), managed
        assert list(paths.state.iterdir()) == [paths.state / "owner.json"]
        assert unrelated.read_text() == "keep"
        assert release.read_bytes() == b"release"
        assert paths.clean() is False
        assert unrelated.read_text() == "keep"
        paths.prepare()
        assert unrelated.read_text() == "keep"

    def testCleanMissingOrEmptyDirectoryCreatesNothing(self):
        paths = Layout(self.temporaryDirectory() / "build", "sample")
        assert paths.clean() is False
        assert not paths.directory.exists()
        paths.directory.mkdir()
        assert paths.clean() is False
        assert not list(paths.directory.iterdir())
        paths.directory.rmdir()
        paths.directory.write_text("keep file")
        with self.assertRaisesRegex(ValueError, "not a directory"):
            paths.clean()
        assert paths.directory.read_text() == "keep file"

    def testCleanRemovesAnEmptyOwnedDirectory(self):
        paths = Layout(self.temporaryDirectory() / "build", "sample")
        paths.prepare()
        assert paths.clean() is True
        assert not paths.directory.exists()

    def testCleanRequiresMatchingOwnershipBeforeMutation(self):
        for index, marker in enumerate((None, "{", '{"name":"other","artifact":"sample"}')):
            paths = Layout(self.temporaryDirectory() / str(index), "sample")
            paths.prepare()
            paths.executable.write_bytes(b"keep executable")
            paths.artifact_manifest.write_text("keep manifest")
            preserved = paths.work / "keep.bin"
            preserved.write_bytes(b"keep work")
            ownership = paths.state / "owner.json"
            if marker is None:
                ownership.unlink()
            else:
                ownership.write_text(marker)
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                paths.clean()
            assert paths.executable.read_bytes() == b"keep executable"
            assert paths.artifact_manifest.read_text() == "keep manifest"
            assert preserved.read_bytes() == b"keep work"

    def testCleanupReplacesManagedPathsWithoutFollowingSymlinks(self):
        for operation in (Layout.clean, Layout.prepare):
            with self.subTest(operation=operation.__name__):
                root = self.temporaryDirectory()
                paths = Layout(root / "build", "sample")
                paths.prepare()
                outside = root / "outside"
                outside.mkdir()
                (outside / "keep.txt").write_text("keep")
                paths.work.rmdir()
                paths.work.symlink_to(outside, target_is_directory=True)
                paths.tests.rmdir()
                paths.tests.write_text("stale output")
                operation(paths)
                assert (outside / "keep.txt").read_text() == "keep"
                assert not paths.work.is_symlink()
                if operation is Layout.prepare:
                    assert paths.work.is_dir() and paths.tests.is_dir()

    def testCleanUsesRecordedArtifactAfterVersionChange(self):
        old = Layout(self.temporaryDirectory(), "sample", "sample.xex")
        old.prepare()
        old.executable.write_bytes(b"old build")
        current = Layout(old.directory, "sample", "sample-1.1.xex")
        current.executable.write_bytes(b"unrecorded file")
        assert current.clean() is True
        assert not old.executable.exists()
        assert current.executable.read_bytes() == b"unrecorded file"
        assert load(old.directory).artifact == old.artifact
        assert current.clean() is False

    def testPrepareInvalidatesArtifactsAndPreservesUnrelatedFiles(self):
        paths = Layout(self.temporaryDirectory() / "build", "sample")
        paths.prepare()
        manifest = paths.directory / "artifacts.json"
        manifest.write_text('{"format": 1}')
        paths.executable.write_bytes(b"old executable")
        previous = paths.work / "program.bin"
        previous.write_bytes(b"old program")
        unrelated = paths.directory / "keep.txt"
        unrelated.write_text("keep")
        paths.prepare()
        assert not manifest.exists()
        assert not paths.executable.exists()
        assert not previous.exists()
        assert unrelated.read_text() == "keep"
        assert not (paths.directory / "tools").exists()

    def testVersionCollisionLeavesBothFilesAndManagedStateIntact(self):
        old = Layout(self.temporaryDirectory(), "sample", "old.xex")
        old.prepare()
        old.executable.write_bytes(b"old")
        old.artifact_manifest.write_text("{}")
        current = Layout(old.directory, "sample", "new.xex")
        current.executable.write_bytes(b"unowned")
        for preserve in (True, False):
            with self.assertRaisesRegex(ValueError, "already occupied"):
                current.prepare(preserve=preserve)
            assert current.executable.read_bytes() == b"unowned"
            assert old.executable.read_bytes() == b"old"
            assert old.artifact_manifest.read_text() == "{}"
            assert load(old.directory) == old
        current.executable.unlink()
        current.executable.symlink_to("missing")
        with self.assertRaisesRegex(ValueError, "already occupied"):
            current.prepare()
        assert current.executable.is_symlink()
        assert load(old.directory) == old

    def testPrepareRemovesRecordedArtifactBeforeChangingVersion(self):
        old = Layout(self.temporaryDirectory(), "sample", "sample.xex")
        old.prepare()
        old.executable.write_bytes(b"old build")
        unrelated = old.directory / "release.xex"
        unrelated.write_bytes(b"keep")
        current = Layout(old.directory, "sample", "sample-1.1.xex")
        current.prepare()
        assert not old.executable.exists()
        assert load(old.directory).artifact == current.artifact
        current.executable.write_bytes(b"new build")
        current.clean()
        assert not current.executable.exists()
        assert unrelated.read_bytes() == b"keep"

    def testPublicationConsumesTemporaryStagingFile(self):
        paths = Layout(self.temporaryDirectory() / "build", "sample")
        paths.prepare()
        assert paths.staging == paths.work / "sample.tmp"
        paths.staging.write_bytes(b"candidate")
        assert paths.publish() == paths.executable
        assert paths.executable.read_bytes() == b"candidate"
        assert not paths.staging.exists()
        assert not (paths.work / "bootstrap").exists()

    def testTargetFilenameControlsPublicationAndSurvivesReload(self):
        paths = Layout(self.temporaryDirectory(), "sample", "custom-name.rom")
        paths.prepare()
        paths.staging.write_bytes(b"opaque artifact")
        assert paths.publish() == paths.directory / "custom-name.rom"
        assert paths.executable.read_bytes() == b"opaque artifact"
        assert load(paths.directory).artifact == "custom-name.rom"
        assert paths.staging.name == "custom-name.rom.tmp"
        assert not paths.staging.exists()

    def testInvalidArtifactNamesAreRejectedBeforeCreatingDirectories(self):
        directory = self.temporaryDirectory()
        for artifact in ("../outside", "/absolute", "", ".", "..", "work", "state", "tests", "artifacts.json"):
            with self.subTest(artifact=artifact), self.assertRaisesRegex(ValueError, "Artifact"):
                Layout(directory / "unused", "sample", artifact)
        assert not (directory / "unused").exists()

    def testMalformedManagedMetadataDoesNotClearExistingFiles(self):
        paths = Layout(self.temporaryDirectory(), "sample")
        paths.prepare()
        preserved = paths.work / "preserved.txt"
        preserved.write_text("keep")
        marker = paths.state / "owner.json"
        for text in ("[]", "{}", "3", "{", '{"name": false}', '{"name": "sample", "artifact": []}'):
            marker.write_text(text)
            with self.subTest(metadata=text), self.assertRaisesRegex(ValueError, "Invalid managed build metadata"):
                paths.prepare()
            assert preserved.read_text() == "keep"

    def testUnmanagedDirectoryIsNotCleared(self):
        paths = Layout(self.temporaryDirectory(), "sample")
        manifest = paths.directory / "artifacts.json"
        manifest.write_text("unrelated")
        with self.assertRaisesRegex(ValueError, "empty directory or matching managed build"):
            paths.prepare()
        assert manifest.read_text() == "unrelated"
