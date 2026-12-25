"""VideoStandard.py
LadyBug test kit

Shared Atari video-standard values for native fixtures and emulator sessions.

Ownership: NTSC/PAL identity; no game timing, speed or palette policy.
Dependencies: Python enum.
"""

from enum import Enum


class VideoStandard(str, Enum):
    NTSC = "ntsc"
    PAL = "pal"

    def __str__(self):
        return self.value
