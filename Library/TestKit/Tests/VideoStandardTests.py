"""VideoStandardTests.py
LadyBug test kit tests

Verify video-standard identity and external string representations.

Ownership: Shared video-standard contract.
Dependencies: unittest, JSON and VideoStandard; no linked artifacts.
"""

import json
import unittest

from Library.TestKit import VideoStandard


class VideoStandardTests(unittest.TestCase):
    def testStandardsRetainCommandAndReportValues(self):
        assert tuple(VideoStandard) == (VideoStandard.NTSC, VideoStandard.PAL)
        for standard in VideoStandard:
            assert VideoStandard(standard.value) is standard
            assert str(standard) == standard.value
            assert "-" + standard == "-" + standard.value
            assert json.loads(json.dumps({"standard": standard})) == {"standard": standard.value}

    def testUnknownStandardIsRejected(self):
        with self.assertRaises(ValueError):
            VideoStandard("invalid")
