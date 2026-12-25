"""LadyBugMachineTests.py
LadyBug unit tests

Verify Lady Bug initialization order and synthetic frame publication policy.

Ownership: Game-specific Machine specialization tests.
Dependencies: unittest, shared Machine and mocked game entries; no build image.
"""

import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from Library.TestKit import Artifacts, Machine, SymbolTable, VideoStandard
from Tests.LadyBug.Support.LadyBugMachine import LadyBugMachine


class LadyBugMachineTests(unittest.TestCase):
    requiresCpu = True

    def testFactoriesInitializeOnceUsingRequestedStandard(self):
        for factory in ("load", "fromArtifacts"):
            for standard in VideoStandard:
                with self.subTest(factory=factory, standard=standard):
                    data = bytearray(65536)
                    calls = []
                    bundle = object()

                    def fromArtifacts(cls, artifacts):
                        assert artifacts is bundle
                        return cls(data, SymbolTable({}))

                    def call(machine, name):
                        calls.append((name, data[0xD014], data[0xD300]))

                    with patch.object(Artifacts, "load", return_value=bundle) as load:
                        with patch.object(Machine, "fromArtifacts", classmethod(fromArtifacts)):
                            with patch.object(Machine, "call", autospec=True, side_effect=call):
                                source = Path("unused") if factory == "load" else bundle
                                machine = getattr(LadyBugMachine, factory)(source, standard=standard)
                    assert load.call_count == int(factory == "load")
                    expected = [("LadyBugApplication__initialize", 0 if standard == VideoStandard.PAL else 15, 255)]
                    assert calls == expected
                    assert isinstance(machine, LadyBugMachine)
                    assert machine.data is data
                    assert machine.cpu.memory is data

    def testInvalidStandardIsRejectedBeforeLoading(self):
        with patch.object(Artifacts, "load") as load:
            with patch.object(Machine, "fromArtifacts") as construct:
                for factory in ("load", "fromArtifacts"):
                    with self.subTest(factory=factory):
                        with self.assertRaisesRegex(ValueError, "VideoStandard"):
                            getattr(LadyBugMachine, factory)(Path("unused"), standard="invalid")
                load.assert_not_called()
                construct.assert_not_called()

    def testAdvanceGameRunsExactCoreTicksAndRejectsInvalidCounts(self):
        machine = LadyBugMachine(bytearray(65536), SymbolTable({}))
        with patch.object(machine, "call") as entries:
            for ticks in (0, 1, 3):
                entries.reset_mock()
                machine.advanceGame(ticks=ticks, controls="Controls__LEFT")
                assert entries.call_args_list == [call("World__game__step", controls="Controls__LEFT")] * ticks
            for ticks in (-1, True, 1.5, None):
                entries.reset_mock()
                with self.subTest(ticks=ticks), self.assertRaises(ValueError):
                    machine.advanceGame(ticks=ticks)
                entries.assert_not_called()

    def testBoardPreparationUsesRealStartupAndOnlyExplicitPickups(self):
        machine = LadyBugMachine(bytearray(65536), SymbolTable({}))
        for pickups in ({}, {(1, 2): "Pickup__FLOWER", (3, 4): "Pickup__HEART"}):
            with self.subTest(pickups=pickups):
                actions = Mock()
                with (
                    patch.object(machine, "startPlay") as start,
                    patch.object(machine, "call") as native,
                    patch.object(machine, "placeLadybug") as position,
                ):
                    actions.attach_mock(start, "startPlay")
                    actions.attach_mock(native, "native")
                    actions.attach_mock(position, "placeLadybug")
                    machine.prepareBoard(level=7, ladybugCell=(5, 6), pickups=pickups)
                assert actions.mock_calls == [
                    call.startPlay(7),
                    call.native("World__pickups__clear"),
                    *(
                        call.native("World__pickups__put", cx=cx, cy=cy, pickup=pickup)
                        for (cx, cy), pickup in pickups.items()
                    ),
                    call.placeLadybug(5, 6),
                ]

    def testCommitSequencesOneVbiThenRemainingDlis(self):
        machine = LadyBugMachine(
            bytearray(65536),
            SymbolTable(
                {
                    "PlayerGraphicsDriver__bandCount": 0x300,
                    "FrameDriver__ready": 0x301,
                    "overlay_active": 0x302,
                    "overlay_front": 0x303,
                    "overlay_last": 0x304,
                }
            ),
        )
        machine.writeByte("PlayerGraphicsDriver__bandCount", 3)

        def interrupt(dli=False):
            machine.writeByte("FrameDriver__ready", 0)

        # A disabled overlay can still have stale table offsets from an earlier frame.
        machine.writeByte("overlay_front", 5)
        machine.writeByte("overlay_last", 9)
        for active, count in ((0, 2), (1, 6)):
            machine.writeByte("FrameDriver__ready", 1)
            machine.writeByte("overlay_active", active)
            with patch.object(machine, "interrupt", side_effect=interrupt) as interrupts:
                machine.commitFrame()
            assert [call.args for call in interrupts.call_args_list] == [()] + [(True,)] * count
        assert [machine.data[address] for address in (53264, 53775, 53279)] == [1, 255, 7]

    def testInterruptSetsAtariRegistersBeforeSharedNmi(self):
        machine = LadyBugMachine(bytearray(65536), SymbolTable({}))
        for dli, expected in ((False, 0), (True, 128)):
            with self.subTest(dli=dli):
                with patch.object(Machine, "interrupt") as interrupt:
                    machine.interrupt(dli)
                interrupt.assert_called_once_with()
                assert machine.data[54283] == 124
                assert machine.data[54287] == expected
