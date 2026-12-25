"""Transformations.py
LadyBug build system

Built-in transformations for 6502 compilation, assembly, linking and XEX packaging.

Ownership: Rule configuration, typed inputs/outputs and tool operations.
Dependencies: Typed input/result records, asset compression, memory layout and XEX operations.
"""

import os
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

from Library import terminalText
from Library.BuildKit.Builder import Output
from Library.BuildKit.Builder.Metadata import Metadata
from Library.BuildKit.Builder.Nodes import Files
from Library.BuildKit.Declarations.MemoryLayout import LinkedImage, MemoryLayout
from Library.BuildKit.Operations import Artifacts, Assets, Testing, Xex
from Library.BuildKit.Toolchain import CC65, Commands, Swift8, ZX02
from Library.BuildKit.Toolchain.CC65 import Assembler, Linker
from Library.BuildKit.Toolchain.Emulator import Emulator
from Library.BuildKit.Toolchain.Swift8 import Swift8Compiler


def _check_output_layout(layout):
    if isinstance(layout, MemoryLayout) and any(region.output is not None for region in layout.regions):
        raise ValueError("Link stages own their output files; omit MemoryRegion.output")


@dataclass(frozen=True)
class PreparedAssembly:
    sources: tuple[Path, ...]
    include_directories: tuple = ()
    runtime_objects: tuple = ()

    def validate(self):
        if not self.sources:
            raise ValueError("No prepared assembly sources configured")
        CC65.validate_include_directories(self.include_directories)
        for source in (*self.sources, *self.runtime_objects):
            if not source.is_file():
                raise ValueError(f"Prepared assembly input not found: {source}")


@dataclass(frozen=True)
class AssetFiles:
    files: tuple[Path, ...]


@dataclass(frozen=True)
class Resource:
    source: Path
    encoder: Callable[[Path, str], tuple[str, str, bytes]]
    name: Optional[str] = field(default=None, kw_only=True)
    auto_incbin: bool = field(default=True, kw_only=True)

    @property
    def base_name(self):
        name = self.source.stem if self.name is None else self.name
        if not name.isascii() or not name.isidentifier():
            raise ValueError(f"{self.source}: expected a ca65 identifier for the resource name, got {name!r}")
        return name


@dataclass(frozen=True)
class GenerateResources:
    description = "Generate assembly resources"

    @dataclass(frozen=True)
    class Inputs:
        resources: tuple

    input_type = Inputs
    output_type = AssetFiles

    def metadata(self, inputs, context):
        dependencies = []
        for item in inputs.resources:
            discover = getattr(item.encoder, "dependencies", None)
            if discover is not None:
                dependencies.extend(discover(item.source))
        return Metadata(inputs=tuple(dependencies), outputs=(context.directory,))

    def validate(self, inputs, context):
        if not inputs.resources:
            raise ValueError("Expected at least one resource")
        sources = {}
        for item in inputs.resources:
            key = item.base_name.casefold()
            if key in sources:
                raise ValueError(f"Resource names must be unique ignoring case: {sources[key]} and {item.source}")
            sources[key] = item.source
            if not item.source.is_file():
                raise ValueError(f"Resource not found: {item.source}")

    def transform(self, inputs, context):
        # Encode each declaration once. References can point forward or share an input.
        encoded = []
        by_source = {}
        for item in inputs.resources:
            result = item.encoder(item.source, item.base_name)
            encoded.append((item, result))
            by_source.setdefault(item.source.resolve(), []).append((item, result[2]))

        def resolve(path):
            matches = by_source.get(path.resolve())
            if not matches:
                raise ValueError(f"No resource declared for {path}")
            if len(matches) != 1:
                raise ValueError(f"Ambiguous resource reference to {path}")
            return matches[0]

        for item, (_, _, payload) in encoded:
            validate = getattr(item.encoder, "validate_references", None)
            if validate is not None:
                validate(item.source, payload, resolve)

        context.directory.mkdir(parents=True, exist_ok=True)
        files = []
        for item, (metadata, placement, payload) in encoded:
            name = item.base_name
            include = context.directory / (name + ".inc")
            binary = context.directory / (name + ".bin")
            include.write_text(metadata + placement if item.auto_incbin else metadata, encoding="ascii")
            binary.write_bytes(payload)
            files.extend((include, binary))
        return AssetFiles(tuple(files))


