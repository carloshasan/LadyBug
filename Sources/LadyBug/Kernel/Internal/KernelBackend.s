;
; KernelBackend.s
; LadyBug
;
; Assembles the Kernel modules in dependency order.
;
; Ownership: Include order for memory, drivers and data.
; Dependencies: Swift8 storage bindings and the Kernel data manifest.
;

; Memory: shared compile-time views followed by component and zero-page storage.
.include "AtariRegisters.inc"
.include "KernelRegisters.s"
.include "KernelLayouts.inc"
.include "KernelState.s"
.include "KernelDMABuffers.s"
.include "KernelSharedBuffers.s"

; Frame transfers define the zero-page scratch used by PMG overlays.
.include "FrameDriver+Transfer.s"
.include "FrameDriver+Preparation.s"
.include "FrameDriver+Admission.s"
.include "FrameDriver+Drain.s"

; Raster dispatch macros must precede overlay planning.
.include "RasterEngine.s"

; Player/missile graphics (PMG) bank staging, image submission and overlays.
.include "PlayerGraphicsDriver+BankStaging.s"
.include "PlayerGraphicsDriver.s"
.include "PlayerGraphicsDriver+Overlays.s"

; Frame publication uses the PMG bank swap and defines the raster row macros.
.include "FrameDriver+Commit.s"
.include "PlayerRasterDriver+Validation.s"
.include "PlayerRasterDriver+Encoding.s"
.include "PlayerRasterDriver+Planning.s"

; Sound playback and VBI requests.
.include "SoundDriver.s"

; Scene loading and decompression.
.include "SceneLoader.s"
.include "SceneLoader+Decoding.s"

; Tiles and row patches.
.include "TileDriver.s"
.include "PatchDriver.s"

; Software sprite submission, caching and composition.
.include "SoftSpriteDriver+Submission.s"
.include "SoftSpriteDriver+Cache.s"
.include "SoftSpriteDriver.s"

; Bitmap text, colors, glyphs and decals.
.include "TextDriver.s"
.include "ColorDriver.s"
.include "GlyphDriver.s"
.include "GlyphDriver+Decals.s"

; Easter egg drawing and video standard selection.
.include "EasterEggDriver.s"
.include "StartupPatchDriver.s"
.include "ColorMap.s"

; Audio, graphics and scene data.
.include "../Data/Manifest.s"

; Presentation advances one patch per accepted tick across both laps.
.assert TIME_BAR_PATCH_COUNT = 2*TimeBar__FULL_TICKS, error, "Time bar patch count must cover two laps"
