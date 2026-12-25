"""PokeyTracksTests.py
Atari build-extension tests

Ownership: Verify track order, record bounds, rests and terminators.
Dependencies: Synthetic JSON tracks and the POKEY encoder.
"""

import json

from Library.Extensions.Atari import PokeyTracks
from Library.TestKit import TestCase


class PokeyTracksTests(TestCase):
    def encode(self, text, **options):
        source = self.temporaryDirectory() / "Tracks.json"
        source.write_text(text)
        return PokeyTracks(**options)(source, "Tracks")

    def testSparseChannelsUseHardwareOrderAndSilenceHasNoTracks(self):
        metadata, placement, binary = self.encode(
            '{"silence": {"id": 1, "channels": {}}, '
            '"levelClear": {"id": 0, "channels": {"4": [[2,255,161]], "2": [[1,0,255],[255,42,0]]}}}'
        )
        assert metadata.splitlines() == [
            "Tracks__SOUND_COUNT = 2",
            "Tracks__CHANNEL_COUNT = 4",
            "Tracks__RECORD_BYTES = 3",
            "Tracks__SOUND_LEVEL_CLEAR = 0",
            "Tracks__SOUND_SILENCE = 1",
        ]
        assert placement == (
            'Tracks__DATA:\n        .incbin "Tracks.bin"\n'
            "Tracks__LOW:\n        .lobytes 0, Tracks__DATA+0, 0, Tracks__DATA+7, 0, 0, 0, 0\n"
            "Tracks__HIGH:\n        .hibytes 0, Tracks__DATA+0, 0, Tracks__DATA+7, 0, 0, 0, 0\n"
        )
        assert binary == bytes([1, 0, 255, 255, 42, 0, 0, 2, 255, 161, 0])

    def testEightChannelBank(self):
        text = '{"duet": {"id": 0, "channels": {"8": [[1,2,3]], "1": [[4,5,6]]}}, "silence": {"id": 1, "channels": {}}}'
        metadata, placement, binary = self.encode(text, channels=8)
        assert "Tracks__CHANNEL_COUNT = 8" in metadata
        assert placement.splitlines()[-2:] == [
            "        .hibytes Tracks__DATA+0, 0, 0, 0, 0, 0, 0, Tracks__DATA+4",
            "        .hibytes 0, 0, 0, 0, 0, 0, 0, 0",
        ]
        assert binary == bytes([4, 5, 6, 0, 1, 2, 3, 0])
        with self.assertRaises(ValueError):
            self.encode(text)

    def testRejectsInvalidChannelCounts(self):
        for count in (0, -1, True, 4.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                PokeyTracks(channels=count)

    def testRejectsDuplicateIndexSymbols(self):
        with self.assertRaisesRegex(ValueError, "levelClear1.*LEVEL_CLEAR_1.*Tracks__SOUND_LEVEL_CLEAR_1"):
            self.encode('{"levelClear1": {"id": 0, "channels": {}}, "LEVEL_CLEAR_1": {"id": 1, "channels": {}}}')

    def testRejectsInvalidIds(self):
        for value in (-1, 0, 2, True, 1.0, "1", None):
            sounds = {"first": {"id": 0, "channels": {}}, "second": {"id": value, "channels": {}}}
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "second.*ID"):
                self.encode(json.dumps(sounds))

    def testRejectsInvalidSoundsAndChannels(self):
        for text in (
            "[]",
            "{}",
            '{"tone": null}',
            '{"tone": {"channels": {}}}',
            '{"tone": {"id": 0}}',
            '{"tone": {"id": 0, "channels": {}, "extra": 1}}',
            '{"_": {"id": 0, "channels": {}}}',
            '{"count": {"id": 0, "channels": {}}}',
            '{"bad:name": {"id": 0, "channels": {}}}',
            '{"tone": {"id": 0, "channels": []}}',
            '{"tone": {"id": 0, "channels": {}}, "tone": {"id": 0, "channels": {}}}',
            '{"tone": {"id": 0, "id": 0, "channels": {}}}',
            '{"tone": {"id": 0, "channels": {"1": [[1,2,3]], "1": [[4,5,6]]}}}',
            '{"tone": {"id": 0, "channels": {"0": [[1,2,3]]}}}',
            '{"tone": {"id": 0, "channels": {"5": [[1,2,3]]}}}',
            '{"tone": {"id": 0, "channels": {"1": []}}}',
            '{"tone": {"id": 0, "channels": {"4": null}}}',
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.encode(text)

    def testLastChannelCanPointToThe256thTrack(self):
        sounds = {f"s{i}": {"id": i, "channels": {str(c): [[1, 2, 3]] for c in range(1, 5)}} for i in range(64)}
        _, placement, binary = self.encode(json.dumps(sounds))
        assert placement.endswith("Tracks__DATA+1020\n")
        assert binary == bytes([1, 2, 3, 0]) * 256

    def testRejectsInvalidRecords(self):
        for record in ("[1,2]", "[0,1,2]", "[256,1,2]", "[1,-1,2]", "[1,2,256]", "[true,1,2]", "[1,2,3.5]"):
            with self.subTest(record=record), self.assertRaisesRegex(ValueError, "tone channel 1 record 2"):
                self.encode('{"tone": {"id": 0, "channels": {"1": [[1,2,3], ' + record + "]}}}")