@dataclass(frozen=True)
class ObjectFiles:
    files: tuple[Path, ...]
    sources: tuple[Path, ...]

    def validate(self):
        if not self.files:
            raise ValueError("No object files configured")
        for source in (*self.files, *self.sources):
            if not source.is_file():
                raise ValueError(f"Link input not found: {source}")


@dataclass(frozen=True)
class Swift8Compile:
    description = "Compile Swift8 sources"
    accepts_arguments = True

    def help(self, context):
        print(terminalText("COMPILER FLAGS"))
        print("  -v, --verbose  Recompile and show Swift8 pass details and tools")

    @dataclass(frozen=True)
    class Inputs:
        sources: Files

    compiler: Swift8Compiler = field(default_factory=Swift8Compiler)
    assembler: Assembler = field(default_factory=Assembler)

    input_type = Inputs
    zero_page_budget: Optional[int] = None
    verbose: bool = False
    environment: dict = field(default_factory=dict)
    assembly_includes: Sequence[Path] = ()
    assembly_processor: Optional[object] = None
    exports: Sequence = ()
    output_type = PreparedAssembly

    def __post_init__(self):
        budget = self.zero_page_budget
        if budget is not None and (type(budget) is not int or not 0 <= budget <= 256):
            raise ValueError("Swift8 zero-page budget must be an integer from 0 to 256 bytes")

    @property
    def report_filenames(self):
        return tuple(
            name
            for owner in (*self.exports, self.assembly_processor)
            for name in getattr(owner, "report_filenames", ())
        )

    def effective_environment(self):
        """Apply invocation settings without modifying the tool or process environment."""
        return dict(os.environ, **self.environment)

    def metadata(self, inputs, context):
        sources = tuple(sorted(inputs.sources.path.rglob("*.swift8")))
        return (
            Metadata(
                inputs=sources, outputs=(context.directory,), source_trees=(inputs.sources.path,), inventory=sources
            )
            + self.compiler.dependencies(self.effective_environment())
            + self.assembler.dependencies(context.directory)
        )

    def validate(self, inputs, context):
        """Check declared compiler inputs without creating output or invoking tools."""
        for argument in context.arguments:
            if argument not in ("-v", "--verbose"):
                raise ValueError(f"Unknown compiler option: {argument}")
        if not inputs.sources.path.is_dir() or not any(inputs.sources.path.rglob("*.swift8")):
            raise ValueError(f"No Swift8 sources found: {inputs.sources.path}")
        self.compiler.validate(environment=self.effective_environment())
        self.assembler.validate()
        for source in self.assembly_includes:
            if not source.is_file():
                raise ValueError(f"Assembly include not found: {source}")
        for export in self.exports:
            export.validate()
        if self.assembly_processor is not None:
            self.assembly_processor.validate()
        reports = set()
        for name in self.report_filenames:
            if name in reports:
                raise ValueError(f"Conflicting metadata export report: {name}")
            reports.add(name)

    def transform(self, inputs, context):
        """Compile sources and prepare their runtime objects."""
        paths = context.paths
        destination = context.directory / (paths.name + ".sim")
        compiler, assembler = self.compiler, self.assembler
        reports = context.directory
        destination.parent.mkdir(parents=True, exist_ok=True)
        environment = self.effective_environment()
        executable = environment.get("SWIFT8") or compiler.executable
        runtime = Swift8.find_runtime(executable, environment=environment, runtime=compiler.runtime)
        runtime_object = assembler.assemble(
            runtime / "swift8rt.s", destination.parent / "swift8rt.o", include_directories=(runtime,)
        )
        source = Swift8.compile(
            sorted(inputs.sources.path.rglob("*.swift8")),
            destination,
            compiler=executable,
            environment=environment,
            zero_page_budget=self.zero_page_budget,
            assembly_includes=self.assembly_includes,
            verbose=self.verbose or bool(context.arguments),
        )
        # Export declarations before storage binding removes compiler reservations.
        for export in self.exports:
            export(source, reports)
        if self.assembly_processor is not None:
            source = self.assembly_processor(source, reports)
        # Swift8 includes swift8mul.s when the program uses runtime multiplication.
        directories = [companion.parent for companion in self.assembly_includes]
        directories.append(runtime)
        return PreparedAssembly((source,), tuple(dict.fromkeys(directories)), (runtime_object,))


