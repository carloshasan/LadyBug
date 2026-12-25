"""ArtifactTestCase.py
LadyBug test kit

Shared fixtures for linked artifacts, native machines and emulator sessions.

Ownership: Per-test build paths, configured options and measurement evidence.
Dependencies: unittest lifecycle and TestKit artifact/machine factories; no game policy.
"""

from Library.TestKit.Images.Artifacts import Artifacts
from Library.TestKit.Emulation.Machine import Machine
from Library.TestKit.Framework.TestCase import TestCase


class IntegrationTestCase(TestCase):
    """A process/component integration test, excluded from independent unit runs."""


class ArtifactTestCase(IntegrationTestCase):
    """The runner supplies options before setUp; independent unit discovery excludes these cases."""

    options = None
    requiresCpu = False

    @staticmethod
    def configureArguments(parser):
        """Let an owning test declare its optional command-line settings."""

    def setUp(self):
        if self.options is None or self.options.artifacts is None:
            raise ValueError("Build-dependent tests require --artifacts through the shared runner")
        self.artifacts = Artifacts.load(self.options.artifacts.resolve())
        self.evidence = None

    @property
    def caseName(self):
        return getattr(self.options, "case_name", f"{type(self).__name__}.{self._testMethodName}")

    def outputDirectory(self, *children):
        """Return this test's output directory within the selected run."""
        name = getattr(self.options, "output_name", None)
        run = (name,) if name is not None else ()
        return self.artifacts.outputDirectory(*run, self.caseName, *children)


class MachineTestCase(ArtifactTestCase):
    """Artifact-backed CPU tests; each factory call creates an independent machine."""

    requiresCpu = True

    def createMachine(self, machineType=Machine, **settings):
        return machineType.fromArtifacts(self.artifacts, **settings)


class EmulatorTestCase(ArtifactTestCase):
    """Artifact-backed tests that require an emulator process."""

    def emulator(self, standard, *, outputName=None, turbo=False):
        """Create a session; name each run when a test creates multiple sessions."""
        from Library.TestKit.Emulation.Emulator import Emulator

        backend = Emulator.backend(getattr(self.options, "emulator_backend", "atari800"))
        return backend.fromArtifacts(
            self.artifacts,
            standard,
            outputName=outputName,
            runName=getattr(self.options, "output_name", None),
            caseName=self.caseName,
            turbo=turbo,
            emulator=getattr(self.options, "emulator", None),
        )
