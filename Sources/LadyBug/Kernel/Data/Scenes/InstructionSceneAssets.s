;
; InstructionSceneAssets.s
; LadyBug
;
; Instruction screen and base state for Card and Board.
;
; Ownership: Shared playfield, tile and text initialization and Instruction display setup.
; Dependencies: SceneLoader and native raster layout.
;

.include "PlayfieldBorders.inc"
.assert PlayfieldBorders__WIDTH = 160 .and PlayfieldBorders__HEIGHT = 8, error, "Expected 160x8 PlayfieldBorders bitmap"

INSTRUCTION_TOP_ROWS = 6

; Emit map geometry, charset and free-glyph pool for the shared playfield.
.macro playTileLayout
        .local play_bytes
        play_bytes = Screen::lower_bitmap-Screen::playfield
        .word Screen::playfield, Screen::header, 0, play_bytes
        .byte TILE_ROW_COLUMNS, TILE_ROW_COLUMNS
        .word play_bytes, Screen::HEADER_BYTES, GraphicsDriver__workingCharset
        .byte TILE_POOL_FIRST_GLYPH
        tilePool TILE_GLYPH_CAPACITY
.endmacro

; Clear the shared playfield text shadow and emit its bitmap geometry.
.macro playTextLayout
        .res TextState::address, 0
        textGeometry
.endmacro

INSTRUCTION_RASTER_ROWS = 4

; Emit the Instruction player base pages and four-band scanline map.
.macro instructionPlayerBands
        playerBasePages
        .byte   INSTRUCTION_RASTER_ROWS
        .res    36, 0
        .res    54, 1
        .res    132, 2
        .res    34, 3
.endmacro

; Build the Instruction raster rows with a blue lower playfield-color write.
.macro instructionRasterRows bank
        rasterPlayfieldBaseRows bank
        rasterLowerRow bank, 2
        rasterLowerRow bank, 3, GraphicsDriver__Color__BLUE, HW_GTIA_COLPF0
        rasterLowerRow bank, 4
        rasterLowerRow bank, 5
.endmacro

.segment "SCENE_RODATA"

instruction_scene_start:
        sceneBlockBegin instructionSceneBlockCharacters, GraphicsDriver__workingCharset
.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "PlayfieldTileSet.inc"
        .assert PlayfieldTileSet__COUNT = TILE_POOL_FIRST_GLYPH, error, "Playfield glyph pool boundary"
        .assert PlayfieldTileSet__TILE_BYTES = TileDriver__GLYPH_BYTES, error, "Playfield tile stride"
        .res WORKING_CHARSET_BYTES-PlayfieldTileSet__PIXEL_BYTES, 0
.endif
        sceneBlockEnd instructionSceneBlockCharacters, WORKING_CHARSET_BYTES

        sceneBlockBegin instructionSceneBlockScreen, Screen::header
.ifdef LADYBUG_SCENE_SOURCE_PASS
.include "HeaderTileMap.inc"
        .assert HeaderTileMap__COLUMNS = TILE_ROW_COLUMNS, error, "Header row width"
        .assert HeaderTileMap__MAP_BYTES = Screen::HEADER_BYTES, error, "Header map size"
        .assert PlayfieldBorders__ROW_BYTES = TILE_ROW_COLUMNS, error, "Border row width"
        .incbin "PlayfieldBorders.bin", 0, INSTRUCTION_TOP_ROWS*PlayfieldBorders__ROW_BYTES
.include "PlayfieldTileMap.inc"
        .assert PlayfieldTileMap__COLUMNS = TILE_ROW_COLUMNS, error, "Playfield row width"
        .assert PlayfieldTileMap__ROWS = SOFT_SPRITE_MAP_ROWS, error, "Playfield row count"
        .incbin "PlayfieldBorders.bin", INSTRUCTION_TOP_ROWS*PlayfieldBorders__ROW_BYTES
        .res 11*TILE_ROW_COLUMNS, 0
.endif
        sceneBlockEnd instructionSceneBlockScreen, GraphicsDriver__screen__END-Screen::header

        sceneBlock playSceneBlockTiles, TileDriver__state+TileState::map_address, TileState::released_cell-TileState::map_address, playTileLayout
        sceneBlock playSceneBlockText, TextDriver__state, .sizeof(TextState), playTextLayout
        .word 0

instruction_scene_layout:
        sceneDisplayListBlock instructionSceneBlockList, instructionDisplayList, 0
        sceneBlock instructionSceneBlockBands, PlayerGraphicsDriver__pages, PLAYER_BAND_BYTES, instructionPlayerBands
        sceneRasterBanks instructionSceneBlockRows, instructionRasterRows, 0, RASTER_SCENE_BYTES
            .byte   6, 5, 0, 1, 0, 0
