"""CC65.py
LadyBug build system

Assembly and linking through the cc65 toolchain's ca65 and ld65 tools.

Ownership: Tool locations, object files, images and linked metadata.
Dependencies: ca65, ld65 and tool invocation.
"""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Union

from Library.BuildKit.Builder.Metadata import Metadata
from Library.BuildKit.Declarations.MemoryLayout import LinkedImage, MemoryLayout, SegmentKind
from Library.BuildKit.Toolchain import Commands


def _dependencies(path):
    # ca65 escapes spaces in Make prerequisites. Quotes are literal filename characters.
    line = path.read_text().replace("\\\n", " ").partition("\n")[0]
    parts = re.split(r":[ \t]+", line, maxsplit=1)
    if len(parts) != 2 or not all(parts):
        raise ValueError(f"Invalid ca65 dependency file: {path}")
    return [Path(name.replace(r"\ ", " ")) for name in re.split(r"(?<!\\)[ \t]+", parts[1])]


@dataclass(frozen=True)
class Assembler:
    executable: Union[str, Path] = "ca65"

    def validate(self):
        Commands.require_executable(os.environ.get("CA65") or self.executable)

    def dependencies(self, directory):
        files = []
        for dependency_file in directory.rglob("*.d") if directory.exists() else ():
            try:
                files.extend(_dependencies(dependency_file))
            except ValueError:
                # A damaged old depfile changes the output digest. Rebuild it from source.
                continue
        return Commands.metadata(
            os.environ.get("CA65") or self.executable, files=files, environment=("CA65", "CA65_INC", "CC65_HOME")
        )

    def assemble(
        self, source, destination, include_directories=(), binary_include_directories=(), defines=(), debug=False
    ):
        validate_include_directories(include_directories, binary_include_directories)
        command = [os.environ.get("CA65") or self.executable]
        for definition in defines:
            command += ["-D", definition]
        if debug:
            command.append("-g")
        for directory in include_directories:
            command += ["-I", str(directory)]
        for directory in binary_include_directories:
            command += ["--bin-include-dir", str(directory)]
        dependency_file = Path(destination).with_suffix(".d")
        Commands.run([*command, "--create-dep", str(dependency_file), str(source), "-o", str(destination)])
        if not dependency_file.is_file():
            raise ValueError(f"Missing ca65 dependency file: {dependency_file}")
        dependencies = _dependencies(dependency_file)
        if Path(source) not in dependencies or not all(item.is_file() for item in dependencies):
            raise ValueError(f"Invalid ca65 dependency paths in {dependency_file}")
        return Path(destination)

    def assemble_sources(
        self, sources, directory, *, include_directories=(), binary_include_directories=(), defines=(), includes=()
    ):
        """Assemble explicit source files into an isolated directory; return object paths."""
        sources = tuple(sources)
        if not sources:
            raise ValueError("No assembly sources configured")
        validate_include_directories(includes, include_directories, binary_include_directories)
        directory.mkdir(parents=True, exist_ok=True)
        include_directories = (*include_directories, *_include_directories(includes), *_source_directories(sources))
        return tuple(
            self.assemble(
                source,
                directory / f"{index:03d}-{source.stem}.o",
                include_directories=include_directories,
                binary_include_directories=binary_include_directories,
                defines=defines,
                debug=True,
            )
            for index, source in enumerate(sources)
        )


@dataclass(frozen=True)
class Linker:
    executable: Union[str, Path] = "ld65"

    def validate(self):
        Commands.require_executable(os.environ.get("LD65") or self.executable)

    def dependencies(self):
        return Commands.metadata(os.environ.get("LD65") or self.executable, environment=("LD65", "CC65_HOME"))

    def link(self, objects, destination, label_file, *, layout: MemoryLayout, defines=()):
        self.validate()
        configuration = destination.with_name(destination.stem + ".linker.cfg")
        configuration.write_text(render_layout(layout))
        Commands.run(
            [
                os.environ.get("LD65") or self.executable,
                "-C",
                str(configuration),
                *(arg for definition in defines for arg in ("-D", definition)),
                *map(str, objects),
                "-o",
                str(destination),
                "-Ln",
                str(label_file),
            ]
        )
        symbols = read_labels(label_file)
        allocations = {}
        for segment in layout.segments:
            keys = tuple(f"__{segment.name}_{suffix}__" for suffix in ("RUN", "SIZE"))
            if any(key not in symbols for key in keys):
                raise ValueError(f"Missing linked segment metadata: {segment.name}")
            allocations[segment.name] = dict(start=symbols[keys[0]], size=symbols[keys[1]])
        return LinkedImage(destination, symbols, layout.linked_regions(allocations))


def render_layout(layout):
    """Translate the portable layout into ld65 syntax; no parsing or comment directives."""
    layout.validate()
    kinds = {
        SegmentKind.READ_ONLY: "ro",
        SegmentKind.READ_WRITE: "rw",
        SegmentKind.UNINITIALIZED: "bss",
        SegmentKind.ZERO_PAGE: "zp",
    }
    lines = ["MEMORY {"]
    for region in layout.regions:
        output = json.dumps(str(region.output)) if region.output is not None else ("%O" if region.stored else '""')
        options = [f"file={output}", f"start=${region.start:04x}", f"size=${region.size:04x}"]
        if region.fill:
            options.append("fill=yes")
        lines.append(f"    {region.name}: " + ", ".join(options) + ";")
    lines.append("}\nSEGMENTS {")
    for segment in layout.segments:
        options = [f"load={segment.region}", f"type={kinds[segment.kind]}", "define=yes"]
        if segment.start is not None:
            options.append(f"start=${segment.start:04x}")
        lines.append(f"    {segment.name}: " + ", ".join(options) + ";")
    lines.append("}\n")
    return "\n".join(lines)


def validate_include_directories(*groups):
    """Reject missing search roots before assembly or managed output cleanup."""
    for group in groups:
        for directory in ((group,) if isinstance(group, Path) else group):
            if not directory.is_dir():
                raise ValueError(f"Assembly include directory not found: {directory}")


def _include_directories(roots):
    roots = (roots,) if isinstance(roots, Path) else roots
    return sorted({path.parent for root in roots for pattern in ("*.s", "*.inc") for path in root.rglob(pattern)})


def _source_directories(sources):
    return tuple(dict.fromkeys(source.parent for source in sources))


def include_metadata(roots, sources, directories=(), *, exclude=()):
    # ca65 resolves nested includes relative to the including file. Inventory
    # names throughout each search tree and leave content selection to depfiles.
    roots = (roots,) if isinstance(roots, Path) else tuple(roots)
    trees = set(roots).union(directories, _source_directories(sources))
    if os.environ.get("CA65_INC"):
        trees.add(Path(os.environ["CA65_INC"]).resolve())

    # Walk each root independently so explicitly consumed generated inputs
    # remain visible even when the project contains its own output directory.
    skip = trees.union(exclude)
    names = []
    for root in trees:
        for folder, children, files in os.walk(root):
            folder = Path(folder)
            children[:] = [
                name for name in children if name not in (".git", "__pycache__") and folder / name not in skip
            ]
            names.extend(folder / name for name in files if (folder / name).is_file())
    return Metadata(source_trees=tuple(sorted(trees)), inventory=tuple(sorted(names)))


def read_labels(path):
    return {name.lstrip("."): int(address, 16) for _, address, name in map(str.split, path.read_text().splitlines())}
