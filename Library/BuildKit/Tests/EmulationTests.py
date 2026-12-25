"""EmulationTests.py
LadyBug build tests

Verify independent launch/test emulator selection and executable precedence.

Ownership: Declarative emulator configuration contracts.
Dependencies: Temporary paths and mocked process execution; no emulator process.
"""

import argparse
from pathlib import Path
from unittest.mock import patch

from Library.BuildKit import Emulator, TestSuite
from Library.BuildKit.Operations import Testing
from Library.TestKit import TestCase


class EmulationTests(TestCase):
    def testEveryLaunchAndTestCombinationRemainsIndependent(self):
        root = self.temporaryDirectory()
        for launcher in ("atari800", "altirra"):
            for backend in ("atari800", "altirra"):
                with self.subTest(launcher=launcher, tests=backend):
                    suite = TestSuite(root, emulator=Emulator(backend, "test-emulator"))
                    args = Testing.command(suite, root)
                    assert args[-4:] == ["--emulator-backend", backend, "--emulator", "test-emulator"]
                    with patch(
                        "Library.BuildKit.Toolchain.Emulator.Commands.require_executable",
                        return_value="launch-emulator",
                    ), patch("Library.BuildKit.Toolchain.Emulator.Commands.run") as run:
                        Emulator(launcher).run(Path("game.xex"))
                    expected = ["launch-emulator", *(["--run"] if launcher == "altirra" else []), "game.xex"]
                    run.assert_called_once_with(expected, stream=True)

    def testExecutableNamesUsePathWithExplicitAndEnvironmentOverrides(self):
        for backend, variable, default in (
            ("atari800", "ATARI800_BIN", "atari800"),
            ("altirra", "ALTIRRA_BIN", "AltirraSDL"),
        ):
            with self.subTest(backend=backend), patch.dict("os.environ", {}, clear=True):
                assert Emulator(backend).executable_name() == default
                with patch.dict("os.environ", {variable: "from-environment"}):
                    assert Emulator(backend).executable_name() == "from-environment"
                    assert Emulator(backend, Path("/custom/emulator")).executable_name() == "/custom/emulator"

    def testCommandLineOverridesProjectTestDefaults(self):
        root = self.temporaryDirectory()
        suite = TestSuite(root, Emulator("atari800", "default-emulator"))
        args = Testing.command(suite, root, ("--emulator-backend", "altirra", "--emulator", "override-emulator"))
        parser = argparse.ArgumentParser()
        parser.add_argument("--emulator-backend")
        parser.add_argument("--emulator")
        selected, _ = parser.parse_known_args(args)
        assert selected.emulator_backend == "altirra"
        assert selected.emulator == "override-emulator"

    def testBackendOverrideWithoutExplicitPathUsesItsOwnLookup(self):
        root = self.temporaryDirectory()
        suite = TestSuite(root, Emulator("atari800"))
        args = Testing.command(suite, root, ("--emulator-backend", "altirra"))
        parser = argparse.ArgumentParser()
        parser.add_argument("--emulator-backend")
        parser.add_argument("--emulator")
        selected, _ = parser.parse_known_args(args)
        assert selected.emulator_backend == "altirra"
        assert selected.emulator is None

    def testUnknownBackendIsRejectedAtDeclaration(self):
        with self.assertRaisesRegex(ValueError, "Unknown emulator backend"):
            Emulator("unknown")
