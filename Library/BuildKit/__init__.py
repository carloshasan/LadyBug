"""__init__.py
LadyBug build system

Public declarations and stage records for project manifests.

Ownership: Curated re-exports; implementations stay in their owning modules.
Dependencies: Build configuration, assets, memory, tools and image records.
"""

from pathlib import Path

from Library.BuildKit.Builder.Metadata import Metadata

from Library.BuildKit.Declarations.MemoryLayout import (
    LinkedImage,
    MemoryLayout,
    MemoryRegion,
    Segment,
    SegmentKind,
    Workspace,
)
from Library.BuildKit.Declarations.Project import Project
from Library.BuildKit.Declarations.Targets import (
    Assembly,
    CompressedAssemblyAssets,
    Linking,
    Program,
    SelfExtractingXex,
    Swift8Compilation,
)
from Library.BuildKit.Operations.Assets import Asset, LabeledRanges
from Library.BuildKit.Operations.Testing import TestSuite
from Library.BuildKit.Operations.Transformations import Resource
from Library.BuildKit.Operations.Xex import Block, Bootstrap, ImageData, SelfExtractingImage
from Library.BuildKit.Toolchain.CC65 import Assembler, Linker
from Library.BuildKit.Toolchain.Emulator import Emulator
from Library.BuildKit.Toolchain.Swift8 import BindStorage, ExportFieldMetadata, Swift8Compiler

__all__ = (
    "Project",
    "Program",
    "Resource",
    "Swift8Compilation",
    "CompressedAssemblyAssets",
    "Assembly",
    "Linking",
    "SelfExtractingXex",
    "Asset",
    "Assembler",
    "BindStorage",
    "Block",
    "Bootstrap",
    "Emulator",
    "TestSuite",
    "SelfExtractingImage",
    "ImageData",
    "ExportFieldMetadata",
    "LabeledRanges",
    "LinkedImage",
    "Linker",
    "Metadata",
    "MemoryLayout",
    "MemoryRegion",
    "Path",
    "Segment",
    "SegmentKind",
    "Swift8Compiler",
    "Workspace",
)
