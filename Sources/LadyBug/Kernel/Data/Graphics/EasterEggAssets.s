;
; EasterEggAssets.s
; LadyBug
;
; Combines green PMG strips with white playfield pixels for each pose.
;
; Ownership: Lay out and validate one page per pose in each sheet.
; Dependencies: EasterEggGreen.inc, EasterEggWhite.inc and the compressed scene stream.
;

EGG_HEIGHT = 64
EGG_POSE_COUNT = 3
EGG_PLANE_BYTES = EGG_POSE_COUNT*256

.segment "SCENE_RODATA"
egg_data:
.ifdef LADYBUG_SCENE_SOURCE_PASS
EasterEggAssets__BLOCK_START:
.include "EasterEggGreen.inc"
        .assert EasterEggGreen__HEIGHT = EGG_HEIGHT, error, "Green strip height"
        .assert EasterEggGreen__PIXEL_BYTES = EGG_PLANE_BYTES, error, "Green pose pages"
.include "EasterEggWhite.inc"
EasterEggAssets__BLOCK_END:
        .assert EasterEggWhite__COUNT = EGG_POSE_COUNT, error, "White pose count"
        .assert EasterEggWhite__SPRITE_BYTES = 256, error, "White pose page"
.else
        .incbin "EasterEggAssets.zx02"
.endif
