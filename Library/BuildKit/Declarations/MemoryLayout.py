"""MemoryLayout.py
LadyBug build system

Backend-independent 6502 memory layout and linked image records.

Ownership: Region/segment declarations, source-pass layouts and linked bounds.
Dependencies: Python dataclasses, enums and paths; no toolchain backend.
"""

import re
from dataclasses import dataclass, replace
from enum import Enum, auto
from pathlib import Path
from typing import Optional


class SegmentKind(Enum):
    READ_ONLY = auto()
    READ_WRITE = auto()
    UNINITIALIZED = auto()
    ZERO_PAGE = auto()


@dataclass(frozen=True)
class Workspace:
    start_symbol: str
    end_symbol: str

    def validate(self):
        names = (self.start_symbol, self.end_symbol)
        if any(not isinstance(name, str) or not name.strip() for name in names) or names[0] == names[1]:
            raise ValueError("Workspace requires distinct, nonempty boundary symbols")

    def resolve(self, symbols):
        """Resolve a nonempty, exclusive-end workspace within the 6502 address space."""
        self.validate()
        for name in (self.start_symbol, self.end_symbol):
            if name not in symbols:
                raise ValueError(f"Missing workspace symbol: {name}")
        start, end = symbols[self.start_symbol], symbols[self.end_symbol]
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= 0x10000:
            raise ValueError("Workspace boundaries must form a nonempty 16-bit range")
        return start, end


@dataclass(frozen=True)
class MemoryRegion:
    name: str
    start: int
    size: int
    stored: bool = True
    fill: bool = False
    output: Optional[Path] = None


@dataclass(frozen=True)
class Segment:
    name: str
    region: str
    kind: SegmentKind
    start: Optional[int] = None
    limit: Optional[int] = None  # Exclusive end, checked against the linked allocation.


@dataclass(frozen=True)
class LinkedImage:
    path: Path
    symbols: dict
    regions: dict
    sources: tuple[Path, ...] = ()


@dataclass(frozen=True)
class MemoryLayout:
    regions: tuple[MemoryRegion, ...]
    segments: tuple[Segment, ...]

    def validate(self):
        for entries, category in ((self.regions, "region"), (self.segments, "segment")):
            names = [entry.name for entry in entries]
            if (
                not names
                or len(names) != len(set(names))
                or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) for name in names)
            ):
                raise ValueError(f"Memory layout requires unique, valid {category} names")
        regions = {region.name: region for region in self.regions}
        for region in self.regions:
            if (
                type(region.start) is not int
                or type(region.size) is not int
                or not 0 <= region.start < region.start + region.size <= 0x10000
            ):
                raise ValueError(f"Invalid memory region: {region.name}")
            if not region.stored and (region.fill or region.output is not None):
                raise ValueError(f"Unstored region cannot have output or fill: {region.name}")
        for segment in self.segments:
            if segment.region not in regions or not isinstance(segment.kind, SegmentKind):
                raise ValueError(f"Invalid segment region or kind: {segment.name}")
            region = regions[segment.region]
            if segment.start is not None and (
                type(segment.start) is not int or not region.start <= segment.start < region.start + region.size
            ):
                raise ValueError(f"Segment start outside region: {segment.name}")
            start = region.start if segment.start is None else segment.start
            if segment.limit is not None and (
                type(segment.limit) is not int or not start < segment.limit <= region.start + region.size
            ):
                raise ValueError(f"Invalid segment limit: {segment.name}")
            if segment.kind == SegmentKind.ZERO_PAGE and region.start + region.size > 0x100:
                raise ValueError(f"Zero-page segment outside zero page: {segment.name}")

    def linked_regions(self, allocations):
        """Check backend-normalized addresses and sizes, preserving declaration order."""
        self.validate()
        regions = {region.name: region for region in self.regions}
        result = {}
        for segment in self.segments:
            if segment.name not in allocations:
                raise ValueError(f"Missing linked segment metadata: {segment.name}")
            allocation = allocations[segment.name]
            start, size = allocation["start"], allocation["size"]
            region = regions[segment.region]
            if not region.start <= start <= start + size <= region.start + region.size:
                raise ValueError(f"Linked segment outside region: {segment.name}")
            if segment.start is not None and start != segment.start:
                raise ValueError(f"Linked segment start mismatch: {segment.name}")
            if segment.limit is not None and start + size > segment.limit:
                raise ValueError(f"{segment.name} exceeds its ${segment.limit:04x} memory limit: {allocation}")
            if size:
                result[segment.name] = allocation
        return result

    def source_pass(self, segment_name, output):
        """Extract one segment at file offset zero, retaining the other declarations."""
        self.validate()
        if segment_name not in {segment.name for segment in self.segments}:
            raise ValueError(f"Unknown source-pass segment: {segment_name}")
        names = {region.name for region in self.regions}
        name = segment_name + "_SOURCE"
        while name in names:
            name += "_"
        return MemoryLayout(
            (MemoryRegion(name, 0, 0x10000, output=output), *self.regions),
            tuple(
                (replace(segment, region=name, start=None, limit=None) if segment.name == segment_name else segment)
                for segment in self.segments
            ),
        )
