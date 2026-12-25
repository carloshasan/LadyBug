;
; SoftSpritesAssets.s
; LadyBug
;
; Pairs insect images with their playfield masks.
;
; Ownership: Place the insect sheet and check the image ID range.
; Dependencies: SoftSprites.inc, SoftSpriteMasks.inc and PLAYER_IMAGE_FIRST from PlayerSpritesAssets.s.
;

.segment "RODATA"
.include "SoftSprites.inc"
.assert SoftSprites__COUNT <= PLAYER_IMAGE_FIRST, error, "Image ID ranges overlap"
.include "SoftSpriteMasks.inc"
