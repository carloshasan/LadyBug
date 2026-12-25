"""ArtifactTests.py
LadyBug unit tests

Verify the test-facing artifact reader and isolated memory construction.

Ownership: Artifact API unit tests.
Dependencies: unittest and temporary build metadata; no game or emulator.
"""

import json
from unittest.mock import patch

from Library.TestKit import Artifacts, Atari800Emulator, MemoryImage, TestCase
from Library.TestKit.Framework.Fixtures import makeArtifacts


class ArtifactTests(TestCase):
    def setUp(self):
        self.root = self.temporaryDirectory()
        data = bytearray(65536)
        data[0x200] = 0x60
        self.artifacts = makeArtifacts(self.root / "build", data)

    def testArtifactApiResolvesMetadataAndSymbols(self):
        assert self.artifacts.readXex() == b"xex"
        assert self.artifacts.readProgram()[512] == 96
        assert self.artifacts.layout["CODE"] == dict(start=512, size=1)
        assert self.artifacts.symbols["alias"] == 513
        assert "alias" not in self.artifacts.linkedLabels
        assert self.artifacts.outputDirectory() == self.artifacts.directory / "tests"
        assert self.artifacts.outputDirectory("sample") == self.artifacts.directory / "tests" / "sample"

    def testLegacyManifestAndSymbolValuesRemainReadable(self):
        symbols = self.artifacts.directory / "symbols.json"
        symbols.write_text(json.dumps(dict(labels={"entry": 0x200}, values={"entry": 0x200, "alias": 0x201})))
        legacy = self.artifacts.directory / "test-manifest.json"
        self.artifacts.manifest.rename(legacy)
        artifacts = Artifacts.load(self.artifacts.directory)
        assert artifacts.manifest == legacy
        assert artifacts.symbols == {"entry": 0x200, "alias": 0x201}
        assert artifacts.linkedLabels == {"entry": 0x200}

    def testMalformedManifestsNameTheirFile(self):
        manifest = self.artifacts.manifest
        valid = json.loads(manifest.read_text())
        invalid = (
            [],
            {"format": 1},
            {**valid, "format": True},
            {**valid, "program": None},
            {**valid, "symbols": []},
            {**valid, "program": "../outside.bin"},
            {**valid, "metadata": []},
            {**valid, "metadata": {"../outside": "layout.json"}},
            {**valid, "metadata": {"layout": None}},
        )
        for value in invalid:
            manifest.write_text(json.dumps(value))
            with self.subTest(value=value), self.assertRaises(ValueError) as error:
                Artifacts.load(manifest)
            assert str(manifest) in str(error.exception)
        manifest.write_text("{")
        with self.assertRaises(ValueError) as error:
            Artifacts.load(manifest)
        assert str(manifest) in str(error.exception)

    def testReportPresenceDoesNotHideMissingDeclaredFiles(self):
        assert self.artifacts.hasReport("layout")
        assert not self.artifacts.hasReport("missing")
        (self.artifacts.directory / "layout.json").unlink()
        assert self.artifacts.hasReport("layout")
        with self.assertRaises(FileNotFoundError):
            self.artifacts.readReport("layout")

    def testMemoryInstancesDoNotShareWritableBytes(self):
        first = MemoryImage.fromArtifacts(self.artifacts)
        second = MemoryImage.fromArtifacts(self.artifacts)
        first.writeByte("entry", 0xEA)
        assert second.readByte("entry") == 96
        assert self.artifacts.readProgram()[512] == 96

    def testFactoryImagesDoNotShareWritableSymbolOverrides(self):
        first = MemoryImage.fromArtifacts(self.artifacts)
        second = MemoryImage.fromArtifacts(self.artifacts)
        first.symbols["entry"] = 0x222
        first.symbols["localAlias"] = 0x333
        assert second.symbol("entry") == self.artifacts.symbols["entry"] == 0x200
        assert "localAlias" not in second.symbols
        assert "localAlias" not in self.artifacts.symbols

    def testReportNamesCannotEscapeTheReportsDirectory(self):
        for name in ("../outside", "a/b", "a\\b", "..", ""):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.artifacts.readReport(name)

    def testOutputDirectoryRejectsEscapingSymlinks(self):
        outside = self.root / "outside"
        outside.mkdir()
        preserved = outside / "report.json"
        preserved.write_text("keep")
        tests = self.artifacts.directory / "tests"
        tests.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Test output escapes"):
            self.artifacts.outputDirectory("suite")
        tests.unlink()
        tests.mkdir()
        (tests / "suite").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Test output escapes"):
            self.artifacts.outputDirectory("suite")
        assert preserved.read_text() == "keep"

    def testNestedOutputPathsValidateTheActualSessionDirectory(self):
        expected = self.artifacts.directory / "tests/suite/boot"
        assert self.artifacts.outputDirectory("suite", "boot") == expected
        for invalid in ("", "..", "../outside", "/outside", None):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "path components"):
                self.artifacts.outputDirectory("suite", invalid)
        outside = self.root / "outside"
        outside.mkdir()
        preserved = outside / "monitor.log"
        preserved.write_text("keep")
        expected.parent.mkdir(parents=True)
        expected.symlink_to(outside, target_is_directory=True)
        with patch.object(
            Atari800Emulator, "validateEnvironment", side_effect=AssertionError("tool checked")
        ) as environment:
            with self.assertRaisesRegex(ValueError, "Test output escapes"):
                Atari800Emulator.fromArtifacts(self.artifacts, "ntsc", runName="suite", outputName="boot")
            environment.assert_not_called()
        assert preserved.read_text() == "keep"
