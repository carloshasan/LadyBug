"""Xex.py
LadyBug build system

Build addressed image blocks and serialize them as an Atari XEX.

The caller selects stored regions and a disposable 256-byte decoder workspace.
The supplied loader must implement the BOOTSTRAP/UNPACK segments and linker
symbols used here. Host checks protect every unread compressed input byte.

Ownership: Bootstrap packaging, decoder placement and unread-input safety.
Dependencies: Assembly, linking, output layout, ZX02 and the supplied loader ABI.
"""

from dataclasses import dataclass, field
from pathlib import Path

from Library.BuildKit.Builder import Output
from Library.BuildKit.Builder.Metadata import Metadata
from Library.BuildKit.Declarations.MemoryLayout import (
    LinkedImage,
    MemoryLayout,
    MemoryRegion,
    Segment,
    SegmentKind,
    Workspace,
)
from Library.BuildKit.Toolchain import ZX02
from Library.BuildKit.Toolchain.CC65 import include_metadata, validate_include_directories

DECODER_PAGE_BYTES = 256


@dataclass(frozen=True)
class Block:
    start: int
    data: bytes

    @property
    def length(self):
        return len(self.data)


@dataclass(frozen=True)
class ImageData:
    blocks: tuple
    run_address: int

    @property
    def size(self):
        """XEX size including record headers, signature and RUNAD."""
        return 8 + sum(4 + block.length for block in self.blocks)


def write(image: ImageData, destination):
    """Write image blocks in order, followed by RUNAD; reject invalid address ranges."""
    if not 0 <= image.run_address <= 0xFFFF:
        raise ValueError("XEX run address must fit 16 bits")
    records = (*image.blocks, Block(0x02E0, image.run_address.to_bytes(2, "little")))
    data = bytearray(b"\xff\xff")
    for block in records:
        end = block.start + block.length
        if not (0 <= block.start <= 0xFFFF and block.length > 0 and end <= 0x10000):
            raise ValueError("XEX block must be nonempty and fit the 16-bit address space")
        data.extend(block.start.to_bytes(2, "little"))
        data.extend((end - 1).to_bytes(2, "little"))
        data.extend(block.data)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)


@dataclass(frozen=True)
class Bootstrap:
    source: Path = field(
        default=Path(__file__).resolve().parents[1] / "Resources/SelfExtractingXexBootstrap.s", kw_only=True
    )
    workspace: Workspace
    includes: tuple = ()
    defines: tuple = ()

    @property
    def include_roots(self):
        return (Path(__file__).resolve().parents[1] / "Resources", *self.includes)


