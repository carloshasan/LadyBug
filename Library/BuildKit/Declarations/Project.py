"""Project.py
LadyBug build system

Generic project identity, target composition and command configuration.

Ownership: Project paths and optional test/run bindings to the target result.
Dependencies: Target graph protocol, reusable command transformations and runner.
"""

import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional, Protocol

from Library.BuildKit.Builder.Builds import Build, Graph
from Library.BuildKit.Operations import Transformations
from Library.BuildKit.Operations.Testing import TestSuite
from Library.BuildKit.Toolchain.Emulator import Emulator


class _Target(Protocol):
    def _graph(self, name: str) -> Graph:
        """Describe the target's dependencies without executing tools."""
        ...


@dataclass(frozen=True, kw_only=True)
class Project:
    name: str
    target: _Target
    version: Optional[str] = None
    tests: Optional[TestSuite] = None
    launcher: Optional[Emulator] = None
    root: Path = field(default_factory=lambda: Path(sys.argv[0]).resolve().parent)
    output_root: Path = Path(".build")

    def __post_init__(self):
        if self.version is not None and (
            not isinstance(self.version, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]*", self.version) is None
        ):
            raise ValueError("Project version must be a nonempty filename-safe string")

    def _graph(self):
        if not callable(getattr(self.target, "_graph", None)):
            raise ValueError("Project target must describe a build graph")
        target = self.target._graph(self.name)
        if not isinstance(target, Graph) or target.result is None:
            raise ValueError("Target must return a Graph with a result")
        artifact = target.artifact
        if self.version is not None and artifact is not None:
            path = Path(artifact)
            artifact = str(path.with_name(f"{path.stem}-{self.version}{path.suffix}"))
        builds = list(target.builds)
        commands = [target.result.name]
        executable = target.result
        if self.tests is not None:
            builds.append(Build("test", Transformations.RunTests(suite=self.tests), {"executable": executable}))
            commands.append("test")
        if self.launcher is not None:
            builds.append(Build("run", Transformations.RunEmulator(emulator=self.launcher), {"executable": executable}))
            commands.append("run")
        return replace(
            target,
            name=self.name,
            target_name=type(self.target).__name__,
            root=self.root,
            output_root=self.output_root,
            artifact=artifact,
            result=target.result,
            builds=tuple(builds),
            commands=tuple(commands),
        )

    def main(self):
        from Library.BuildKit.Builder import Runner

        return Runner.run(self._graph())
