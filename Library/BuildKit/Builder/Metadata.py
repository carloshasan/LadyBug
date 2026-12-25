"""Metadata.py
LadyBug BuildKit

Explicit file and environment facts for reusable DAG transformations.

Ownership: Input/output descriptions; no recording, cleanup or freshness decisions.
Dependencies: Immutable records; no filesystem access or tool lookup.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Metadata:
    inputs: tuple = ()
    outputs: tuple = ()
    environment: tuple = ()
    # Track file names separately from the subset whose contents affect the result.
    inventory: tuple = ()
    # Roots covered by the explicit inventory instead of a recursive content hash.
    source_trees: tuple = ()

    def __add__(self, other):
        return Metadata(
            self.inputs + other.inputs,
            self.outputs + other.outputs,
            self.environment + other.environment,
            self.inventory + other.inventory,
            self.source_trees + other.source_trees,
        )
