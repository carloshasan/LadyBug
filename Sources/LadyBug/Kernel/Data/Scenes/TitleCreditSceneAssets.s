;
; TitleCreditSceneAssets.s
; LadyBug
;
; Contains the alternating title credit bitmap with its compact Chilean flag.
;
; Ownership: Title bitmap and display list overlay and replacement raster writes.
; Dependencies: title bitmap memory, raster banks and the scene-stream decoder.
; Five-row HOMEBREW PORT BY heading and six-row PEL SOFT / Chilean flag / 2026.
; Reuses the title screen map and 49-byte display list.
; Prompt PF0 blinks in part1; part2 restores flag blue below the prompt.
;

.include "TitleCredit.inc"
.assert TitleCredit__WIDTH = 72 .and TitleCredit__HEIGHT = 11, error, "Expected 72x11 TitleCredit bitmap"

; The credit overlay starts after the Title prompt in the shared display list.
TITLE_PROMPT_BYTES = 24

CREDIT_HEADING_ROWS = 5
CREDIT_WRITES = 2
CREDIT_ROW_BYTES = CREDIT_WRITES*RasterEngine__ROW_WRITE_BYTES+RasterEngine__ROW_STORE_BYTES

; Emit the six Title row write counts with the playfield count selected by the caller.
.macro titleRasterWriteCounts playfieldWrites
        .byte   6, playfieldWrites, 1
        .res    3, 0
.endmacro

; Replace the Title playfield entry and color writes while retaining its trailing jump.
.macro titleCreditRasterRows bank
        ; Replace the entry jump and slots. Keep the Title row's trailing jump.
        rasterRowStart bank, 1, CREDIT_ROW_BYTES
        .res (RasterEngine__PLAYFIELD_ROW_WRITES-CREDIT_WRITES)*RasterEngine__ROW_WRITE_BYTES, OPCODE_NOP
        rasterColorLoad lda, GraphicsDriver__Color__PURPLE
        rasterColorLoad ldx, GraphicsDriver__Color__RED
        sta     HW_ANTIC_WSYNC
        sta     HW_GTIA_COLPF0
        stx     HW_GTIA_COLPF2
.endmacro

.segment "SCENE_RODATA"

title_credit_scene_start:
        sceneCenteredBitmapBlock titleCreditSceneBlockHeading, Screen::header, "TitleCredit.bin", TitleCredit__ROW_BYTES, 0, CREDIT_HEADING_ROWS
        sceneCenteredBitmapBlock titleCreditSceneBlockFlag, Screen::lower_bitmap+6*TILE_ROW_COLUMNS, "TitleCredit.bin", TitleCredit__ROW_BYTES, CREDIT_HEADING_ROWS, TitleCredit__HEIGHT-CREDIT_HEADING_ROWS
        sceneDisplayListBlock creditSceneBlockList, titleCreditDisplayList, TITLE_PROMPT_BYTES
        sceneRasterBanks titleCreditSceneBlockRows, titleCreditRasterRows, raster_own_entry_0_1-raster_bank_0, raster_own_tail_0_1-raster_own_entry_0_1
            titleRasterWriteCounts CREDIT_WRITES
