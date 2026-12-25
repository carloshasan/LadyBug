"""CoreMetadataTests.py
LadyBug unit tests

Verify independent Core field metadata and regression baselines.

Ownership: Lady Bug Core metadata regression tests.
Dependencies: unittest and synthetic artifact metadata.
"""

import json

from Library.TestKit import TestCase
from Library.TestKit.Framework.Fixtures import makeArtifacts
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class CoreMetadataTests(TestCase):

    def testBaselineKeepsFieldsAbsentFromCurrentComponentSelection(self):
        root = self.temporaryDirectory()
        old = {"OldActor__x": 1}
        new = {"NewActor__x": 1}
        for name, metadata in (("baseline", old), ("candidate", new)):
            makeArtifacts(root / name, metadata={"field-sizes": metadata})
        assert LadyBugMachine.coreFields(root / "baseline", old) == old
        assert LadyBugMachine.coreFields(root / "candidate", new) == new

    def testMissingOrInvalidMetadataRequiresExplicitRecovery(self):
        artifacts = makeArtifacts(self.temporaryDirectory() / "build")
        with self.assertRaisesRegex(ValueError, "rebuild at the matching revision"):
            LadyBugMachine.coreFields(artifacts.directory, {})
        artifacts = makeArtifacts(artifacts.directory, metadata={"field-sizes": {}})
        report = artifacts.directory / "field-sizes.json"
        for value in ({}, [], {"field": 0}, {"field": True}, {"missing": 1}):
            with self.subTest(value=value):
                report.write_text(json.dumps(value))
                with self.assertRaises(ValueError):
                    LadyBugMachine.coreFields(artifacts.directory, {"field": 10})

    def testLegacyBaselineReportRemainsReadable(self):
        directory = self.temporaryDirectory()
        fields = {"Actor__x": 1}
        for report in ("core-fields", "field-metadata"):
            artifacts = makeArtifacts(directory, metadata={report: fields})
            assert LadyBugMachine.coreFields(artifacts.directory, fields) == fields
        artifacts = makeArtifacts(artifacts.directory, metadata={"core-fields": fields, "field-sizes": {"Actor__x": 2}})
        assert LadyBugMachine.coreFields(artifacts.directory, fields) == {"Actor__x": 2}

    def testMissingPreferredReportDoesNotFallBackToLegacyData(self):
        directory = self.temporaryDirectory()
        fields = {"Actor__x": 1}
        artifacts = makeArtifacts(directory, metadata={"field-sizes": fields, "core-fields": fields})
        (artifacts.directory / "field-sizes.json").unlink()
        with self.assertRaisesRegex(ValueError, "rebuild at the matching revision"):
            LadyBugMachine.coreFields(artifacts.directory, fields)
