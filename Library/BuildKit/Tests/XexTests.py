"""XexTests.py
LadyBug build tests

Verify XEX serialization and bootstrap input contracts.

Ownership: Executable encoding, entry symbols and bootstrap search paths.
Dependencies: Temporary files and XEX records; no linker or game.
"""

import struct
from dataclasses import replace
from unittest.mock import patch

from Library.BuildKit.Builder.Output import Layout
from Library.BuildKit.Declarations.MemoryLayout import LinkedImage, Workspace
from Library.BuildKit.Operations import Xex
from Library.BuildKit.Operations.Transformations import PackXex
from Library.BuildKit.Toolchain.CC65 import Assembler, Linker
from Library.TestKit import IntegrationTestCase, TestCase


class XexTests(TestCase):
    def testMissingBootstrapSearchDirectoryFailsBeforeToolValidation(self):
        root = self.temporaryDirectory()
        bootstrap = Xex.Bootstrap(Workspace("workspace", "workspace_end"), includes=(root / "missing",))
        rule = PackXex(content=None, placement=None)
        with self.assertRaisesRegex(ValueError, "Assembly include directory not found"):
            rule.validate(rule.Inputs(program=LinkedImage(root / "program.bin", {}, {}), bootstrap=bootstrap), None)

    def testBootstrapValidationChecksTheCodecOnce(self):
        rule = PackXex(
            content=Xex.SelfExtractingImage.Content(("CODE",), "start"),
            placement=Xex.SelfExtractingImage.Placement(0x5000, 0xC000),
        )
        bootstrap = Xex.Bootstrap(Workspace("workspace", "workspace_end"))
        with patch.object(Xex.ZX02, "resolve_tools") as codec, patch.object(Assembler, "validate"), patch.object(
            Linker, "validate"
        ):
            rule.validate(rule.Inputs(program=None, bootstrap=bootstrap), None)
        codec.assert_called_once_with()

    def testProgramEntryErrorsNameTheSymbolBeforePacking(self):
        root = self.temporaryDirectory()
        source = root / "bootstrap.s"
        source.write_text("")
        image = Xex.SelfExtractingImage(
            content=Xex.SelfExtractingImage.Content(("CODE",), "start"),
            placement=Xex.SelfExtractingImage.Placement(0x5000, 0xC000),
            bootstrap=Xex.Bootstrap(Workspace("workspace", "workspace_end"), source=source),
        )
        for symbols, message in (
            ({}, "Missing program entry symbol: start"),
            ({"start": -1}, "16-bit address: start=-1"),
            ({"start": 0x10000}, "16-bit address: start=65536"),
            ({"start": True}, "16-bit address: start=True"),
        ):
            program = LinkedImage(root / "program.bin", symbols, {})
            with self.subTest(symbols=symbols), patch.object(Xex.ZX02, "resolve_tools"), patch.object(
                Xex.SelfExtractingImage, "_pack"
            ) as pack:
                with self.assertRaisesRegex(ValueError, message):
                    image.build(None, program, assembler=None, linker=None)
                pack.assert_not_called()
        for entry in (0, 0xFFFF):
            program = LinkedImage(
                root / "program.bin",
                {"start": entry, "workspace": 0x9000, "workspace_end": 0x9100},
                {"CODE": {"start": 0x2000, "size": 1}},
            )
            with self.subTest(entry=entry), patch.object(Xex.ZX02, "resolve_tools"), patch.object(
                Xex.SelfExtractingImage, "_pack"
            ) as pack:
                image.build(root, program, assembler=None, linker=None)
                assert pack.call_args.kwargs["entry"] == entry

        invalid = replace(image, bootstrap=replace(image.bootstrap, includes=(root / "missing",)))
        with patch.object(Xex.ZX02, "resolve_tools"), self.assertRaisesRegex(
            ValueError, "Assembly include directory not found"
        ):
            invalid.validate()

    def testAddressedBlocksAndRunAddressHaveExactEncoding(self):
        image = Xex.ImageData((Xex.Block(0x2000, b"AB"), Xex.Block(0xFFFE, b"YZ")), 0x2000)
        destination = self.temporaryDirectory() / "sample.xex"
        Xex.write(image, destination)
        expected = bytes.fromhex("ffff 0020 0120 4142 feff ffff 595a e002 e102 0020")
        assert destination.read_bytes() == expected
        assert image.size == len(expected)

    def testInvalidAddressRangesDoNotReplaceExistingOutput(self):
        destination = self.temporaryDirectory() / "sample.xex"
        destination.write_bytes(b"keep")
        for block, run in ((Xex.Block(0xFFFF, b"AB"), 0), (Xex.Block(0, b""), 0), (Xex.Block(0, b"A"), 0x10000)):
            with self.subTest(block=block, run=run), self.assertRaises(ValueError):
                Xex.write(Xex.ImageData((block,), run), destination)
            assert destination.read_bytes() == b"keep"

    def testNativeLeadRejectsUnsafePlacementAndAcceptsExactBoundary(self):
        record = dict(name="sample", start=0x200, raw=b"AAAA", packed=b"xy", lead=2)
        assert Xex.order_records([record], 0x1FE, 0x208) is None
        assert Xex.order_records([record], 0x200, 0x208) == [record]
        packed = b"\x00\x02xy" + bytes(2)
        with self.assertRaisesRegex(ValueError, "reaches unread input"):
            Xex.verify_writes([record], 0x1FE, packed)
        Xex.verify_writes([record], 0x200, packed)


