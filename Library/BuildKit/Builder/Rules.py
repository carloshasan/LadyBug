"""Rules.py
LadyBug build system

Contracts and validation for generic graph transformations.

Ownership: Rule protocol and structural validation.
Dependencies: Immutable records; no tools or target policy.
"""

from dataclasses import is_dataclass
from typing import Protocol


class Rule(Protocol):
    """Transform typed inputs; an optional description supplies one-line CLI help.

    Builds carry concrete rules and direct input references; settings stay literal.
    Validation receives complete inputs once before execution; rules own settings and content checks.
    Reusable rules implement metadata(inputs, context) -> Metadata. Declared Path
    inputs/settings are tracked automatically; metadata adds implicit inputs and
    owned outputs. Returning None declines reuse for that invocation. Rules without
    this contract always execute.
    Only the requested rule receives command arguments. Explicit arguments bypass
    reuse for that invocation. Cacheable rules may accept display options only.
    A rule with reports_progress owns its verbose output and completion summary.
    Rules may declare report_filenames for reports in their stage directory.
    The artifact rule receives the declared paths in context.reports.
    """

    input_type: type
    output_type: type

    def validate(self, inputs, context): ...

    def transform(self, inputs, context): ...


def validate(rule, name):
    if (
        not is_dataclass(rule)
        or isinstance(rule, type)
        or not isinstance(getattr(rule, "output_type", None), type)
        or not callable(getattr(rule, "validate", None))
        or not callable(getattr(rule, "transform", None))
        or not is_dataclass(getattr(rule, "input_type", None))
        or not isinstance(rule.input_type, type)
    ):
        raise ValueError(f"Invalid rule for output {name!r}; use a dataclass transformation")
