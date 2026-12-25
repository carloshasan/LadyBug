# Resources

Lady Bug stores artwork, fonts, sprites, palettes and sound in
[PNG and JSON files](../Resources/LadyBug/). BuildKit converts them into
compact data the Atari can use directly.

## Resource pipeline

**PNG and JSON → BuildKit → binary data and assembly definitions → game**

[build.py](../build.py) pairs each resource with an [Atari encoder](../Library/Extensions/Atari/).
The Kernel places the resulting data in memory. [Presentation](../Sources/LadyBug/Presentation/Assets/)
selects images, text and colors by ID.

## Graphics

The encoders read pixel indices from opaque, indexed PNGs. The RGB palette
is a preview. Cells are numbered from zero, left to right and top to bottom,
including blank and repeated cells.

| Resource | Representation |
|---|---|
| [Font](../Resources/LadyBug/Fonts/BitmapFont.png) | 32 monochrome glyphs, each 5 × 6 pixels. The letter O shares the zero glyph. |
| [Scenes](../Resources/LadyBug/Scenes/) | JSON maps arrange tiles measuring 4 × 8 pixels to form each screen. Borders, credits and status icons use separate bitmap images. |
| [Insects](../Resources/LadyBug/Sprites/SoftSprites.png) | Each species has three poses per direction, each 8 × 8 pixels. The [mask sheet](../Resources/LadyBug/Sprites/SoftSpriteMasks.png) follows the same order and marks which pixels receive the species color. |
| [Hardware sprites](../Resources/LadyBug/Sprites/PlayerSprites.json) | Each image combines one or two bitmap planes with named colors. Image IDs start at 144 in file order. |
| [Decals](../Resources/LadyBug/Sprites/Decals.png) | Icons, letters and vegetables occupy cells measuring 8 × 8 pixels. Each cell supplies two independently addressable halves. |

### Colors

[ColorMap.json](../Resources/LadyBug/ColorMap.json) gives each color an
explicit `id` matching `GraphicsDriver.Color` and hardware values for NTSC
and PAL. IDs start at zero with no gaps. JSON key order has no effect.
Startup selects the palette so both standards share the same artwork.

## Audio

[SoundBank.json](../Resources/LadyBug/Audio/SoundBank.json) assigns each
sound an explicit ID and up to four POKEY tracks. IDs start at zero with
no gaps. Each track contains duration, frequency and control values.
Duration counts display refreshes. A zero control value creates a timed
rest that keeps the channel occupied.

## Build integration

BuildKit writes packed bytes (`.bin`) and ca65 definitions (`.inc`) under
[`work/resources/`](Build.md#output-and-project-files).
[Manifest.s](../Sources/LadyBug/Kernel/Data/Manifest.s) sets the assembly
order. Each asset file selects its memory segment and checks the generated
data against the game’s expectations.

BuildKit compresses scene blocks with ZX02. At [scene entry](Atari.md#scene-loading),
the Kernel expands them directly into display memory.