@dataclass(frozen=True)
class SelfExtractingImage:
    report_filenames = ("xex.json",)

    @dataclass(frozen=True)
    class Content:
        segments: tuple
        entry_symbol: str

    @dataclass(frozen=True)
    class Placement:
        minimum_load_address: int
        load_end_exclusive: int

    content: Content
    placement: Placement
    bootstrap: Bootstrap

    def validate(self):
        """Check compression/bootstrap declarations without building the program."""
        validate_include_directories(self.bootstrap.includes)
        segments = self.content.segments
        if not segments or len(set(segments)) != len(segments):
            raise ValueError("Compressed image segments must be nonempty and unique")
        self.bootstrap.workspace.validate()
        if not 0x200 <= self.placement.minimum_load_address < self.placement.load_end_exclusive <= 0xC000:
            raise ValueError("unsafe load window")
        ZX02.resolve_tools()
        if not self.bootstrap.source.is_file():
            raise ValueError(f"Bootstrap source not found: {self.bootstrap.source}")

    def metadata(self, directory, assembler, linker, *, exclude=()):
        return (
            Metadata(outputs=(directory,))
            + include_metadata(self.bootstrap.include_roots, (self.bootstrap.source,), exclude=exclude)
            + assembler.dependencies(directory)
            + linker.dependencies()
            + ZX02.dependencies()
        )

    def build(self, directory, program: LinkedImage, *, assembler, linker):
        """Build compressed load blocks and bootstrap from the linked program."""
        self.validate()
        entry_symbol = self.content.entry_symbol
        if entry_symbol not in program.symbols:
            raise ValueError(f"Missing program entry symbol: {entry_symbol}")
        entry = program.symbols[entry_symbol]
        if type(entry) is not int or not 0 <= entry <= 0xFFFF:
            raise ValueError(f"Program entry must be a 16-bit address: {entry_symbol}={entry!r}")
        for name in self.content.segments:
            if name not in program.regions and program.symbols.get(f"__{name}_SIZE__") != 0:
                raise ValueError(f"Unknown compressed image segment: {name}")
        regions = {name: region for name, region in program.regions.items() if name in self.content.segments}
        return self._pack(directory, program, regions, entry=entry, assembler=assembler, linker=linker)

    def _pack(self, directory, program, regions, *, entry, assembler, linker):
        code_start, workspace_end = self.bootstrap.workspace.resolve(program.symbols)
        if code_start < 0x200:
            raise ValueError("invalid decoder address")
        if workspace_end - code_start < DECODER_PAGE_BYTES:
            raise ValueError("Decoder exceeds its reserved workspace")
        if code_start < 0xD800 and code_start + DECODER_PAGE_BYTES > 0xD000:
            raise ValueError("decoder reaches hardware I/O")

        report_path = directory / self.report_filenames[0]
        report_path.unlink(missing_ok=True)
        binary = program.path.read_bytes()
        if len(binary) != 65536:
            raise ValueError("expected a flat 64 KB linked image")
        if not any(region["start"] <= entry < region["start"] + region["size"] for region in regions.values()):
            raise ValueError("Entry is not in a stored region")

        load_start = self.placement.minimum_load_address
        image_dir = directory / "image"
        records = _compress_regions(image_dir, regions, binary, code_start)

        payload, order, stub_bytes, decoder_bytes = self._build_header(
            image_dir, records, code_start, entry, assembler, linker
        )
        header_bytes = len(payload)
        data_start = load_start + header_bytes
        packed = b"".join(record["start"].to_bytes(2, "little") + record["packed"] for record in order) + bytes(2)
        if code_start < data_start + len(packed) and code_start + DECODER_PAGE_BYTES > load_start:
            raise ValueError("Decoder workspace overlaps the loaded bootstrap or compressed input")
        verify_writes(order, data_start, packed)
        (image_dir / "streams.bin").write_bytes(packed)

        payload.extend(packed)

        image = ImageData((Block(load_start, bytes(payload)),), load_start)
        report = dict(
            xex_bytes=image.size,
            stored_program_bytes=sum(len(r["raw"]) for r in order),
            packed_bytes=len(packed),
            header_bytes=header_bytes,
            bootstrap_bytes=stub_bytes,
            decoder_bytes=decoder_bytes,
            load_start=load_start,
            load_end_exclusive=load_start + len(payload),
            runad=image.run_address,
            program_start=entry,
            decoder_start=code_start,
            basic_disabled_at_load_required=load_start < 0xC000 and load_start + len(payload) > 0xA000,
            copy_order=[r["name"] for r in order],
        )
        Output.write_json(report_path, report)
        return image

    def _build_header(self, directory, records, code_start, entry, assembler, linker):
        """Link once to size the loader. Only extra overlap padding requires a second link."""
        profile = self.placement
        bootstrap = self.bootstrap
        load_start = profile.minimum_load_address
        layout = MemoryLayout(
            regions=(
                MemoryRegion(
                    "BOOT", load_start, profile.load_end_exclusive - load_start, output=directory / "bootstrap.bin"
                ),
                MemoryRegion("UNPACK", code_start, DECODER_PAGE_BYTES, output=directory / "decoder.bin"),
            ),
            segments=(
                Segment("BOOTSTRAP", "BOOT", SegmentKind.READ_ONLY),
                Segment("UNPACK", "UNPACK", SegmentKind.READ_WRITE),
            ),
        )
        objects = assembler.assemble_sources(
            (bootstrap.source,),
            directory / "assembly",
            includes=bootstrap.include_roots,
            defines=(*bootstrap.defines, f"bootstrap_program_entry=${entry:04x}"),
        )

        def link(padding):
            return linker.link(
                objects,
                directory / "bootstrap.bin",
                directory / "bootstrap.lbl",
                layout=layout,
                defines=(f"bootstrap_padding={padding}",),
            )

        image = link(0)
        stub_bytes = image.symbols["__BOOTSTRAP_SIZE__"]
        minimum = stub_bytes + DECODER_PAGE_BYTES
        packed_bytes = 2 + sum(2 + len(record["packed"]) for record in records)
        header_bytes, order = _place_records(records, profile, minimum, packed_bytes)
        if header_bytes != minimum:
            link(header_bytes - minimum)

        stub = (directory / "bootstrap.bin").read_bytes()
        decoder = (directory / "decoder.bin").read_bytes()
        if len(stub) != stub_bytes or len(decoder) > DECODER_PAGE_BYTES:
            raise ValueError("Invalid linked loader size")
        header = bytearray(header_bytes)
        header[:stub_bytes] = stub
        header[stub_bytes : stub_bytes + len(decoder)] = decoder
        return header, order, stub_bytes, len(decoder)