@dataclass(frozen=True, kw_only=True)
class CompressAssemblyAssets:
    description = "Prepare compressed assembly assets"

    @dataclass(frozen=True)
    class Inputs:
        sources: PreparedAssembly
        resources: Optional[AssetFiles] = None

    layout: MemoryLayout
    assembler: Assembler = field(default_factory=Assembler)
    linker: Linker = field(default_factory=Linker)

    input_type = Inputs
    segment: str
    ranges: Union[tuple, Assets.LabeledRanges]
    includes: Union[Path, Sequence[Path]] = ()
    include_directories: tuple = ()
    binary_include_directories: tuple = ()
    defines: Sequence[str] = ()
    output_type = AssetFiles
    report_filenames = ("compression.json",)

    def __post_init__(self):
        if isinstance(self.ranges, Assets.LabeledRanges):
            object.__setattr__(self, "ranges", (self.ranges,))
        _check_output_layout(self.layout)

    def metadata(self, inputs, context):
        return (
            _assembly_metadata(self, inputs.sources, context, inputs.resources)
            + self.linker.dependencies()
            + ZX02.dependencies()
        )

    def validate(self, inputs, context):
        CC65.validate_include_directories(self.includes, self.include_directories, self.binary_include_directories)
        self.layout.validate()
        inputs.sources.validate()
        Assets.validate(self.segment, self.ranges)
        self.assembler.validate()
        self.linker.validate()

    def transform(self, inputs, context):
        directory = context.directory
        directory.mkdir(parents=True, exist_ok=True)
        binary = directory / "assets.bin"
        objects = _assemble(self, inputs.sources, directory / "objects", inputs.resources)
        image = self.linker.link(
            objects, binary, directory / "assets.lbl", layout=self.layout.source_pass(self.segment, binary)
        )
        files = Assets.compress(image, self.ranges, directory / "assets", directory / self.report_filenames[0])
        return AssetFiles(files)


@dataclass(frozen=True)
class Ca65Assemble:
    description = "Assemble program objects"

    @dataclass(frozen=True)
    class Inputs:
        sources: Union[Files, PreparedAssembly]
        assets: Optional[AssetFiles] = None
        resources: Optional[AssetFiles] = None

    assembler: Assembler = field(default_factory=Assembler)

    input_type = Inputs
    includes: Union[Path, Sequence[Path]] = ()
    include_directories: tuple = ()
    binary_include_directories: tuple = ()
    defines: Sequence[str] = ()
    output_type = ObjectFiles

    @staticmethod
    def _prepared(node):
        if isinstance(node, PreparedAssembly):
            return node
        files = tuple(sorted(node.path.rglob("*.s"))) if node.path.is_dir() else (node.path,)
        if not files:
            raise ValueError(f"No assembly sources found: {node.path}")
        return PreparedAssembly(files)

    def metadata(self, inputs, context):
        prepared = self._prepared(inputs.sources)
        metadata = _assembly_metadata(self, prepared, context, inputs.assets, inputs.resources)
        if isinstance(inputs.sources, Files) and inputs.sources.path.is_dir():
            metadata += Metadata(
                inputs=prepared.sources, inventory=prepared.sources, source_trees=(inputs.sources.path,)
            )
        return metadata

    def validate(self, inputs, context):
        CC65.validate_include_directories(self.includes, self.include_directories, self.binary_include_directories)
        if isinstance(inputs.sources, Files):
            inputs.sources.validate()
        self._prepared(inputs.sources).validate()
        self.assembler.validate()

    def transform(self, inputs, context):
        prepared = self._prepared(inputs.sources)
        objects = _assemble(self, prepared, context.directory, inputs.assets, inputs.resources)
        return ObjectFiles(objects, prepared.sources)


@dataclass(frozen=True)
class Ld65Link:
    description = "Link the program image"

    @dataclass(frozen=True)
    class Inputs:
        objects: ObjectFiles

    layout: MemoryLayout
    linker: Linker = field(default_factory=Linker)

    input_type = Inputs
    output_type = LinkedImage
    report_filenames = ("layout.json",)

    def __post_init__(self):
        _check_output_layout(self.layout)

    def metadata(self, inputs, context):
        return Metadata(outputs=(context.directory,)) + self.linker.dependencies()

    def validate(self, inputs, context):
        self.layout.validate()
        inputs.objects.validate()
        self.linker.validate()

    def transform(self, inputs, context):
        paths = context.paths
        directory = context.directory
        directory.mkdir(parents=True, exist_ok=True)
        image = self.linker.link(
            inputs.objects.files,
            directory / (paths.name + ".bin"),
            directory / (paths.name + ".lbl"),
            layout=self.layout,
        )
        Output.write_json(directory / self.report_filenames[0], image.regions)
        return replace(image, sources=inputs.objects.sources)


