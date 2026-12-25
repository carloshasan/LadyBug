;
; TitleSceneAssets.s
; LadyBug
;
; Title base screen, also loaded before the Title Credit overlay.
;
; Ownership: Title map, driver state, display list and raster banks.
; Dependencies: SceneLoader and native raster layout.
;

.include "TitleFooter.inc"
.assert TitleFooter__WIDTH = 112 .and TitleFooter__HEIGHT = 12, error, "Expected 112x12 TitleFooter bitmap"

TITLE_MAP_ROWS = 8
TITLE_PLAYFIELD_LMS = 4
TITLE_LAST_OVERLAY_ROW = TITLE_MAP_ROWS-2

; Clear unused Title map cells and emit the tile layout for the active screen map.
.macro titleTileLayout
        .res TileState::map_address-TITLE_MAP_ROWS*TILE_ROW_COLUMNS, 0
        .word Screen::playfield, 0, 0, 0
        .byte TILE_ROW_COLUMNS, 0
        .word TITLE_MAP_ROWS*TILE_ROW_COLUMNS, 0
        .res TileState::released_cell-TileState::charset, 0
.endmacro

; Clear the final Title text-shadow row and emit its bitmap geometry.
.macro titleTextLayout
        .res TILE_ROW_COLUMNS, 0
        textGeometry
.endmacro

TITLE_RASTER_ROWS = 3

; Emit the Title player base pages and three-band scanline map.
.macro titlePlayerBands
        playerBasePages
        .byte   TITLE_RASTER_ROWS
        .res    164, 0
        .res    92, 1
.endmacro

; Build the Title raster rows and restore flag blue below the prompt.
.macro titleRasterRows bank
        rasterTopRow bank, GraphicsDriver__workingCharset, GraphicsDriver__Color__PURPLE, GraphicsDriver__Color__WHITE, GraphicsDriver__Color__GREEN, GraphicsDriver__Color__LIGHT_BLUE, GraphicsDriver__Color__BLACK
        ; The single playfield write occupies the final slot after the unused prefix.
        jmp     .ident(.sprintf("raster_own_tail_%d_1", bank))-RASTER_SINGLE_BYTES
        .res    (RasterEngine__PLAYFIELD_ROW_WRITES-1)*RasterEngine__ROW_WRITE_BYTES, OPCODE_NOP
        rasterColorLoad lda, GraphicsDriver__Color__PURPLE
        sta     HW_ANTIC_WSYNC
        sta     HW_GTIA_COLPF0
        rasterRowEnd bank, 1
        ; Restore flag blue below the blinking prompt for the credit overlay.
        rasterLowerRow bank, 2, GraphicsDriver__Color__DARK_BLUE, HW_GTIA_COLPF0
        rasterLowerRow bank, 3
        rasterLowerRow bank, 4
        rasterLowerRow bank, 5
.endmacro

.segment "SCENE_RODATA"

title_scene_start:
        sceneBlockBegin titleSceneBlockCharacters, GraphicsDriver__workingCharset
.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "TitleTileSet.inc"
        .assert TitleTileSet__COUNT <= EGG_GLYPH_FIRST, error, "Title tiles overlap Easter egg glyphs"
        .assert TitleTileSet__TILE_BYTES = TileDriver__GLYPH_BYTES, error, "Title tile stride"
        .res WORKING_CHARSET_BYTES-TitleTileSet__PIXEL_BYTES, 0
.endif
        sceneBlockEnd titleSceneBlockCharacters, WORKING_CHARSET_BYTES

        sceneBlockBegin titleSceneBlockMap, Screen::playfield
.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "TitleTileMap.inc"
        .assert TitleTileMap__COLUMNS = TILE_ROW_COLUMNS, error, "Title map width"
.endif
        sceneBlockEnd titleSceneBlockMap, TITLE_MAP_ROWS*TILE_ROW_COLUMNS

        sceneCenteredBitmapBlock titleSceneBlockFooter, Screen::lower_bitmap, "TitleFooter.bin", TitleFooter__ROW_BYTES, 0, TitleFooter__HEIGHT
        sceneBlock titleSceneBlockTiles, TileDriver__state+TITLE_MAP_ROWS*TILE_ROW_COLUMNS, TileState::released_cell-TITLE_MAP_ROWS*TILE_ROW_COLUMNS, titleTileLayout
        sceneBlock titleSceneBlockText, TextDriver__state+5*TILE_ROW_COLUMNS, .sizeof(TextState)-5*TILE_ROW_COLUMNS, titleTextLayout
        sceneDisplayListBlock titleSceneBlockList, titleDisplayList, 0
        sceneBlock titleSceneBlockBands, PlayerGraphicsDriver__pages, PLAYER_BAND_BYTES, titlePlayerBands
        sceneRasterBanks titleSceneBlockRows, titleRasterRows, 0, RASTER_SCENE_BYTES
            titleRasterWriteCounts 1
