"""Nodes.py
LadyBug build system

File inputs, symbolic references and traversal for generic build graphs.

Ownership: File inputs, references and declaration traversal.
Dependencies: Paths and immutable records; no tool execution.
"""

from collections.abc import Mapping, Sequence, Set
import inspect
from dataclasses import dataclass, fields, is_dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class Files:
    path: Path

    def validate(self):
        if not self.path.exists():
            raise ValueError(f"Input not found: {self.path}")


@dataclass(frozen=True)
class Ref:
    name: str

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Ref requires a nonempty node name")


def validate_container(value):
    """Use explicit graph containers so references and paths cannot hide in other containers."""
    if isinstance(value, (Mapping, Set)) and not isinstance(value, dict):
        raise ValueError(f"Unsupported graph container: {type(value).__name__}; use a list, tuple or dict")
    if isinstance(value, Sequence) and not isinstance(value, (tuple, list, str, bytes, bytearray, memoryview)):
        raise ValueError(f"Unsupported graph sequence: {type(value).__name__}; use a list or tuple")


def resolve_paths(value, root):
    """Resolve configured paths and recompute derived record fields."""
    validate_container(value)
    if isinstance(value, Path):
        return (root / value).resolve()
    if is_dataclass(value) and not isinstance(value, type):
        return replace(
            value, **{item.name: resolve_paths(getattr(value, item.name), root) for item in fields(value) if item.init}
        )
    if isinstance(value, tuple):
        return tuple.__new__(type(value), (resolve_paths(item, root) for item in value))
    if isinstance(value, list):
        return [resolve_paths(item, root) for item in value]
    if isinstance(value, dict):
        return {resolve_paths(key, root): resolve_paths(item, root) for key, item in value.items()}
    return value


def walk_values(value, *, include_derived=False):
    """Inspect records without constructing them or triggering their validators."""
    validate_container(value)
    yield value
    if is_dataclass(value) and not isinstance(value, type):
        children = (getattr(value, item.name) for item in fields(value) if item.init or include_derived)
    elif isinstance(value, dict):
        children = (part for pair in value.items() for part in pair)
    elif isinstance(value, (tuple, list)):
        children = value
    else:
        return
    for child in children:
        yield from walk_values(child, include_derived=include_derived)


def references(value, *, include_derived=False):
    return tuple(item for item in walk_values(value, include_derived=include_derived) if isinstance(item, Ref))


def input_paths(value, *, implementation=False, include_derived=True):
    """Protection includes derived paths; freshness uses constructor inputs only."""
    scanned = set()
    for item in walk_values(value, include_derived=include_derived):
        if isinstance(item, Path):
            yield item
        elif implementation and is_dataclass(item) and not isinstance(item, type):
            directory = Path(inspect.getfile(type(item))).parent
            if directory not in scanned:
                scanned.add(directory)
                yield from implementation_files(directory)


def implementation_files(directory):
    """Scan implementation files, excluding nested tests and Python bytecode."""
    return (
        path
        for path in directory.rglob("*")
        if path.is_file()
        and not any(part.lower() in ("tests", "__pycache__") for part in path.relative_to(directory).parts)
    )
