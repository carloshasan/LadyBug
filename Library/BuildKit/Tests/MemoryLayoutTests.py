"""MemoryLayoutTests.py
LadyBug build tests

Verify portable layout bounds and source-pass derivation.

Ownership: Pure memory layout contracts.
Dependencies: unittest and portable declarations; no external tools.
"""

import unittest
from dataclasses import replace
from pathlib import Path

from Library.BuildKit.Declarations.MemoryLayout import MemoryRegion, Segment, SegmentKind, Workspace
from Library.BuildKit.Tests.Fixtures import sampleLayout


class MemoryLayoutTests(unittest.TestCase):
    def testInvalidRegionsSegmentsAndLimitsAreRejected(self):
        original = sampleLayout()
        invalid = (
            replace(original, regions=()),
            replace(original, regions=original.regions * 2),
            replace(original, segments=original.segments * 2),
            replace(original, regions=(MemoryRegion("RAM", -1, 0x10000),)),
            replace(original, regions=(MemoryRegion("RAM", 0, 0x10001),)),
            replace(original, regions=(MemoryRegion("RAM", 0, 0x10000, stored=False, fill=True),)),
            replace(original, segments=(Segment("BAD", "MISSING", SegmentKind.READ_ONLY),)),
            replace(original, segments=(Segment("BAD", "RAM", SegmentKind.READ_ONLY, start=0x10000),)),
            replace(original, segments=(Segment("BAD", "RAM", SegmentKind.READ_ONLY, start=0x200, limit=0x200),)),
            replace(original, segments=(Segment("BAD", "RAM", SegmentKind.ZERO_PAGE),)),
        )
        for item in invalid:
            with self.subTest(layout=item), self.assertRaises(ValueError):
                item.validate()

    def testLinkedBoundsKeepTheExclusiveLimit(self):
        allocations = dict(CODE=dict(start=0x200, size=16), SCENE=dict(start=0x1000, size=0))
        assert sampleLayout().linked_regions(allocations) == dict(CODE=allocations["CODE"])
        allocations["CODE"]["size"] = 17
        with self.assertRaisesRegex(ValueError, "CODE exceeds"):
            sampleLayout().linked_regions(allocations)
        with self.assertRaisesRegex(ValueError, "Missing linked segment"):
            sampleLayout().linked_regions({})

    def testSourcePassChangesOnlySelectedPlacement(self):
        original = sampleLayout()
        extracted = original.source_pass("SCENE", Path("source.bin"))
        assert extracted.segments[0] == original.segments[0]
        assert extracted.segments[1].start is None
        assert extracted.segments[1].limit is None
        assert extracted.regions[0].output == Path("source.bin")
        assert original.segments[1].start == 4096
        with self.assertRaisesRegex(ValueError, "Unknown source-pass"):
            original.source_pass("MISSING", Path("unused.bin"))


class WorkspaceTests(unittest.TestCase):
    def testResolutionPreservesExclusiveEndAndNamesMissingSymbols(self):
        workspace = Workspace("START", "END")
        assert workspace.resolve({"START": 0, "END": 0x10000}) == (0, 0x10000)
        for symbols, name in (({}, "START"), ({"START": 0}, "END")):
            with self.subTest(symbols=symbols), self.assertRaisesRegex(ValueError, "Missing workspace symbol: " + name):
                workspace.resolve(symbols)

    def testInvalidDeclarationsAndRangesAreRejected(self):
        for workspace in (Workspace("", "END"), Workspace("START", "START")):
            with self.subTest(workspace=workspace), self.assertRaises(ValueError):
                workspace.resolve({})
        workspace = Workspace("START", "END")
        for start, end in ((-1, 1), (1, 1), (2, 1), (0, 0x10001), (True, 2), (0, 2.5)):
            with self.subTest(start=start, end=end), self.assertRaisesRegex(ValueError, "Workspace boundaries"):
                workspace.resolve({"START": start, "END": end})