def order_records(records, start, end):
    """Choose the lowest-address record whose writes cannot reach unread input."""
    pending = sorted(records, key=lambda record: record["start"])
    order = []
    cursor = start
    while pending:
        for record in pending:
            destination = record["start"]
            if destination >= end or cursor + 2 - destination >= record["lead"]:
                break
        else:
            return None
        pending.remove(record)
        order.append(record)
        cursor += 2 + len(record["packed"])
    return order


def verify_writes(order, data_start, packed):
    """Check native overlap bounds and packet preservation, then compare installed RAM."""
    memory = bytearray(65536)
    end = data_start + len(packed)
    memory[data_start:end] = packed
    cursor = data_start
    for record in order:
        header = record["start"].to_bytes(2, "little")
        if memory[cursor : cursor + 2] != header:
            raise ValueError(f"Packed record header was overwritten: {record['name']}")
        cursor += 2
        encoded = record["packed"]
        if memory[cursor : cursor + len(encoded)] != encoded:
            raise ValueError(f"Compressed stream was overwritten: {record['name']}")
        destination = record["start"]
        if destination < end and cursor - destination < record["lead"]:
            raise ValueError(f"Expansion of {record['name']} reaches unread input")
        memory[destination : destination + len(record["raw"])] = record["raw"]
        cursor += len(encoded)
    if not (memory[cursor : cursor + 2] == bytes(2) and cursor + 2 == end):
        raise ValueError("Packed container terminator or length mismatch")
    for record in order:
        at = record["start"]
        if memory[at : at + len(record["raw"])] != record["raw"]:
            raise ValueError(f"Expanded bytes differ: {record['name']}")


def _compress_regions(directory, regions, binary, code_start):
    """Compress validated nonoverlapping regions and retain native overlap margins."""
    directory.mkdir(parents=True, exist_ok=True)
    records = []
    occupied = set()
    for name, region in regions.items():
        start, size = region["start"], region["size"]
        end = start + size
        if not (0 < size and 0x200 <= start < end <= 0x10000):
            raise ValueError((name, region))
        if start < 0xD800 and end > 0xD000:
            raise ValueError("destination reaches hardware I/O")
        if not (end <= code_start or start >= code_start + DECODER_PAGE_BYTES):
            raise ValueError("destination overwrites decoder")
        addresses = set(range(start, end))
        if occupied & addresses:
            raise ValueError(("overlapping linked regions", name))
        occupied.update(addresses)
        raw = binary[start:end]
        raw_path = directory / (name + ".bin")
        packed_path = directory / (name + ".zx02")
        raw_path.write_bytes(raw)
        packed, lead = ZX02.compress(raw_path, packed_path)
        records.append(dict(name=name, start=start, raw=raw, packed=packed, lead=lead))

    return records


def _place_records(records, profile, minimum_header, packed_bytes):
    """Find the first read-safe header size and record order in the load window."""
    load_start = profile.minimum_load_address
    # Only padding changes between attempts; no target buffer or new RAM region.
    maximum_header = profile.load_end_exclusive - load_start - packed_bytes
    for header_bytes in range(minimum_header, maximum_header + 1):
        data_start = load_start + header_bytes
        order = order_records(records, data_start, data_start + packed_bytes)
        if order is not None:
            return header_bytes, order
    raise ValueError("no read-safe forward ZX02 placement inside loader window")
