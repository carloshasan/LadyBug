"""Targets.py
LadyBug build system

Program composition and self-extracting XEX target recipes.

Ownership: Target configuration and construction of its dependency DAG.
Dependencies: Reusable transformations, generic graph records and tool locations.
"""

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Optional

from Library.BuildKit.Builder.Builds import Build, Graph
from Library.BuildKit.Builder.Nodes import Files, Ref
from Library.BuildKit.Declarations.MemoryLayout import MemoryLayout
from Library.BuildKit.Operations import Transformations
from Library.BuildKit.Operations.Xex import Bootstrap, SelfExtractingImage
from Library.BuildKit.Toolchain.CC65 import Assembler, Linker


def _settings(declaration, implementation, **overrides):
    values = {item.name: getattr(declaration, item.name) for item in fields(implementation) if item.init}
    return implementation(**(values | overrides))


@dataclass(frozen=True, kw_only=True)
class Swift8Compilation(Transformations.Swift8Compile):
    sources: Path


@dataclass(frozen=True, kw_only=True)
class CompressedAssemblyAssets(Transformations.CompressAssemblyAssets):
    name: str = "assets"
    # Asset preparation shares its containing Program's final linker layout.
    layout: MemoryLayout = field(default=None, init=False, repr=False)


@dataclass(frozen=True, kw_only=True)
class Assembly(Transformations.Ca65Assemble):
    # Native-only programs select sources here instead of using a compilation.
    sources: Optional[Path] = None


Linking = Transformations.Ld65Link


@dataclass(frozen=True, kw_only=True)
class Program:
    compilation: Optional[Swift8Compilation] = None
    resources: tuple[Transformations.Resource, ...] = ()
    assets: Optional[CompressedAssemblyAssets] = None
    assembly: Assembly = field(default_factory=Assembly)
    linking: Linking

    def __post_init__(self):
        if (self.compilation is None) == (self.assembly.sources is None):
            raise ValueError("Program requires either compilation or native assembly sources")
        if self.assets is not None and self.compilation is None:
            raise ValueError("Compressed assembly assets require compilation output")

    def _graph(self):
        source = self.compilation.sources if self.compilation else self.assembly.sources
        builds = []
        assembly_source = Ref("sources")
        if self.compilation is not None:
            builds.append(
                Build(
                    "compile", _settings(self.compilation, Transformations.Swift8Compile), {"sources": assembly_source}
                )
            )
            assembly_source = Ref("compile")
        asset_input = {}
        if self.resources:
            builds.append(Build("resources", Transformations.GenerateResources(), {"resources": self.resources}))
            asset_input["resources"] = Ref("resources")
        if self.assets is not None:
            builds.append(
                Build(
                    self.assets.name,
                    _settings(self.assets, Transformations.CompressAssemblyAssets, layout=self.linking.layout),
                    {"sources": assembly_source, **asset_input},
                )
            )
            asset_input["assets"] = Ref(self.assets.name)
        builds.extend(
            (
                Build(
                    "assemble",
                    _settings(self.assembly, Transformations.Ca65Assemble),
                    {"sources": assembly_source, **asset_input},
                ),
                Build("link", self.linking, {"objects": Ref("assemble")}),
            )
        )
        return Graph(nodes={"sources": Files(source)}, builds=tuple(builds), result=Ref("link"))


@dataclass(frozen=True, kw_only=True)
class SelfExtractingXex:
    program: Program
    content: SelfExtractingImage.Content
    placement: SelfExtractingImage.Placement
    bootstrap: Bootstrap
    assembler: Assembler = field(default_factory=Assembler)
    linker: Linker = field(default_factory=Linker)

    def _graph(self, name):
        program = self.program._graph()
        packaging = Transformations.PackXex(
            content=self.content,
            placement=self.placement,
            assembler=self.assembler,
            linker=self.linker,
        )
        return Graph(
            nodes={**program.nodes, "bootstrap": self.bootstrap},
            builds=(
                *program.builds,
                Build("build", packaging, {"program": program.result, "bootstrap": Ref("bootstrap")}),
            ),
            result=Ref("build"),
            artifact=f"{name}.xex",
        )
