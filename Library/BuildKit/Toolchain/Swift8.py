"""Swift8.py
LadyBug build system

Swift8 configuration, runtime discovery and emitted-assembly adaptation.

Ownership: Swift8 settings, runtime discovery and assembly adaptation.
Dependencies: Swift8 executable, output reports and tool invocation.
"""

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from Library.BuildKit.Builder import Output
from Library.BuildKit.Toolchain import Commands


@dataclass(frozen=True)
class Swift8Compiler:
    executable: Union[str, Path] = "swift8"
    runtime: Optional[Path] = None

    def dependencies(self, environment=None):
        environment = os.environ if environment is None else environment
        executable = environment.get("SWIFT8") or self.executable
        return Commands.metadata(
            executable,
            files=(find_runtime(executable, environment=environment, runtime=self.runtime),),
            environment=("SWIFT8", "SWIFT8_RUNTIME"),
            variables=environment,
        )

    def validate(self, environment=None):
        environment = os.environ if environment is None else environment
        executable = environment.get("SWIFT8") or self.executable
        Commands.require_executable(executable, environment)
        try:
            find_runtime(executable, environment=environment, runtime=self.runtime)
        except FileNotFoundError as error:
            raise ValueError(str(error)) from error


@dataclass(frozen=True)
class ExportFieldMetadata:
    report_filenames = ("field-sizes.json",)

    sources: Path

    def validate(self):
        if not self.sources.is_dir() or not any(self.sources.rglob("*.swift8")):
            raise ValueError(f"Field sources not found: {self.sources}")

    def __call__(self, source, report_directory):
        """Export declared fields from the selected sources for regression tests."""
        owners = {path.stem for path in self.sources.rglob("*.swift8")}
        Output.write_json(report_directory / self.report_filenames[0], declared_fields(source.read_text(), owners))


@dataclass(frozen=True)
class BindStorage:
    """Bind Swift8 reservations to marked ca65 storage after metadata export."""

    layout: Path
    report: str

    @property
    def report_filenames(self):
        return (self.report,)

    def __post_init__(self):
        if (
            not isinstance(self.report, str)
            or Path(self.report).name != self.report
            or Path(self.report).suffix != ".json"
        ):
            raise ValueError("Storage report must be a JSON filename")

    def validate(self):
        self._declarations()

    def __call__(self, source, report_directory):
        declarations = self._declarations()
        text = source.read_text()
        fields = {}
        assertions = []
        for name, amount in declarations:
            pattern = r"^" + re.escape(name) + r":\s*\.res\s+(\d+)\s*$"
            matches = list(re.finditer(pattern, text, re.M))
            if len(matches) != 1:
                raise ValueError(f"Expected one compiler storage declaration: {name}")
            size = int(matches[0][1])
            text = re.sub(pattern, "", text, flags=re.M)
            fields[name] = size
            assertions.append(f'.assert {amount.strip()} = {size}, error, "{name} reservation size"')
        # Evaluate layout expressions after the assembly includes.
        text += "\n; Verify compiler-owned fields against the assembly storage layout.\n"
        text += "\n".join(assertions) + "\n"
        source.write_text(text)
        Output.write_json(report_directory / self.report, fields)
        return source

    def _declarations(self):
        if not self.layout.is_file():
            raise ValueError(f"Storage layout not found: {self.layout}")
        declarations = re.findall(
            r"^(\w+):[ \t]*\n[ \t]*\.res[ \t]+([^;\n]+?)[ \t]+; compiler-owned[ \t]*$", self.layout.read_text(), re.M
        )
        names = [name for name, _ in declarations]
        if not names or len(names) != len(set(names)):
            raise ValueError("Expected unique compiler-owned storage reservations")
        return declarations


def compile(
    sources, destination, compiler, environment=None, assembly_includes=(), verbose=False, zero_page_budget=None
):
    """Emit assembly using Swift8's simulator target without linking its host wrapper."""
    Commands.run(
        [
            compiler,
            "compile",
            *map(str, sources),
            *map(str, assembly_includes),
            "--target",
            "sim",
            *(("--zero-page-budget", str(zero_page_budget)) if zero_page_budget is not None else ()),
            *(("--verbose",) if verbose else ()),
            "-S",
            "-o",
            str(destination),
        ],
        env=environment,
        stream=verbose,
    )

    # -S still emits a simulator linker configuration; BuildKit owns final linking.
    destination.with_suffix(".cfg").unlink(missing_ok=True)
    return destination.with_suffix(".s")


def find_runtime(compiler, environment=None, runtime=None):
    """Locate the runtime using the same environment that selects/runs the compiler."""
    environment = os.environ if environment is None else environment
    executable = shutil.which(str(compiler), path=environment.get("PATH", os.defpath)) or compiler
    runtime = Path(
        environment.get("SWIFT8_RUNTIME") or runtime or Path(executable).absolute().parent.parent / "share/swift8"
    )
    if not (runtime / "swift8rt.s").is_file():
        raise FileNotFoundError(f"Swift8 runtime not found at {runtime}; set SWIFT8_RUNTIME to its directory.")
    return runtime


def declared_fields(assembly, owners):
    """Capture declared storage for selected owners, excluding compiler temporaries."""
    fields = {}
    for owner, body in re.findall(
        r"; === STRUCT (\w+):[^\n]*\n([\s\S]*?)(?=; === STRUCT|; === HAND-WRITTEN|\Z)", assembly
    ):
        if owner in owners:
            for name, size in re.findall(r"^(\w+):\s*\.res\s+(\d+)\s*$", body, re.M):
                if name in fields:
                    raise ValueError(f"Duplicate field: {name}")
                fields[name] = int(size)
    if not fields:
        raise ValueError("No declared fields found in compiler output")
    return fields
