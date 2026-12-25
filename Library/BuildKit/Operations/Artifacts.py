"""Artifacts.py
LadyBug build system

Describe linked artifacts for external tools and tests.

Ownership: Normalized linked symbols and relative artifact manifest generation.
Dependencies: Linked program metadata, optional compiler assembly and output layout.
"""

from Library.BuildKit.Builder import Output
from Library.BuildKit.Toolchain.Symbols import Symbols


def export(context, program):
    paths = context.paths
    symbols = context.directory / "symbols.json"
    metadata = {}
    for source in context.reports:
        if source == symbols or source.suffix != ".json":
            raise ValueError(f"Invalid artifact report: {source}")
        if not source.is_file():
            raise ValueError(f"Missing artifact report: {source}")
        name = source.stem
        relative = str(source.relative_to(paths.directory))
        if name in metadata:
            raise ValueError(f"Duplicate report {name}: {metadata[name]}, {relative}")
        metadata[name] = relative
    assembly = "\n".join(source.read_text() for source in program.sources)
    values = Symbols(program.symbols, assembly)
    constants = {name: value for name, value in values.items() if name not in program.symbols}
    Output.write_json(symbols, dict(labels=program.symbols, constants=constants))
    manifest = dict(
        format=1,
        program=str(program.path.relative_to(paths.directory)),
        xex=str(paths.executable.relative_to(paths.directory)),
        symbols=str(symbols.relative_to(paths.directory)),
        metadata=metadata,
    )
    Output.write_json(paths.artifact_manifest, manifest)
