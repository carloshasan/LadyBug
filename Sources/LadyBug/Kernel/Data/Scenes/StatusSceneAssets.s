;
; StatusSceneAssets.s
; LadyBug
;
; Contains the static bitmap and player images shared by Card and Play.
;
; Ownership: Screen icons and the corresponding text shadow bytes.
; Dependencies: scene loader and the existing status bitmap layout.
;

.include "StatusIconsGreen.inc"
STATUS_ICON_COLUMN = 2
STATUS_ICON_LINE = 224
STATUS_ICON_COLOR = GraphicsDriver__Color__RED
STATUS_LIVES_X = STATUS_ICON_COLUMN*TILE_PIXELS_PER_COLUMN
STATUS_VEGETABLE_X = STATUS_LIVES_X+22
.assert StatusIconsGreen__WIDTH = 32 .and StatusIconsGreen__HEIGHT = 7, error, "Expected 32x7 StatusIconsGreen bitmap"

; Rows shared by the bitmap and text shadow contain the spots and stem.
.macro statusIconTextRows
        .repeat 5, row
            .incbin "StatusIconsGreen.bin", (row+1)*StatusIconsGreen__ROW_BYTES, StatusIconsGreen__ROW_BYTES
            .res TILE_ROW_COLUMNS-StatusIconsGreen__ROW_BYTES, 0
        .endrepeat
.endmacro

; Place the shared Card and Board icons in their lower-bitmap rows.
.macro statusIcons
        .incbin "StatusIconsGreen.bin", 0, 2
        .res TILE_ROW_COLUMNS-2, 0
        statusIconTextRows
        .incbin "StatusIconsGreen.bin", 6*StatusIconsGreen__ROW_BYTES, 7
.endmacro

; One player strip per icon, lives first.
.segment "RODATA"
.include "StatusIconsRed.inc"
.assert StatusIconsRed__COUNT = 2, error, "Expected two status player images"
.assert StatusIconsRed__SPRITE_BYTES = StatusIconsGreen__HEIGHT, error, "Status image height mismatch"

.segment "SCENE_RODATA"

status_scene_start:
        sceneBlock statusSceneBlockIcons, Screen::lower_bitmap+6*TILE_ROW_COLUMNS+STATUS_ICON_COLUMN, 6*TILE_ROW_COLUMNS+7, statusIcons
        sceneBlock statusSceneBlockShadow, TextDriver__state+TextState::shadow+STATUS_ICON_COLUMN, 5*TILE_ROW_COLUMNS, statusIconTextRows
        .word 0
