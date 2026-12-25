# Architecture

Lady Bug separates deterministic gameplay from the constraints of the Atari
display. The application advances Core, Presentation chooses what to show
and the Kernel decides when it can safely reach the hardware. Static storage
and scalar calls keep memory use and call costs visible on the 6502.

## Layers and ownership

![Runtime architecture: application, Core, presentation and Kernel](Images/Architecture.svg)

### Screen ownership

`Presentation` routes Title, Instructions, Card and Fanfare to their screen presenters.
`PlayPresenter` handles Play, Demo, Dead, Clear and Game Over.
`RewardPresenter` delegates frozen board pictures to `PlayPresenter` during
LETTERS, then uses `RewardView` for the selected celebration. Level cards
and rewards share the Card raster layout and `FrameView` header and status.
`FrameSchedule` determines eligibility without reading actor data or selecting
a screen. The Kernel makes the final publication decision. See
[presentation flow](PresentationFlow.md) for ordering and retries.

| Owner | Responsibility |
|---|---|
| `LadyBugApplication` | Startup, input commands, simulation catch-up and clock resynchronization. |
| `Core` | Rules, actor/board state, deterministic randomness, timers and sound cues. |
| `Presentation` | Capture changes and cues, select a screen and track accepted mode. |
| `FrameSchedule` | Coordinated frame eligibility, live deadlines, Playfield slot reservation and entry display wait. |
| `PlayPresenter` | Board modes, entry, Player seeding and Playfield submissions. |
| `RewardPresenter` | Coordinate the frozen board, reward animation, music handoff and wedding pickup cue within Fanfare. |
| `LadybugPresenter` | Prepare the board actor, compare live poses and submit changed Player frames. |
| Screen presenters | Read Core state, prepare view inputs, submit work and acknowledge accepted changes. |
| `AudioPresenter` | Retain cues, request title silence and gate the Easter egg music. |
| Views | Own input records, layout, visual choices, scene entry and composition order. |
| Renderers | Format and draw prepared values and maintain drawing caches. |
| `VBIService` | Own the VBlank clock and order graphics, sound and input work. |
| Kernel drivers | Hardware access, storage, queue admission, raster preparation and safe publication. |

