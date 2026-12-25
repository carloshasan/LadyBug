;
; CardSceneAssets.s
; LadyBug
;
; Card changes applied after Instruction and before the shared Status icons.
;
; Ownership: Card display list, player bands, raster rows and static reward maps.
; Dependencies: SceneLoader, instruction reset and native raster layout.
;

CARD_RASTER_ROWS = 6

; A sprite starting on a color change needs its position and blend set
; in the preceding row. Include that first scanline in the previous band.
; EXTRA moves in two-scanline steps, so its last line still selects the next row.
.macro cardPlayerBands
        playerBasePages
        .byte   CARD_RASTER_ROWS
        .res    36, 0
        .res    71, 1
        .res    48, 2
        .res    32, 3
        .res    35, 4
        .res    34, 5
.endmacro

; Build the Card raster rows with four lower color changes.
.macro cardRasterRows bank
        rasterPlayfieldBaseRows bank
        rasterLowerRow bank, 2, GraphicsDriver__Color__YELLOW, HW_GTIA_COLPF3
        rasterLowerRow bank, 3, GraphicsDriver__Color__BLUE, HW_GTIA_COLPF3
        rasterLowerRow bank, 4, GraphicsDriver__Color__RED, HW_GTIA_COLPF3
        rasterLowerRow bank, 5, GraphicsDriver__Color__BLUE, HW_GTIA_COLPF0
.endmacro

.segment "SCENE_RODATA"

card_scene_start:
        sceneDisplayListBlock cardSceneBlockList, cardDisplayList, 0
        sceneBlock cardSceneBlockBands, PlayerGraphicsDriver__pages, PLAYER_BAND_BYTES, cardPlayerBands
        sceneRasterBanks cardSceneBlockRows, cardRasterRows, 0, RASTER_SCENE_BYTES
            .byte   6, 5
            .res    4, 1

extra_scene_start:
        sceneBlockBegin extraSceneBlockCharacters, GraphicsDriver__workingCharset
.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "ExtraTileSet.inc"
        .assert ExtraTileSet__PIXEL_BYTES <= WORKING_CHARSET_BYTES, error, "Extra charset overflow"
.endif
        sceneBlockEnd extraSceneBlockCharacters, ExtraTileSet__PIXEL_BYTES
        sceneBlockBegin extraSceneBlockMap, Screen::playfield
.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "ExtraTileMap.inc"
        .assert ExtraTileMap__COLUMNS = TILE_ROW_COLUMNS, error, "Extra row width"
.endif
        sceneBlockEnd extraSceneBlockMap, Screen::lower_bitmap-Screen::playfield
        .word 0

special_scene_start:
        sceneBlockBegin specialSceneBlockCharacters, GraphicsDriver__workingCharset
.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "SpecialTileSet.inc"
        .assert SpecialTileSet__PIXEL_BYTES <= WORKING_CHARSET_BYTES, error, "Special charset overflow"
.endif
        sceneBlockEnd specialSceneBlockCharacters, SpecialTileSet__PIXEL_BYTES
        sceneBlockBegin specialSceneBlockMap, Screen::playfield
.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "SpecialTileMap.inc"
        .assert SpecialTileMap__COLUMNS = TILE_ROW_COLUMNS, error, "Special row width"
.endif
        sceneBlockEnd specialSceneBlockMap, Screen::lower_bitmap-Screen::playfield
        .word 0
