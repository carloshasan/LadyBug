"""AssetsIntegrationTests.py
LadyBug build integration tests

Verify assembly inputs flow through range extraction and ZX02.

Ownership: Compressed assembly asset recipe and tool search-path contracts.
Dependencies: ca65/ld65 and temporary files; no Swift8 compiler or game.
"""

import json
from dataclasses import replace
from unittest.mock import patch

from Library.BuildKit import Assembler, LabeledRanges, Linker, MemoryLayout, MemoryRegion, Segment, SegmentKind
from Library.BuildKit.Builder.Executor import BuildContext
from Library.BuildKit.Builder.Output import Layout
from Library.BuildKit.Declarations.MemoryLayout import LinkedImage
from Library.BuildKit.Operations import Assets
from Library.BuildKit.Operations.Transformations import CompressAssemblyAssets, PreparedAssembly
from Library.BuildKit.Toolchain import ZX02
from Library.TestKit import IntegrationTestCase


class AssetsIntegrationTests(IntegrationTestCase):

    def testMissingSearchDirectoryFailsBeforeAssetOutput(self):
        root = self.temporaryDirectory()
        recipe = CompressAssemblyAssets(
            segment="ASSET",
            ranges=LabeledRanges("*Assets", "__START", "__END"),
            layout=MemoryLayout((MemoryRegion("RAM", 0, 65536),), (Segment("ASSET", "RAM", SegmentKind.READ_ONLY),)),
        )
        inputs = recipe.input_type(sources=PreparedAssembly((root / "program.s",)))
        for setting in ("includes", "include_directories", "binary_include_directories"):
            invalid = replace(recipe, **{setting: (root / "missing",)})
            with self.subTest(setting=setting), patch.object(Assembler, "validate") as tool:
                with self.assertRaisesRegex(ValueError, "Assembly include directory not found"):
                    invalid.validate(inputs, BuildContext(root, Layout(root / "output", "assets")))
                tool.assert_not_called()
            assert not (root / "output").exists()

    def testAssemblyRangesCompressWithoutChangingLinkedBytes(self):
        root = self.temporaryDirectory()
        sources, headers, binaries = (root / name for name in ("sources", "headers", "binary"))
        for folder in (sources, headers, binaries):
            folder.mkdir()
        (headers / "Rows.inc").write_text(".byte $12,$34\n")
        (binaries / "tail.bin").write_bytes(b"Vx")
        source = sources / "SampleAssets.s"
        source.write_text(
            '.segment "ASSET"\n'
            '.export SampleAssets__START, SampleAssets__END, Raw__START, Raw__END\n'
            'SampleAssets__START:\n.include "Rows.inc"\n.incbin "tail.bin"\nSampleAssets__END:\n'
            'Raw__START:\n.byte "12345"\nRaw__END:\n'
        )

        layout = MemoryLayout(
            regions=(MemoryRegion("RAM", 0, 65536, fill=True),),
            segments=(Segment("ASSET", "RAM", SegmentKind.READ_ONLY, start=512),),
        )
        recipe = CompressAssemblyAssets(
            segment="ASSET",
            ranges=(
                LabeledRanges("*Assets", "__START", "__END"),
                LabeledRanges("Raw", "__START", "__END"),
            ),
            layout=layout,
            assembler=Assembler(),
            include_directories=(headers,),
            binary_include_directories=(binaries,),
            linker=Linker(),
        )
        recipe_inputs = recipe.input_type(sources=PreparedAssembly((source,)))
        files = recipe.transform(
            recipe_inputs, replace(BuildContext(root, Layout(root, "sample")), name="assets")
        ).files
        assert len(files) == 2
        decoded = ZX02.decompress(files[0])
        assert decoded == b"\x12\x34Vx"
        assert files[0].with_suffix(".bin").read_bytes() == decoded
        assert ZX02.decompress(files[1]) == b"12345"
        records = json.loads((files[0].parents[1] / "compression.json").read_text())["records"]
        assert [record["raw_bytes"] for record in records] == [4, 5]

    def testDuplicateAssetNamesFailBeforeWritingFiles(self):
        root = self.temporaryDirectory()
        source = root / "source.bin"
        source.write_bytes(b"1234")
        image = LinkedImage(source, {"Data__START": 0, "Data__END": 4}, {})
        group = LabeledRanges("Data", "__START", "__END")
        with self.assertRaisesRegex(ValueError, "unique"):
            Assets.compress(image, (group, replace(group, pattern="*")), root / "files", root / "report.json")
        image = LinkedImage(source, {"Data__START": 0, "Data__END": 2, "data__START": 2, "data__END": 4}, {})
        with self.assertRaisesRegex(ValueError, "unique"):
            Assets.compress(image, (replace(group, pattern="*"),), root / "files", root / "report.json")
        assert not (root / "files").exists()

    def testLinkedSelectionDoesNotDependOnSourceFilenames(self):
        ranges = LabeledRanges("*Scene", "__START", "__END")
        selected = Assets.discover(
            ranges,
            {
                "SecondScene__END": 8,
                "FirstScene__START": 0,
                "SecondScene__START": 4,
                "FirstScene__END": 4,
                "Unrelated__START": 0,
            },
        )
        assert [asset.name for asset in selected] == ["FirstScene", "SecondScene"]
        with self.assertRaisesRegex(ValueError, "No linked asset ranges"):
            Assets.discover(ranges, {"Unrelated__START": 0})

    def testMissingEitherBoundaryIsNotSilentlySkipped(self):
        root = self.temporaryDirectory()
        binary = root / "source.bin"
        binary.write_bytes(b"1234")
        ranges = LabeledRanges("*Scene", "__START", "__END")
        for suffix, value, missing in (("__START", 0, "end"), ("__END", 4, "start")):
            symbols = {"SampleScene" + suffix: value}
            image = LinkedImage(binary, symbols, {})
            selected = Assets.discover(ranges, symbols)
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, f"Missing {missing} symbol"):
                Assets.compress(image, selected, root / "files", root / "report.json")