The [graphics pipeline](Atari.md#graphics-pipeline) shows how FrameDriver
hands off the Player banks and Playfield queue independently during live play.

`World` owns Core singletons, four insects and twenty gates. Components use named
storage and scalar interfaces, without dynamic allocation or virtual dispatch.

[The resource pipeline](Resources.md#resource-pipeline) shows how editable artwork and audio
reach game assets and drivers through generated ca65 includes.
[KernelBackend.s](../Sources/LadyBug/Kernel/Internal/KernelBackend.s) composes
drivers and the [data manifest](../Sources/LadyBug/Kernel/Data/Manifest.s)
in one ca65 assembly unit. The manifest controls inclusion order only.
Each resource owner selects its segment, composes its data and checks
constraints on the content.

- [GraphicsDriver.Scene](../Sources/LadyBug/Kernel/GraphicsDriver.swift8) and
  [SoundDriver.Sound](../Sources/LadyBug/Kernel/SoundDriver.swift8) define the
  public IDs Presentation uses to request scenes and sounds. Core has no
  dependency on these IDs or asset data.
- [Presentation/Assets](../Sources/LadyBug/Presentation/Assets/) maps gameplay
  values to image IDs, colors, text and tile choices. Views and renderers use
  these Swift8 tables and call public drivers to draw.
- [Kernel/Data](../Sources/LadyBug/Kernel/Data/) places packed graphics and audio,
  binds screen addresses and composes display lists and scene streams.
- [Kernel/Internal](../Sources/LadyBug/Kernel/Internal/) owns storage, execution
  and reusable encoding macros. Drivers own cache address tables and check
  compatibility with their inputs.

### Kernel assembly composition

Kernel data and drivers share symbols within one layer. Drivers read packed
tables and scene streams. Data definitions use driver layouts and encoding
macros to assemble destination addresses and raster instructions. These
references resolve during assembly and linking. They require no runtime
address table beyond the data formats themselves.

Core owns the time-bar duration. Presentation maps accepted progress to patch
IDs. The Kernel data file describes the artwork independently. At the end of
assembly, KernelBackend checks that the two laps cover the progress range
implied by `TimeBar.FULL_TICKS`. This is a compile-time check only. Core
does not reference the artwork and drivers do not read Core state.

## Data and lifecycle contracts

- Presenters write View-owned input records, stable during synchronous rendering.
- Renderers read prepared View data and immutable layout. They cannot mutate
  those inputs or call View behavior. The instruction legend and high score
  share `InstructionView.Layout`. The only direct reads of mutable game
  or presenter data are BoardRenderer’s synchronous, read-only borrows of
  the pickup grid and BoardChangesPresenter’s retained rows.
- During live Play and Demo, only LadybugPresenter writes `LadybugView.data`.
  Playfield drawing leaves the last pose intact for comparison. Its color
  serves both PF3 and the pickup popup.
- A live board update gives changed gates priority over individual cells.
  When a gate changes, the presenter refreshes the complete set of orientations
  so adjacent lanes agree. BoardRenderer draws both halves of a lane from
  the same geometry. It can group writes only when the entire group fits.
- PlayView selects the retained vegetable image and horizontal position.
  PlayerGraphicsDriver owns its fixed Board line and both banks of pixels.
- InsectsView selects the image and species color for each visible insect.
  SoftSpriteDriver validates and composes the software images.
  PlayerGraphicsDriver plans [color overlays](Atari.md#hardware-players-and-color-overlays)
  around the retained vegetable. FrameDriver orders these operations and
  VBI publishes the masks with the cells they color. Core knows nothing
  about hardware player allocation.
- Header, legend and status caches track prepared drawing. Scene setup
  resets them so the first picture redraws all required fields.
- GameOverView selects the blink phase and owns the layout. BoardRenderer
  draws the banner and restores the underlying lanes and gutters.
- [SoundDriver.swift8](../Sources/LadyBug/Kernel/SoundDriver.swift8) owns
  sound state and admission policy. [SoundDriver.s](../Sources/LadyBug/Kernel/SoundDriver.s)
  installs admitted tracks and advances playback during VBI. Core randomness stays independent of
  presentation-only hardware randomness.

For handoff rules, see [coordinated screens](PresentationFlow.md#coordinated-screens),
[live submissions](PresentationFlow.md#live-gameplay) and
[bank lifetimes](Atari.md#graphics-pipeline).

## Core composition

[Game](../Sources/LadyBug/Core/Game.swift8) controls modes and the session.
[Board](../Sources/LadyBug/Core/Playfield/Board.swift8) runs each active tick
in the following order. The order determines which interactions can occur
in the same tick.

1. Honor a pickup pause.
2. Advance insect age/pursuit, release timer and color cycle.
3. Collect the nest vegetable if touched.
4. Rebuild routes incrementally, move eligible insects up to one pixel and check
   for skulls on arrival at a cell center.
5. Move the ladybug and process her pickup.
6. Check insect collision and board completion.

Ladybug owns movement and corner cuts. When a gate turns, Maze updates
the open lanes and Paths invalidates the route map. Paths builds the next
map incrementally while Pursuit reads the last complete one. InsectGroup
advances a shared movement fraction. Each Insect owns its movement,
waiting animation and freeze countdown.

Placement deals the board through Pickups. The vegetable stays outside
the grid and never counts toward completion. LevelConfig selects its kind
and PickupAssets converts that kind to an image. BoardChanges records
what changed at the point of mutation so Presentation can update the
display without comparing entire boards.

See [game design](Game.md) for observable rules and
[Core](../Sources/LadyBug/Core/) for the algorithms and tables.