@dataclass(frozen=True, kw_only=True)
class PackXex:
    description = "Build a self-extracting XEX"

    @dataclass(frozen=True)
    class Inputs:
        program: LinkedImage
        bootstrap: Xex.Bootstrap

    assembler: Assembler = field(default_factory=Assembler)
    linker: Linker = field(default_factory=Linker)

    input_type = Inputs
    content: Xex.SelfExtractingImage.Content
    placement: Xex.SelfExtractingImage.Placement
    output_type = Path

    report_filenames = Xex.SelfExtractingImage.report_filenames

    def _image(self, bootstrap):
        return Xex.SelfExtractingImage(content=self.content, placement=self.placement, bootstrap=bootstrap)

    def metadata(self, inputs, context):
        paths = context.paths
        return self._image(inputs.bootstrap).metadata(
            context.directory, self.assembler, self.linker, exclude=context.output_directories
        ) + Metadata(inputs=context.reports, outputs=(paths.artifact_manifest,))

    def validate(self, inputs, context):
        self._image(inputs.bootstrap).validate()
        self.assembler.validate()
        self.linker.validate()

    def transform(self, inputs, context):
        paths = context.paths
        program = inputs.program
        packaged = self._image(inputs.bootstrap).build(
            context.directory, program, assembler=self.assembler, linker=self.linker
        )
        Xex.write(packaged, paths.staging)
        Artifacts.export(context, program)
        return paths.staging


@dataclass(frozen=True)
class RunTests:
    description = "Run project tests"
    reports_progress = True
    suite: Testing.TestSuite

    @dataclass(frozen=True)
    class Inputs:
        executable: Path

    input_type = Inputs
    output_type = Path
    accepts_arguments = True

    def help(self, context):
        command = Testing.command(self.suite, context.root, context.arguments)
        environment = {
            **os.environ,
            "TESTKIT_HELP_COMMAND": f"python3 {Path(sys.argv[0]).name} {context.name}",
            "TESTKIT_EXAMPLES_HEADING": terminalText("EXAMPLES"),
        }
        result = Commands.run(command, env=environment)
        print(terminalText("TEST FLAGS"))
        print(result.stdout, end="")

    def validate(self, inputs, context):
        if inputs.executable.resolve() != context.paths.executable:
            raise ValueError("Test executable must match this build's artifact bundle")

    def transform(self, inputs, context):
        paths = context.paths
        if not paths.artifact_manifest.is_file():
            raise ValueError("Test artifacts are missing; use --build to create them")
        Testing.run(self.suite, context.root, paths.artifact_manifest, context.arguments)
        return paths.artifact_manifest


@dataclass(frozen=True)
class RunEmulator:
    description = "Launch the program"

    @dataclass(frozen=True)
    class Inputs:
        executable: Path

    emulator: Emulator

    input_type = Inputs
    output_type = int

    def validate(self, inputs, context):
        Commands.require_executable(self.emulator.executable_name())

    def transform(self, inputs, context):
        self.emulator.run(inputs.executable)
        return 0


def _assembly_directories(rule, prepared, *groups):
    asset_directories = tuple(dict.fromkeys(path.parent for group in groups if group for path in group.files))
    return (
        (*asset_directories, *prepared.include_directories, *rule.include_directories),
        (*asset_directories, *rule.binary_include_directories),
    )


def _assembly_metadata(rule, prepared, context, *groups):
    headers, binaries = _assembly_directories(rule, prepared, *groups)
    return (
        Metadata(outputs=(context.directory,))
        + CC65.include_metadata(
            rule.includes, prepared.sources, (*headers, *binaries), exclude=context.output_directories
        )
        + rule.assembler.dependencies(context.directory)
    )


def _assemble(rule, prepared, directory, *groups):
    headers, binaries = _assembly_directories(rule, prepared, *groups)
    objects = rule.assembler.assemble_sources(
        prepared.sources,
        directory,
        include_directories=headers,
        binary_include_directories=binaries,
        includes=rule.includes,
        defines=rule.defines,
    )
    return (*objects, *prepared.runtime_objects)
