"""Builds.py
LadyBug build system

Build bindings and project graph configuration.

Ownership: Inputs, generated nodes and DAG declarations; no tool execution.
Dependencies: Generic nodes and rule contracts.
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path

from Library.BuildKit.Builder.Nodes import Ref
from Library.BuildKit.Builder.Rules import Rule


@dataclass(frozen=True)
class Build:
    name: str
    rule: Rule
    inputs: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Graph:
    name: str = ""
    nodes: dict = field(default_factory=dict)
    builds: tuple = ()
    artifact: str | None = None
    result: Ref | None = None
    root: Path = field(default_factory=lambda: Path(sys.argv[0]).resolve().parent)
    output_root: Path = Path(".build")
    target_name: str | None = None  # Optional declaration identity for graph inspection.
    commands: tuple[str, ...] | None = None  # None lists all builds in the main help group.

    def __post_init__(self):
        if not isinstance(self.nodes, dict):
            raise ValueError("Graph.nodes must be a dictionary of initial values")
        if any(not isinstance(node, Build) for node in self.builds):
            raise ValueError("Graph.builds must contain transformations")

        if self.result is not None:
            if not isinstance(self.result, Ref) or self.result.name not in {build.name for build in self.builds}:
                raise ValueError("Target result must name a generated build")
        if self.artifact is not None and self.result is None:
            raise ValueError("A target artifact requires a declared result")
        if self.commands is not None and (
            len(self.commands) != len(set(self.commands))
            or any(name not in {build.name for build in self.builds} for name in self.commands)
        ):
            raise ValueError("Graph commands must name unique generated builds")
