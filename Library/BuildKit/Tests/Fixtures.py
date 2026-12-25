"""Fixtures.py
LadyBug build tests

Small assembly/data fixtures for layout and linker contracts.

Ownership: BuildKit test inputs; no tool execution.
Dependencies: Portable memory declarations.
"""

from Library.BuildKit.Declarations.MemoryLayout import MemoryLayout, MemoryRegion, Segment, SegmentKind


def sampleLayout():
    return MemoryLayout(
        regions=(MemoryRegion("RAM", 0, 0x10000, fill=True),),
        segments=(
            Segment("CODE", "RAM", SegmentKind.READ_ONLY, start=0x200, limit=0x210),
            Segment("SCENE", "RAM", SegmentKind.READ_ONLY, start=0x1000, limit=0x1010),
        ),
    )
