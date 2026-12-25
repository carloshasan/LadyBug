"""BootIntegrationTests.py
LadyBug integration tests

Boot the candidate ladybug.xex headlessly in Atari800; inspect without memory injection.

Ownership: Lady Bug boot regression checks.
Dependencies: Existing build output and the native/emulator test helpers.
"""

from unittest.mock import patch

from Library.TestKit import EmulatorTestCase, MemoryImage, VideoStandard
from Tests.LadyBug.Support.VideoStandards import INSECT_SPEEDS, PROFILE_CONSTANTS, TRANSFER_CYCLES


class BootIntegrationTests(EmulatorTestCase):
    def testNtscBoot(self):
        self._checkBoot(VideoStandard.NTSC)

    def testPalBoot(self):
        self._checkBoot(VideoStandard.PAL)

    def testMissingInstalledSegmentMetadataFails(self):
        image = MemoryImage.fromArtifacts(self.artifacts)
        for name in ("HEADER_CHARSET", "RODATA", "DATA", "SCENE_RODATA", "CODE"):
            layout = {key: value for key, value in self.artifacts.layout.items() if key != name}
            with self.subTest(segment=name), patch.object(self.artifacts, "layout", layout):
                with self.assertRaisesRegex(AssertionError, name + ".*missing boot segment"):
                    self._verifyInstalledProgram(image, image, {}, set(), VideoStandard.NTSC)

    def testInstalledByteMismatchNamesItsAddress(self):
        image = MemoryImage.fromArtifacts(self.artifacts)
        snapshot = MemoryImage.fromArtifacts(self.artifacts)
        address = self.artifacts.layout["HEADER_CHARSET"]["start"]
        snapshot.writeByte(address, image.readByte(address) ^ 1)
        with self.assertRaisesRegex(AssertionError, f"HEADER_CHARSET at 0x{address:04x}: expected"):
            self._verifyInstalledProgram(snapshot, image, {}, set(), VideoStandard.NTSC)

    def _checkBoot(self, standard):
        assert standard in (VideoStandard.NTSC, VideoStandard.PAL)
        image = MemoryImage.fromArtifacts(self.artifacts)
        expectedData = self._expectedStartupData(image, standard)
        generated = {image.address("raster_dli_jump", offset=i) for i in (1, 2)}
        with self.emulator(standard) as emulator:
            samples, initialFrameSkipped = self._captureFrames(emulator, image, expectedData, generated, standard)
            deltas = self._verifyProgress(samples)
            self.evidence = dict(
                video_standard=standard,
                headless=True,
                rom_enabled_at_load=True,
                monitor_memory_injection=False,
                initial_frame_skipped=initialFrameSkipped,
                self_modified_program_bytes_checked_separately=len(generated),
                basic_disabled_at_load=True,
                samples=samples,
                picture_intervals_vbis=deltas,
            )

    def _expectedStartupData(self, image, standard):
        for field, value in PROFILE_CONSTANTS.items():
            assert image.symbol(field) == value, field
        first = image.symbol("InsectGroup__SPEEDS")
        expected = {first + index: speed for index, speed in enumerate(INSECT_SPEEDS)}
        # PAL selects the active palette; per-image indices stay immutable.
        if standard == VideoStandard.PAL:
            count = image.symbol("GraphicsDriver__Color__COUNT")
            first = image.symbol("ColorMap__NTSC")
            for offset in range(count):
                expected[first + offset] = image.readByte(first + count + offset)
        return expected

    def _captureFrames(self, emulator, image, expectedData, generated, standard):
        entry = image.symbol("FrameDriver__beginFrame")
        emulator.stopAt(entry)
        samples = []
        initialFrameSkipped = False
        # Fresh ROM setup can use the initial wall-clock wait. Its first drawing
        # entry may be a legitimate cold frame; allow it only on the first attempt.
        for attempt in range(5):
            stoppedAt = emulator.resume()
            assert stoppedAt == entry, stoppedAt
            snapshot = emulator.snapshot(name=f"frame{len(samples)}")
            self._verifyInstalledProgram(snapshot, image, expectedData, generated, standard)
            sample = self._readFrame(snapshot)
            assert sample["vbi"] != 0, sample["vbi"]
            if attempt == 0 and sample["state"] == 0:
                assert sample["ready"] == 0 and snapshot.readByte("SceneLoader__displayDark") == 1
                assert sample["clock"] == 1 and sample["prepared_clock"] == 0
                initialFrameSkipped = True
                continue
            assert snapshot.readByte("overlay_active") == 1, "Published Title frame is missing insect overlays"
            assert sample["transfer_cost"] <= TRANSFER_CYCLES
            assert sample["ready"] == 0 and sample["state"] == 2, list(
                snapshot.data[image.symbol("FrameDriver__imageState") - 1 : image.symbol("FrameDriver__imageState") + 4]
            )
            samples.append(sample)
            if len(samples) == 4:
                break
        return samples, initialFrameSkipped

    def _verifyInstalledProgram(self, snapshot, image, expectedData, generated, standard):
        binary = bytearray(image.data)
        if snapshot.readByte("overlay_active"):
            assert snapshot.readBytes("overlay_shown_line", 4) == bytes([36, 52, 84, 84])
            assert snapshot.readByte("overlay_last") == snapshot.readByte("overlay_front") + 1
            bank = snapshot.readByte("FrameDriver__shownRaster")
            own = image.symbol(f"raster_own_entry_{bank}_1")
            dest = snapshot.readByte(own + 1) + 256 * snapshot.readByte(own + 2)
            assert snapshot.readByte(image.symbol("GraphicsDriver__displayList") + 8) == 0x85
            palette = image.symbol("ColorMap__NTSC")
            overlay = image.symbol("InsectsView__OVERLAY")
            for key, offset, value in [
                ("overlay_irq", 1, 72),
                ("overlay_irq", 3, 132),
                ("overlay_ink2", 1, snapshot.readByte(palette + snapshot.readByte(overlay + 1))),
                ("overlay_ink3", 1, snapshot.readByte(palette + snapshot.readByte(overlay + 2))),
                ("overlay_current", 1, snapshot.readByte("overlay_last")),
                ("raster_resume_scene", 1, dest & 255),
                ("raster_resume_high", 1, dest >> 8),
            ]:
                binary[image.symbol(key) + offset] = value
        for address, value in expectedData.items():
            assert snapshot.readByte(address) == value, ("video profile", standard, hex(address))
            binary[address] = value
        for name in ("HEADER_CHARSET", "RODATA", "DATA", "SCENE_RODATA", "CODE"):
            assert name in self.artifacts.layout, (name, "missing boot segment")
            region = self.artifacts.layout[name]
            at, size = region["start"], region["size"]
            for address in range(at, at + size):
                if address in generated:
                    continue
                actual = snapshot.readByte(address)
                assert (
                    actual == binary[address]
                ), f"{name} at 0x{address:04x}: expected 0x{binary[address]:02x}, got 0x{actual:02x}"

    def _readFrame(self, snapshot):
        return dict(
            vbi=snapshot.readByte("VBIService__vblankClock"),
            clock=snapshot.readWord("Game__clock"),
            prepared_clock=snapshot.readByte("TitleView__Data__clock"),
            ready=snapshot.readByte("FrameDriver__ready"),
            state=snapshot.readByte("FrameDriver__imageState"),
            transfer_cost=snapshot.readWord("FrameDriver__queueCost"),
            raster_bank=snapshot.readByte("FrameDriver__shownRaster"),
            player_bank=snapshot.readByte("PlayerGraphicsDriver__shownBank"),
        )

    def _verifyProgress(self, samples):
        assert len(samples) == 4, samples
        banks = [(sample["raster_bank"], sample["player_bank"]) for sample in samples]
        assert all(raster == player and raster in (0, 1) for raster, player in banks), ("unsynchronized banks", banks)
        assert all(left[0] != right[0] for left, right in zip(banks, banks[1:])), ("banks did not alternate", banks)
        deltas = [(b["vbi"] - a["vbi"]) & 255 for a, b in zip(samples, samples[1:])]
        assert deltas == [2, 2, 2], deltas
        assert all(b["clock"] - a["clock"] == 2 for a, b in zip(samples, samples[1:])), samples
        return deltas
