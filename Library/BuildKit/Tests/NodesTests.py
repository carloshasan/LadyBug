"""NodesTests.py
LadyBug build tests

Verify read-only reference collection and binding of constructor-owned values.

Ownership: Generic reference traversal and derived dataclass field contracts.
Dependencies: Synthetic records and the executor's path binder; no tools.
"""

import unittest
from collections import UserDict, UserList
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import patch

from Library.BuildKit.Builder.Executor import resolve_paths
from Library.BuildKit.Builder.Nodes import Files, Ref, input_paths, references


class NodesTests(unittest.TestCase):
    def testImplementationDirectoryIsScannedOncePerTraversal(self):
        source = Path("main.s")
        with patch("Library.BuildKit.Builder.Nodes.implementation_files") as scan:
            for filename in ("first.py", "second.py"):
                scan.return_value = (Path(filename),)
                paths = input_paths((Files(source), Ref("main")), implementation=True)
                assert tuple(paths) == (Path(filename), source)
        assert scan.call_count == 2

    def testUnsupportedContainersCannotHidePathsOrReferences(self):
        values = (
            UserList([Path("input.s")]),
            UserList([Ref("source")]),
            range(2),
            UserDict({"source": Path("input.s")}),
            {Path("input.s")},
            frozenset((Ref("source"),)),
        )
        visitors = (
            references,
            lambda value: resolve_paths(value, Path("/tmp")),
            lambda value: tuple(input_paths(value)),
        )
        for value in values:
            for visit in visitors:
                with self.subTest(value=value, visit=visit), self.assertRaisesRegex(
                    ValueError, "Unsupported graph (sequence|container)"
                ):
                    visit({"nested": value})

    def testProtectionIncludesDerivedPathsWhileFreshnessUsesDeclaredInputs(self):
        @dataclass(frozen=True)
        class Data:
            source: Path
            generated: Path = field(init=False, default=Path("derived.bin"))

        value = Data(Path("source.s"))
        assert tuple(input_paths(value)) == (Path("source.s"), Path("derived.bin"))
        assert tuple(input_paths(value, include_derived=False)) == (Path("source.s"),)

    def testCollectingReferencesDoesNotReconstructDataclasses(self):
        calls = []

        @dataclass(frozen=True)
        class Data:
            value: object
            derived: int = field(init=False, default=7)

            def __post_init__(self):
                calls.append(self.value)

        value = Data(Ref("source"))
        assert references(value) == (Ref("source"),)
        assert len(calls) == 1
        assert value.derived == 7

    def testBindingRecomputesDerivedFieldsFromConstructorInputs(self):
        @dataclass(frozen=True)
        class Data:
            value: object
            derived: str = field(init=False)

            def __post_init__(self):
                object.__setattr__(self, "derived", str(self.value))

        value = Data(Path("relative"))
        bound = value
        root = Path("/tmp").resolve()
        resolved = resolve_paths(bound, root)
        assert resolved.value == root / "relative"
        assert resolved.derived == str(root / "relative")
        assert value.value == Path("relative")

    def testDictionaryReferencesIncludeKeysAndValues(self):
        value = {Ref("key"): Ref("value")}
        assert references(value) == (Ref("key"), Ref("value"))
