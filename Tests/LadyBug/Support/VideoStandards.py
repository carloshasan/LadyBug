"""VideoStandards.py
LadyBug test support

Ownership: Define independent NTSC and PAL expectations for pacing, movement and rewards.
Dependencies: None.
"""

MINIMUM_FRAME_REFRESHES = 3
PLAYFIELD_REFRESHES = 2
PLAYER_REFRESHES = 1
TRANSFER_CYCLES = 3500
LADYBUG_SPEED = 8
INSECT_SPEEDS = (136,) * 6 + (160,) * 6 + (208,) * 3 + (248,)

# SPECIAL melody attack ticks and playfield offsets of the left half of each heart.
SPECIAL_HEARTS = {135: 97, 152: 101, 160: 134, 168: 144, 177: 172, 194: 186}

# One square pixel per step, with two scanlines per vertical pixel.
EXTRA_WALK = tuple(
    [(76, line) for line in range(42, 87, 2)]
    + [(x, 86) for x in range(77, 129)]
    + [(128, line) for line in range(88, 119, 2)]
    + [(x, 118) for x in range(127, 18, -1)]
    + [(19, line) for line in range(120, 183, 2)]
)

PROFILE_CONSTANTS = {
    "FrameSchedule__PLAYFIELD_REFRESHES": PLAYFIELD_REFRESHES,
    "FrameSchedule__PLAYER_REFRESHES": PLAYER_REFRESHES,
    "FrameSchedule__MINIMUM_FRAME_REFRESHES": MINIMUM_FRAME_REFRESHES,
    "FrameDriver__PICTURE_TRANSFER_CYCLES": TRANSFER_CYCLES,
    "Ladybug__SPEED": LADYBUG_SPEED,
    "Ladybug__SPEED_DENOMINATOR": 12,
}
