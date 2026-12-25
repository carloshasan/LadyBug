"""AudioAssetsTests.py
LadyBug unit tests

Check linked cue masks and entry-cue ordering.

Ownership: Audio cue table contracts.
Dependencies: linked artifacts and native memory access.
"""

import json
from pathlib import Path

from Library.TestKit import ArtifactTestCase, MemoryImage


class AudioAssetsTests(ArtifactTestCase):
    def testTrackAssignments(self):
        memory = MemoryImage.fromArtifacts(self.artifacts)
        source = Path(__file__).parents[3] / "Resources/LadyBug/Audio/SoundBank.json"
        sounds = json.loads(source.read_text())
        count = len(sounds) * 4
        low = memory.readBytes("SoundBank__LOW", count)
        high = memory.readBytes("SoundBank__HIGH", count)
        cursor = memory.symbol("SoundBank__DATA")
        for name, sound in sorted(sounds.items(), key=lambda item: item[1]["id"]):
            channels = sound["channels"]
            for column in range(4):
                index = sound["id"] * 4 + column
                address = low[index] | (high[index] << 8)
                channel = str(column + 1)
                if channel not in channels:
                    assert address == 0, (name, channel)
                    continue
                assert address == cursor, (name, channel)
                expected = bytes(value for record in channels[channel] for value in record) + bytes([0])
                assert bytes(memory.readBytes(address, len(expected))) == expected, (name, channel)
                cursor += len(expected)

    def testCueTableContracts(self):
        """Validate every cue, its sound and priority, including the entry suffix."""
        memory = MemoryImage.fromArtifacts(self.artifacts)
        count = memory.symbol("AudioPresenter__CUES_SIZE")
        masks = memory.readWords("AudioPresenter__CUES__mask", count)
        sounds = memory.readBytes("AudioPresenter__CUES__sound", count)
        expected = (
            (memory.symbol("Sfx__DEATH"), "DEAD"),
            (memory.symbol("Sfx__LEVEL_CLEAR"), "LEVEL_CLEAR"),
            (memory.symbol("Sfx__EXTRA"), "LETTERS"),
            (memory.symbol("Sfx__SPECIAL"), "LETTERS"),
            (memory.symbol("Sfx__TICK"), "TICK"),
            (memory.symbol("Sfx__TURNSTILE"), "TURNSTILE"),
            (memory.symbol("Sfx__WARNING"), "WARNING"),
            (memory.symbol("Sfx__FLOWER"), "FLOWER"),
            (memory.symbol("Sfx__LETTER"), "PICKUP"),
            (memory.symbol("Sfx__HEART") | memory.symbol("Sfx__MULTIPLIER"), "PICKUP"),
            (memory.symbol("Sfx__SKULL_KILL"), "SKULL"),
            (memory.symbol("Sfx__VEGETABLE"), "VEGETABLE"),
            (memory.symbol("Sfx__LEVEL_CARD"), "LEVEL_CARD"),
            (memory.symbol("Sfx__LEVEL_START"), "LEVEL_START"),
        )
        assert masks == tuple(mask for mask, _ in expected)
        assert sounds == bytes(memory.symbol("SoundDriver__Sound__" + sound) for _, sound in expected)
        covered = 0
        for mask in masks:
            assert mask and not (covered & mask)
            covered |= mask
        assert covered == (1 << 15) - 1
        start = memory.symbol("AudioPresenter__ENTRY_CUES_START")
        entries = [memory.symbol("Sfx__LEVEL_CARD"), memory.symbol("Sfx__LEVEL_START")]
        assert masks[start:] == tuple(entries)
        assert (entries[0] | entries[1]) == memory.symbol("AudioPresenter__ENTRY_CUES")
        self.evidence = dict(cues=covered.bit_count(), requests=count)
