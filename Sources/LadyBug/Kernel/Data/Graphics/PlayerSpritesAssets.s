;
; PlayerSpritesAssets.s
; LadyBug
;
; Supplies hardware sprite images for player/missile graphics.
;
; Ownership: Place and validate the player sprite bank for the PMG driver.
; Dependencies: PlayerSprites.inc and the game image ID range.
;

PLAYER_IMAGE_FIRST = 144

.segment "RODATA"
.include "PlayerSprites.inc"
player_image_rows_end = PlayerSprites__PIXELS + PlayerSprites__PIXEL_BYTES

.assert PLAYER_IMAGE_FIRST + PlayerSprites__COUNT <= 256, error, "Image ID overflow"
.assert PlayerSprites__COUNT = 48, error, "Expected image IDs 144–191"
.assert PlayerSprites__WIDTH = 8 .and PlayerSprites__BITMAP_HEIGHT = 16, error, "Expected 8x16 PMG cells"
.assert PlayerSprites__BITMAP_BYTES = 16, error, "Expected one byte per PMG row"
