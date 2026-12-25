;
; Manifest.s
; LadyBug
;
; Collects the Kernel data files in one assembly unit.
;
; Ownership: Order audio, graphics and scene streams in the linked image.
; Dependencies: Generated resources, game IDs, driver layouts and scene encoding macros.
;

; Audio
.include "SoundBankAssets.s"

; Graphics
.include "BitmapFontAssets.s"
.include "ColorMapAssets.s"
.include "DecalsAssets.s"
.include "EasterEggAssets.s"
.include "PlayerSpritesAssets.s"
.include "SoftSpritesAssets.s"
.include "SoftSpriteDriver+Addresses.s"
.include "TimeBarPatches.s"

; SceneRaster establishes the raster layout origin before the scene streams.
.include "SceneEncoding.inc"
.include "SceneRaster.inc"
.include "SceneLayout.inc"

.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "DisplayLists.inc"
.endif

; Scene streams and the shared resident charset in link order
.include "BoardSceneAssets.s"
.include "CardSceneAssets.s"
.include "HeaderTileSetAssets.s"
.include "InstructionSceneAssets.s"
.include "StatusSceneAssets.s"
.include "TitleCreditSceneAssets.s"
.include "TitleSceneAssets.s"
