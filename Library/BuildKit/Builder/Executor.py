"""Executor.py
LadyBug build system

Validate and execute generic build DAGs with managed output protection.

Ownership: Graph normalization, dependency order, reuse and publication.
Dependencies: Graph records, rule contracts and output storage; no tool/target policy.
"""

import inspect
import time
from dataclasses import dataclass, is_dataclass, replace
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from types import UnionType
from typing import Any, Union, get_args, get_origin, get_type_hints

from Library.BuildKit.Builder import Rules
from Library.BuildKit.Builder.Cache import Cache
from Library.BuildKit.Builder.Nodes import input_paths, Ref, resolve_paths, references


@dataclass(frozen=True)
class BuildContext:
    root: Path
    paths: object
    arguments: tuple = ()
    rebuild: bool = False
    name: str = ""
    reports: tuple[Path, ...] = ()
    output_directories: tuple[Path, ...] = ()

    @property
    def directory(self):
        """Managed intermediate directory for this stage."""
        return self.paths.stage(self.name)


class Executor:
    def __init__(self, graph, target):
        self.nodes = graph.nodes
        self.producers = {}
        for name, value in self.nodes.items():
            self._name(name)
            if references(value, include_derived=True):
                raise ValueError(f"Initial node {name!r} must contain literal values")
        for edge in graph.builds:
            self._name(edge.name)
            if edge.name in self.nodes or edge.name in self.producers:
                raise ValueError(f"Duplicate node name: {edge.name}")
            Rules.validate(edge.rule, edge.name)
            if references(edge.rule, include_derived=True):
                raise ValueError("Rule settings must be literal; use direct build inputs for references")
            if not isinstance(edge.inputs, dict):
                raise ValueError(f"Build.inputs for {edge.name!r} must be a dictionary")
            for value in edge.inputs.values():
                if not isinstance(value, Ref) and references(value, include_derived=True):
                    raise ValueError("References must be direct build inputs, not nested values")
            try:
                inspect.signature(edge.rule.input_type).bind(**edge.inputs)
            except TypeError as error:
                raise ValueError(f"Invalid inputs for {edge.name!r}: {error}") from error
            self.producers[edge.name] = edge
        if target not in self.producers:
            raise ValueError(f"Unknown build: {target}")
        self.target = target
        self.dependencies = {
            name: tuple(value.name for value in edge.inputs.values() if isinstance(value, Ref))
            for name, edge in self.producers.items()
        }
        for name, dependencies in self.dependencies.items():
            for dependency in dependencies:
                if dependency not in self.nodes and dependency not in self.producers:
                    raise ValueError(f"Unknown input {dependency!r} for {name!r}")
            self._check_inputs(name)
        try:
            order = tuple(TopologicalSorter(self.dependencies).static_order())
        except CycleError as error:
            raise ValueError(f"Build dependency cycle: {error.args[1]}") from error

        self.final = graph.result.name if graph.result is not None else None
        if self.final is not None and not issubclass(self.kind(self.final), Path):
            if graph.artifact is not None:
                raise ValueError("Target artifact result must produce a Path")
            self.final = None

        # A partial command can replace a prerequisite without requesting publication.
        needed = {target}
        artifact = {self.final} if self.final else set()
        for name in reversed(order):
            if name in needed:
                needed.update(self.dependencies.get(name, ()))
            if name in artifact:
                artifact.update(self.dependencies.get(name, ()))
        self.order = tuple(name for name in order if name in needed and name in self.producers)
        self.artifact_stages = tuple(name for name in self.order if name in artifact)

    def kind(self, name):
        return self.producers[name].rule.output_type if name in self.producers else type(self.nodes[name])

    def _check_inputs(self, name):
        """Check connection types; rules own settings and input contents."""
        edge = self.producers[name]
        hints = get_type_hints(edge.rule.input_type)
        for item, value in edge.inputs.items():
            expected = hints.get(item, Any)
            actual = self.kind(value.name) if isinstance(value, Ref) else type(value)
            if not self._matches(actual, expected):
                raise ValueError(f"Rule input {name}.{item} expects {expected}; received {actual.__name__}")

    def execute(self, context, on_completed=None):
        cache = Cache(context.paths, self.final)
        reports = []
        if self.final in self.order:
            for stage in self.artifact_stages:
                for filename in getattr(self.producers[stage].rule, "report_filenames", ()):
                    self._name(filename)
                    reports.append(context.paths.stage(stage) / filename)
        if context.rebuild:
            cache.records.clear()
        values = dict(self.nodes)
        prepared = False

        def bind(name):
            edge = self.producers[name]
            rule = edge.rule
            inputs = rule.input_type(
                **{key: values[value.name] if isinstance(value, Ref) else value for key, value in edge.inputs.items()}
            )
            return (
                rule,
                inputs,
                replace(
                    context,
                    name=name,
                    arguments=context.arguments if name == self.target else (),
                    reports=tuple(sorted(reports)) if name == self.final else (),
                ),
            )

        for name in self.order:
            rule, inputs, output_context = bind(name)
            # Explicit command options request execution even when the output is current.
            result = Cache.MISSING if output_context.arguments else cache.restore(name, rule, inputs, output_context)
            if result is not Cache.MISSING and self._valid_result(result, rule):
                values[name] = result
                continue
            started = time.perf_counter()
            rule.validate(inputs, output_context)
            if not prepared:
                context.paths.prepare(preserve=not context.rebuild)
                prepared = True
            # Replacing even one prerequisite makes the published bundle inconsistent.
            if name in self.artifact_stages:
                context.paths.invalidate()
            before = cache.begin(name, rule, inputs, output_context)
            try:
                result = rule.transform(inputs, output_context)
                if not self._valid_result(result, rule):
                    raise ValueError(
                        f"Rule {type(rule).__name__} returned an invalid output for {name!r} (wrong type or unresolved references)"
                    )
                verified = cache.verify(rule, inputs, before, output_context)
                if name == self.final:
                    # An earlier input can change while later stages run.
                    for stage in self.artifact_stages:
                        if stage in cache.records and not cache.is_current(stage, *bind(stage)):
                            raise ValueError(f"Prerequisite changed during build: {stage}")
                    result = context.paths.publish(result)
            except Exception:
                if name == self.final:
                    context.paths.invalidate()
                    context.paths.staging.unlink(missing_ok=True)
                raise
            cache.store(name, rule, inputs, result, verified)
            values[name] = result
            if on_completed is not None:
                on_completed(name, time.perf_counter() - started)
        return values[self.target]

    @staticmethod
    def _valid_result(result, rule):
        return (
            isinstance(result, rule.output_type)
            and not references(result, include_derived=True)
            and all(
                Executor._matches(type(getattr(result, name)), expected)
                for name, expected in (get_type_hints(type(result)).items() if is_dataclass(result) else ())
            )
        )

    @staticmethod
    def _matches(actual, expected):
        if expected in (Any, object):
            return True
        origin = get_origin(expected)
        if origin in (Union, UnionType):
            return any(Executor._matches(actual, option) for option in get_args(expected))
        try:
            return issubclass(actual, origin or expected)
        except TypeError as error:
            raise ValueError(f"Unsupported type annotation: {expected}") from error

    @staticmethod
    def _name(name):
        if not isinstance(name, str) or not name or Path(name).name != name or name in (".", ".."):
            raise ValueError(f"Build name must be one path component: {name!r}")


