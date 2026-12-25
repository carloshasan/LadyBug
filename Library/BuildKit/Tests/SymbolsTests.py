"""SymbolsTests.py
LadyBug build tests

Verify linked-label precedence, equate resolution and missing-symbol diagnostics.

Ownership: Shared symbol lookup regression tests.
Dependencies: unittest and BuildKit symbol resolution; no game artifacts or emulator.
"""

import unittest

from Library.BuildKit.Toolchain.Symbols import Symbols


class SymbolTests(unittest.TestCase):
    def testEquateChainsResolveBeyondEightPasses(self):
        chain = "\n".join(f"v{i} = v{i+1} + 1" for i in range(24)) + "\nv24 = $10"
        assert Symbols({}, chain)["v0"] == 40

    def testLinkedLabelsOverrideListingEquates(self):
        assert Symbols({"KNOWN": 5}, "KNOWN = 99")["KNOWN"] == 5

    def testMissingSymbolsDistinguishUnresolvedEquates(self):
        symbols = Symbols({}, "A = B\nB = A\nBAD = <missing\n")
        for name, diagnostic in (("A", "Unresolved"), ("BAD", "Unresolved"), ("UNKNOWN", "Unknown")):
            with self.subTest(name=name):
                with self.assertRaisesRegex(KeyError, diagnostic + ".*" + name):
                    symbols[name]

    def testInlineCommentsDoNotHideSupportedEquates(self):
        symbols = Symbols({}, "BASE = $10 ; first value\nEND = BASE + 2 ; chained value\n")
        assert symbols["BASE"] == 0x10
        assert symbols["END"] == 0x12
