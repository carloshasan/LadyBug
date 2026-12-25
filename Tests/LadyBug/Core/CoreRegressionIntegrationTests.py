"""CoreRegressionIntegrationTests.py
LadyBug integration tests

Compare declared Core state and native step costs against a checked build.

Run with --baseline <old-build> --artifacts <candidate-bundle>. Requires py65.
Uses production Core storage and linked entries.
This is a deterministic selected-input comparison, not exhaustive gameplay or
interrupt/DMA timing certification. Reports stay in the candidate build directory.

Ownership: Lady Bug Core state and cycle regression checks.
Dependencies: Existing build output and the native/emulator test helpers.
"""

import statistics
from pathlib import Path

from Library.TestKit import ArtifactTestCase, Artifacts, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine
from Tests.LadyBug.Support.VideoStandards import INSECT_SPEEDS


class CoreRegressionIntegrationTests(ArtifactTestCase):
    requiresCpu = True

    @staticmethod
    def configureArguments(parser):
        parser.add_argument("--baseline", type=Path, metavar="PATH", help="Compare Core state with a baseline build")
        parser.add_argument(
            "--ticks", default=6000, type=int, metavar="N", help="Compare N ticks per standard (default: %(default)s)"
        )

    def testStateMatchesBaselineAndReportsCycles(self):
        if self.options.baseline is None:
            self.skipTest("Core comparison requires --baseline <artifacts.json>")
        baseline = self.options.baseline.resolve()
        candidate = self.artifacts.directory
        ticks = self.options.ticks
        assert ticks > 0, "--ticks must be positive"
        artifacts = (self._baselineArtifacts(baseline), self.artifacts)
        results = []
        for standard in VideoStandard:
            machines = [LadyBugMachine.fromArtifacts(bundle) for bundle in artifacts]
            layouts = [
                LadyBugMachine.coreFields(directory, machine.symbols)
                for directory, machine in zip((baseline, candidate), machines)
            ]
            baselineLayout, layout = layouts
            assert self._baselineFields(baselineLayout.copy()) == layout, "Core field layout changed"
            resetCycles = []
            for machine in machines:
                first = machine.symbol("__BSS_RUN__")
                size = machine.symbol("__BSS_SIZE__")
                machine.data[first : first + size] = bytes(size)
                if standard == VideoStandard.PAL:
                    machine.data[0xD014] = 0
                    machine.call("StartupPatchDriver__initialize")
                resetCycles.append(machine.call("World__reset"))
            assert self._baselineFields(machines[0].captureMemory(baselineLayout)) == machines[1].captureMemory(layout)
            speeds = INSECT_SPEEDS
            table = "InsectGroup__SPEEDS"
            assert machines[1].readBytes(table, len(speeds)) == bytes(speeds)
            if table in machines[0].symbols:
                baselineSpeeds = tuple(machines[0].readBytes(table, len(speeds)))
                assert baselineSpeeds == speeds
            else:
                # Some older word tables used different PAL and NTSC speeds.
                baselineSpeeds = machines[0].readWords(table, len(speeds))
                if baselineSpeeds != speeds:
                    machines[0].writeWords(table, speeds)
            deltas = []
            for tick in range(ticks):
                controls = 16 if tick == 700 else (1, 2, 4, 8, 0)[(tick // 180) % 5]
                cycles = []
                for machine in machines:
                    cycles.append(machine.call("World__game__step", controls=controls))
                old = self._baselineFields(machines[0].captureMemory(baselineLayout))
                new = machines[1].captureMemory(layout)
                assert old == new, (standard, tick, [name for name in layout if old[name] != new[name]])
                deltas.append(cycles[1] - cycles[0])
            results.append(
                dict(
                    standard=standard,
                    matching_ticks=ticks,
                    fields=len(layout),
                    storage_bytes=sum(layout.values()),
                    original_baseline_insect_speeds=baselineSpeeds,
                    compared_insect_speeds=speeds,
                    reset_cycle_delta=resetCycles[1] - resetCycles[0],
                    step_cycle_delta=dict(min=min(deltas), max=max(deltas), mean=statistics.mean(deltas)),
                )
            )
        self.evidence = dict(
            baseline=str(baseline),
            candidate=str(candidate),
            results=results,
            limitations="Deterministic selected-input comparison; not exhaustive gameplay or interrupt/DMA timing.",
        )

    @staticmethod
    def _baselineFields(fields):
        # Older builds advanced both axes together. Require identical widths and values before comparing.
        if "InsectGroup__fractionX" in fields:
            assert "InsectGroup__fraction" not in fields
            x = fields.pop("InsectGroup__fractionX")
            y = fields.pop("InsectGroup__fractionY")
            assert x == y, "Baseline insect fractions diverged"
            fields["InsectGroup__fraction"] = x
        # Only the old vegetable field identifies the image-based pickup format.
        # Layouts contain byte counts. Convert values only in captured baseline bytes.
        if "LevelConfig__vegetable" in fields:
            assert "LevelConfig__vegetableKind" not in fields
            vegetable = fields.pop("LevelConfig__vegetable")
            if isinstance(vegetable, bytes):
                assert len(vegetable) == 1 and 32 <= vegetable[0] <= 49, "Invalid legacy vegetable"
                vegetable = bytes([vegetable[0] - 32])
                grid = fields["Pickups__grid"]
                assert all(pickup <= 3 or 16 <= pickup <= 25 for pickup in grid), "Invalid legacy pickup"
                fields["Pickups__grid"] = bytes(pickup if pickup <= 3 else pickup - 12 for pickup in grid)
                # Before the first deal the entire record is zero. Later each
                # slot holds a letter index from its own family, including S = 0.
                dealt = fields["Pickups__dealt"]
                if dealt != bytes(3):
                    extra, special, shared = dealt
                    assert extra in (7, 8, 9) and special in (0, 1, 3, 4, 6) and shared in (2, 5), "Invalid legacy deal"
                    fields["Pickups__dealt"] = bytes(index + 4 for index in dealt)
            fields["LevelConfig__vegetableKind"] = vegetable
        return fields

    def testLegacyPickupEncodings(self):
        old = {
            "LevelConfig__vegetable": bytes([49]),
            "Pickups__grid": bytes([0, 1, 2, 3, 16, 25]),
            "Pickups__dealt": bytes([7, 0, 5]),
        }
        expected = {
            "LevelConfig__vegetableKind": bytes([17]),
            "Pickups__grid": bytes([0, 1, 2, 3, 4, 13]),
            "Pickups__dealt": bytes([11, 4, 9]),
        }
        assert self._baselineFields(old.copy()) == expected
        assert self._baselineFields(expected.copy()) == expected
        assert self._baselineFields(old | {"Pickups__dealt": bytes(3)})["Pickups__dealt"] == bytes(3)
        for name, invalid in (
            ("LevelConfig__vegetable", [31]),
            ("LevelConfig__vegetable", [50]),
            ("Pickups__grid", [4]),
            ("Pickups__grid", [26]),
            ("Pickups__dealt", [2, 0, 5]),
        ):
            with self.subTest(name=name, invalid=invalid), self.assertRaises(AssertionError):
                self._baselineFields(old | {name: bytes(invalid)})

    def testCandidateCannotBeItsOwnBaseline(self):
        for path in (self.artifacts.directory, self.artifacts.manifest):
            with self.subTest(path=path), self.assertRaisesRegex(AssertionError, "distinct artifact bundles"):
                self._baselineArtifacts(path)

    def _baselineArtifacts(self, path):
        baseline = Artifacts.load(path)
        assert (
            baseline.manifest.resolve() != self.artifacts.manifest.resolve()
        ), "Baseline and candidate must be distinct artifact bundles"
        return baseline
