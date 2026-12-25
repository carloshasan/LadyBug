# Atari implementation

Lady Bug runs on a 64 KB Atari XL/XE. A single 6502 has to move the
ladybug, update the maze and four insects, and keep up with the display
and sound. It draws the insects into the maze and uses hardware
sprites to move the ladybug independently and add color to the insects.

| Chip | Role in Lady Bug |
|---|---|
| 6502 | Runs the game, prepares graphics and handles interrupts. |
| ANTIC | Reads the display list and fetches character, bitmap and sprite data. |
| GTIA | Combines the playfield and hardware sprites, sets colors and reads fire and START. |
| POKEY | Plays sound, scans the keyboard and supplies random values. |
| PIA | Reads joystick directions and controls which ROMs are visible. |

## Memory and startup

The game needs the RAM beneath the Atari BASIC and operating system ROMs.
**Load the XEX with BASIC disabled.** Part of the file reaches the BASIC
address range before the loader can run. Once in control, the loader
switches out the ROMs to expose the underlying RAM.

The [self-extracting XEX](../Library/BuildKit/Operations/Xex.py) contains
a small [loader](../Library/BuildKit/Resources/SelfExtractingXexBootstrap.s)
and compressed program data. To avoid overwriting itself as the game
expands, the loader moves its ZX02 decoder into memory that will later
hold the working character set. Once expansion finishes, the game can
reuse that space for graphics.

[<img src="Images/MemoryMap.svg" width="720" alt="Full 64 KiB address space and expanded high memory, with free space in green">](Images/MemoryMap.svg)

Code, tables and game state share main RAM below hardware I/O. Above it,
the display needs aligned regions for graphics and raster programs.
The green gaps in those regions cannot extend the main program.
[build.py](../build.py) defines the boundaries shown in the map.

To conserve RAM, drawing routines that run in sequence share
[temporary storage](../Sources/LadyBug/Kernel/Internal/Memory/).
Interrupt handlers need their own workspace because they can run
while a drawing operation is only partly finished.

## Graphics pipeline

During Play and Demo, the **Playfield** path draws the maze, insects
and status panel. The **Player** path updates the ladybug. Either path
can change what appears on screen while the other is still preparing
its next update.

![Playfield and Player updates pass through vertical blank to ANTIC and GTIA](Images/GraphicsPipeline.svg)

### Character graphics and software sprites

A maze cell normally points to a shared character image, or glyph.
Changing that glyph would change every cell that uses it. When an insect
covers part of a cell, the [tile driver](../Sources/LadyBug/Kernel/Internal/Drawing/Tiles/TileDriver.swift8)
can give the cell its own working glyph.

The [software sprite driver](../Sources/LadyBug/Kernel/Internal/Drawing/SoftwareSprites/SoftSpriteDriver.swift8)
draws insects over the latest maze tiles. If a gate turns under an insect,
the new gate position becomes its background. Overlapping insects share
the same composite glyph. When they move away, the driver restores
the maze underneath.

### Hardware players and color overlays

The Atari has four hardware sprites called *players*. On the board,
two draw the ladybug. The other two draw the nest vegetable and add
species colors to the insects using masks that cover selected pixels.

The [overlay planner](../Sources/LadyBug/Kernel/Internal/Drawing/PlayerGraphics/PlayerGraphicsDriver+Overlays.s)
reserves the vegetable first. It can reuse a player farther down the
screen once the previous mask ends. When too many insects share a row,
some keep the maze colors. Their shapes remain visible because the
software sprites already contain the complete insects.

The game keeps two banks of player pixels and two matching banks of
raster programs that control position and color. Switching them together
prevents a new pose from appearing at an old position. The Playfield
writes insect masks into **both** pixel banks so moving the ladybug
preserves the latest insect colors.

### Scene loading

Several screens share a layout. For example, EXTRA and SPECIAL replace
the level card artwork while keeping its header and status panel.
With the display off, [SceneLoader](../Sources/LadyBug/Kernel/Internal/Scenes/SceneLoader.s)
decompresses the artwork directly into its destinations and applies
the [palette](Resources.md#colors) to both raster banks. The display
returns when the first complete picture is ready.

## Timing and interrupts

A **vertical blank interrupt (VBI)** runs once per refresh, between
displayed pictures. [VBIService](../Sources/LadyBug/Kernel/Internal/Frame/VBIService.swift8)
advances the clock, processes graphics and sound, then samples input.

| Nominal rate | NTSC | PAL |
|---|---:|---:|
| Display refresh | 60 Hz | 50 Hz |
| Simulation | 60 ticks/s | 50 ticks/s |
| Ladybug pose sampling | 60 Hz | 50 Hz |
| Maze and insect updates | 30 fps | 25 fps |
| Sound and input | 60 Hz | 50 Hz |

Startup selects the palette for the video standard. Movement uses the
same increments per tick, so covering the same distance takes longer on PAL.

Only a limited amount of drawing fits into vertical blank. The Kernel can
spread large transfers across several refreshes. If both live updates
are due and only one fits, the board takes priority. See
[live gameplay](PresentationFlow.md#live-gameplay) for how the presenters
schedule the two paths.

A **display list interrupt (DLI)** runs while the screen is being drawn.
The [raster engine](../Sources/LadyBug/Kernel/Internal/Raster/RasterEngine.s)
changes positions and colors between bands of scanlines. This lets
the status panel reuse the players that drew the ladybug higher up.
The [cadence checks](Build.md#cadence-checks) exercise these transitions
in Atari800. Physical hardware timing needs separate testing.

## Sound and input

POKEY has four sound channels. During vertical blank, the
[sound driver](../Sources/LadyBug/Kernel/SoundDriver.swift8) decides
which channels a request can use and advances the active tracks.
A timed rest keeps its channel until the track resumes or ends.

[InputDriver](../Sources/LadyBug/Kernel/InputDriver.swift8) samples
the joystick, START and keyboard, distinguishing new presses from held
keys. Presentation uses hardware randomness for effects such as the
title Easter egg. Core uses its own deterministic sequence so those effects
cannot change gameplay.