class XexBootstrapIntegrationTests(IntegrationTestCase):
    def testLinkedSizeAndUnreadInputDetermineStreamStart(self):
        root = self.temporaryDirectory()
        source = root / "Loader.s"
        source.write_text(
            '.include "SelfExtractingXexBootstrap.s"\n.segment "BOOTSTRAP"\n'
            '.res STUB_SIZE - (* - bootstrap_start) - 4, $ea\n'
            '.word bootstrap_decoder_source, zx02_initial_source\n'
        )
        # The third record needs exactly 20 bytes of lead after its destination word.
        for size, entry, decoder, stream in (
            (64, 0x0200, 0x5040, 0x5140),
            (65, 0x0200, 0x5041, 0x5141),
            (64, 0x5142, 0x5040, 0x5154),
        ):
            with self.subTest(size=size, entry=entry):
                data = bytearray(65536)
                data[entry:entry + 32] = b"abcdefgh" * 4
                program = LinkedImage(
                    root / "program.bin",
                    {"entry": entry, "start": 0x9000, "end": 0x9100},
                    {"CODE": {"start": entry, "size": 32}},
                )
                program.path.write_bytes(data)
                image = Xex.SelfExtractingImage(
                    content=Xex.SelfExtractingImage.Content(("CODE",), "entry"),
                    placement=Xex.SelfExtractingImage.Placement(0x5000, 0xC000),
                    bootstrap=Xex.Bootstrap(Workspace("start", "end"), source=source, defines=(f"STUB_SIZE={size}",)),
                )
                result = image.build(root, program, assembler=Assembler(), linker=Linker())
                block = result.blocks[0]
                assert struct.unpack_from("<HH", block.data, size - 4) == (decoder, stream)
                assert struct.unpack_from("<H", block.data, stream - block.start) == (entry,)

    def testDefaultAndCustomBootstrapShareTheBundledDecoder(self):
        root = self.temporaryDirectory()
        data = bytearray(65536)
        data[0x200:0x204] = bytes((0xEA, 0xEA, 0xEA, 0x60))
        program_path = root / "program.bin"
        program_path.write_bytes(data)
        program = LinkedImage(
            program_path,
            {"entry": 0x200, "workspace": 0x9000, "workspace_end": 0x9100},
            {"CODE": {"start": 0x200, "size": 4}},
        )
        bootstrap = Xex.Bootstrap(Workspace("workspace", "workspace_end"))
        image = Xex.SelfExtractingImage(
            content=Xex.SelfExtractingImage.Content(("CODE",), "entry"),
            placement=Xex.SelfExtractingImage.Placement(0x5000, 0xC000),
            bootstrap=bootstrap,
        )
        too_small = replace(program, symbols={**program.symbols, "workspace_end": 0x90FF})
        with self.assertRaisesRegex(ValueError, "Decoder exceeds its reserved workspace"):
            image.build(root, too_small, assembler=Assembler(), linker=Linker())

        default_paths = Layout(root / "default", "sample", "sample.xex")
        default_paths.prepare()
        default = image.build(default_paths.stage("build"), program, assembler=Assembler(), linker=Linker())
        metadata = image.metadata(default_paths.stage("build"), Assembler(), Linker())
        # Every declared image output exists; every created file has an owner.
        assert all(path.exists() for path in metadata.outputs)
        generated = tuple(
            path for path in default_paths.directory.rglob("*") if path.is_file() and path.name != "owner.json"
        )
        assert all(
            any(path == output or path.is_relative_to(output) for output in metadata.outputs) for path in generated
        )
        custom_source = root / "CustomBootstrap.s"
        custom_includes = root / "includes"
        custom_includes.mkdir()
        (custom_includes / "Custom.inc").write_text(
            ".byte CUSTOM_BYTE\n"
            ".word bootstrap_decoder_source, bootstrap_program_entry, zx02_initial_source\n"
        )
        custom_source.write_text(
            '.include "SelfExtractingXexBootstrap.s"\n.segment "BOOTSTRAP"\n.include "Custom.inc"\n'
        )
        custom_paths = Layout(root / "custom", "sample", "sample.xex")
        custom_paths.prepare()
        custom = replace(
            image,
            bootstrap=replace(
                bootstrap, source=custom_source, includes=(custom_includes,), defines=("CUSTOM_BYTE=$ea",)
            ),
        ).build(custom_paths.stage("build"), program, assembler=Assembler(), linker=Linker())
        assert default.run_address == custom.run_address == 0x5000
        for paths, result in ((default_paths, default), (custom_paths, custom)):
            stub = (paths.work / "build/image/bootstrap.bin").read_bytes()
            decoder = (paths.work / "build/image/decoder.bin").read_bytes()
            assert result.blocks[0].data.startswith(stub + decoder)
            if result is custom:
                source = custom.run_address + len(stub)
                assert stub.endswith(struct.pack("<B3H", 0xEA, source, 0x0200, source + 256))
