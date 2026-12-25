"""TestCase.py
LadyBug test kit

Shared unittest support for parameterized cases and isolated filesystem fixtures.

Ownership: Labeled subtests, per-case evidence and temporary-directory cleanup.
Dependencies: Python standard library; no build artifacts or game policy.
"""

import tempfile
import unittest
from functools import wraps
from itertools import product
from pathlib import Path


class TestCase(unittest.TestCase):
    @staticmethod
    def cases(**parameters):
        """Run ordered parameter combinations as subtests; collect self.evidence per case.

        Setup/cleanup and discovery remain per test method, as with an explicit loop.
        """
        axes = tuple(tuple(values) for values in parameters.values())
        if not axes or any(not values for values in axes):
            raise ValueError("cases requires nonempty parameter values")

        def decorate(method):
            @wraps(method)
            def run(self):
                records = []
                for values in product(*axes):
                    case = dict(zip(parameters, values))
                    self.evidence = None
                    with self.subTest(**case):
                        method(self, **case)
                    if self.evidence is not None:
                        records.append(dict(parameters=case, evidence=self.evidence))
                self.evidence = records or None

            return run

        return decorate

    def temporaryDirectory(self, *, prefix="tmp"):
        """Create a fresh directory, removed after the test even if setup fails."""
        temporary = tempfile.TemporaryDirectory(prefix=prefix)
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name).resolve()
