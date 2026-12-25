;
; BoardSceneAssets.s
; LadyBug
;
; Board changes applied after Instruction and before the shared Status icons.
;
; Ownership: Board tile pool, display list, player bands and raster rows.
; Dependencies: Instruction base, driver layouts and scene decoder.
;

BOARD_RASTER_ROWS = 3
BOARD_PLAYFIELD_LMS = 14
BOARD_LAST_OVERLAY_ROW = SOFT_SPRITE_MAP_ROWS-2

; Emit the Board player base pages and three-band scanline map.
.macro boardPlayerBands
        playerBasePages
        .byte   BOARD_RASTER_ROWS
        .res    36, 0
        .res    186, 1
        .res    34, 2
.endmacro

; Emit the header and playfield raster rows shared by Board, Card and Instruction.
.macro rasterPlayfieldBaseRows bank
        rasterTopRow bank, HeaderTileSet__PIXELS, GraphicsDriver__Color__YELLOW, GraphicsDriver__Color__GRAY, GraphicsDriver__Color__BLUE, GraphicsDriver__Color__RED, GraphicsDriver__Color__BLACK
        rasterPlayfieldRow bank, GraphicsDriver__Color__PURPLE, GraphicsDriver__Color__WHITE, GraphicsDriver__Color__GREEN, GraphicsDriver__Color__BLUE
.endmacro

; Build the Board raster rows with blue status text.
.macro boardRasterRows bank
        rasterPlayfieldBaseRows bank
        rasterLowerRow bank, 2, GraphicsDriver__Color__BLUE, HW_GTIA_COLPF0
        rasterLowerRow bank, 3
        rasterLowerRow bank, 4
        rasterLowerRow bank, 5
.endmacro

.segment "SCENE_RODATA"

board_scene_start:
        sceneBlock boardSceneBlockPool, TileDriver__state+TileState::pool_count, TileState::released_cell-TileState::pool_count, {tilePool SOFT_SPRITE_FIRST_GLYPH-TILE_POOL_FIRST_GLYPH}
        sceneDisplayListBlock boardSceneBlockList, boardDisplayList, 0
        sceneBlock boardSceneBlockBands, PlayerGraphicsDriver__pages, PLAYER_BAND_BYTES, boardPlayerBands
        sceneRasterBanks boardSceneBlockRows, boardRasterRows, 0, RASTER_SCENE_BYTES
            .byte   6, 5, 1
            .res    3, 0
