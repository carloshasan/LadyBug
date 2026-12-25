"""Assets.py
LadyBug build system

Compress configured linked ranges directly with ZX02.

Ownership: Asset names, linked range selection and compression.
Dependencies: Linked images, output reports and ZX02.
"""

from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from Library.BuildKit.Builder import Output
from Library.BuildKit.Toolchain import ZX02


@dataclass(frozen=True)
class Asset:
    name: str
    start_symbol: str
    end_symbol: str


@dataclass(frozen=True)
class LabeledRanges:
    pattern: str
    start_suffix: str
    end_suffix: str

    def validate(self):
        if not self.pattern or not self.start_suffix or not self.end_suffix:
            raise ValueError("Asset pattern and boundary suffixes must be nonempty")
        if self.start_suffix == self.end_suffix:
            raise ValueError("Asset boundary suffixes must differ")


def validate(segment, ranges):
    """Check extraction/compression settings before output cleanup."""
    ZX02.resolve_tools()
    if not segment or Path(segment).name != segment or segment in (".", ".."):
        raise ValueError(f"Asset segment must be one path component: {segment}")
    if not ranges:
        raise ValueError("No asset ranges configured")
    explicit_names = []
    for group in ranges:
        if isinstance(group, LabeledRanges):
            group.validate()
        elif isinstance(group, Asset):
            explicit_names.append(group.name)
        else:
            raise ValueError("Expected LabeledRanges or Asset")
    if explicit_names:
        validate_names(explicit_names)


def discover(ranges, symbols):
    """Find linked boundary pairs; either boundary selects a range so missing mates fail."""
    ranges.validate()
    names = set()
    for symbol in symbols:
        for suffix in (ranges.start_suffix, ranges.end_suffix):
            if symbol.endswith(suffix):
                name = symbol[: -len(suffix)]
                if fnmatchcase(name, ranges.pattern):
                    names.add(name)
    if not names:
        raise ValueError(f"No linked asset ranges match {ranges.pattern!r}")
    return tuple(Asset(name, name + ranges.start_suffix, name + ranges.end_suffix) for name in sorted(names))


def compress(image, ranges, directory, report):
    """Resolve all groups before writing files so output names are unique across groups."""
    assets = []
    for group in ranges:
        if isinstance(group, LabeledRanges):
            assets.extend(discover(group, image.symbols))
        else:
            assets.append(group)
    validate_names(asset.name for asset in assets)
    directory.mkdir(parents=True, exist_ok=True)
    data = image.path.read_bytes()
    records = []
    files = []
    for asset in assets:
        for boundary, symbol in (("start", asset.start_symbol), ("end", asset.end_symbol)):
            if symbol not in image.symbols:
                raise ValueError(f"Missing {boundary} symbol {symbol!r} for asset {asset.name!r} ({image.path})")
        start, end = image.symbols[asset.start_symbol], image.symbols[asset.end_symbol]
        if not 0 <= start < end <= len(data):
            raise ValueError(f"Invalid linked span for asset: {asset.name}")
        raw = data[start:end]
        raw_path = directory / (asset.name + ".bin")
        packed_path = directory / (asset.name + ".zx02")
        raw_path.write_bytes(raw)
        packed, _ = ZX02.compress(raw_path, packed_path)
        files.append(packed_path)
        records.append(dict(label=asset.start_symbol, raw_bytes=len(raw), packed_bytes=len(packed)))
    manifest = dict(source=str(image.path), records=records)
    Output.write_json(report, manifest)
    return tuple(files)


def validate_names(names):
    """Resource and compressed asset filenames must also work on case-insensitive volumes."""
    seen = set()
    for name in names:
        if not name or name == ".." or Path(name).name != name:
            raise ValueError(f"Asset name must be one filename component: {name}")
        key = name.casefold()
        if key in seen:
            raise ValueError(f"Asset names must be unique ignoring case: {name}")
        seen.add(key)
    if not seen:
        raise ValueError("Expected at least one asset")