def execute(graph, paths, target, arguments=(), rebuild=False, help_only=False, on_completed=None):
    graph = resolve(graph)
    validate_output(graph, paths)
    context = BuildContext(
        graph.root, paths, tuple(arguments), rebuild, output_directories=(graph.output_root, paths.directory)
    )
    executor = Executor(graph, target)
    selected_rule = executor.producers[target].rule
    if help_only:
        help_method = getattr(selected_rule, "help", None)
        if help_method is not None:
            selected_rule.help(replace(context, name=target))
        return None
    if arguments and not getattr(selected_rule, "accepts_arguments", False):
        raise ValueError(f"Build {target!r} does not accept arguments: {' '.join(arguments)}")
    return executor.execute(context, on_completed=on_completed)


def resolve(graph):
    """Resolve every configured Path once against the project root; leave strings unchanged."""
    root = graph.root.resolve()
    return resolve_paths(replace(graph, root=root), root)


def validate_output(graph, paths):
    """Protect declared project inputs before CLI or programmatic output cleanup."""
    if paths.name != graph.name:
        raise ValueError("Output name must match the project")
    if graph.artifact is not None and paths.artifact != graph.artifact:
        raise ValueError("Output artifact must match the target filename")
    root = graph.root
    directory = paths.directory
    if not directory.is_relative_to(graph.output_root):
        raise ValueError(f"Output must be within {graph.output_root}")
    inputs = (*input_paths(graph.nodes), *input_paths(graph.builds))
    if (
        directory == root
        or directory in root.parents
        or any(directory.is_relative_to(path) or path.is_relative_to(directory) for path in inputs)
    ):
        raise ValueError("Use a dedicated build directory outside project inputs")
