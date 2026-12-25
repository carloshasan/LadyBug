;
; PlayerRasterDriver+Encoding.s
; LadyBug
;
; Encodes player rows in the inactive raster bank.
;
; Ownership: row encoding, bank entry patches and lookup tables.
; Dependencies: prepared rows, timing checks, fixed buffers and foreground registers.
;

; Only the player encoder emits these immediate loads and absolute stores.
PlayerRasterDriver__LDA_IMMEDIATE = $a9
PlayerRasterDriver__LDX_IMMEDIATE = $a2
PlayerRasterDriver__LDY_IMMEDIATE = $a0
PlayerRasterDriver__STA_ABSOLUTE = $8d
PlayerRasterDriver__STX_ABSOLUTE = $8e
PlayerRasterDriver__STY_ABSOLUTE = $8c

BOARD_MIDDLE_BAND = 1
BOARD_LOWER_BAND = 2
.assert BOARD_RASTER_ROWS = BOARD_LOWER_BAND+1, error, "Board reuse requires exactly three rows"
BOARD_PAIR_PLAYERS = 2
; PRIOR precedes the HPOS/color pairs. GRACTL follows them.
FIRST_RETAINED_WRITE = 1+2*BOARD_PAIR_PLAYERS
TOP_CONTROL_WRITES = 2

; Kernel registers: local views of the shared 16-byte foreground workspace.
; Written after planner/admission return; encoding makes no further borrower calls.
row_length       = KernelRegisters__R12

; X selects the row. Y indexes the jump operand within the inactive scene page.
.macro playerRasterPatchJump offsets
        ldy     offsets,x
        lda     KernelPointers__destination
        sta     (KernelPointers__source),y
        iny
        lda     KernelPointers__destination+1
        sta     (KernelPointers__source),y
.endmacro

.segment "RODATA"

PlayerRasterDriver__ROW_STAGING_CAPACITY:
        .byte   RasterEngine__PLAYER_TOP_WRITES
        .res    RasterEngine__ROW_COUNT-1, RasterEngine__PLAYER_DLI_WRITES
PlayerRasterDriver__ROW_ENCODE_LOAD_OPCODES:
        .byte   PlayerRasterDriver__LDA_IMMEDIATE, PlayerRasterDriver__LDX_IMMEDIATE
        .byte   PlayerRasterDriver__LDY_IMMEDIATE
PlayerRasterDriver__ROW_ENCODE_STORE_OPCODES:
        .byte   PlayerRasterDriver__STA_ABSOLUTE, PlayerRasterDriver__STX_ABSOLUTE
        .byte   PlayerRasterDriver__STY_ABSOLUTE

.segment "CODE"

; FrameDriver has reserved the inactive banks. A sealed Playfield can commit
; during staging, but cannot change the shown raster or touch this cursor.
.export PlayerRasterDriver__stage
.proc PlayerRasterDriver__stage
        jsr     PlayerRasterDriver__prepare
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        bne     :+
        rts
:
        ; A matching board pair needs no general flow plan. Both paths
        ; consume the same submitted blend flags.
        jsr     raster_reuse_board_program
        bcc     :+
        rts
:
        jsr     PlayerRasterDriver__prepareFlow
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        bne     :+
        rts
:
        ldx     #0
        stx     PlayerRasterDriver__playerPart
stage_row:
        cpx     #RasterEngine__ROW_COUNT
        jcs     ::frame_fail
        jsr     PlayerRasterDriver__producePlayerRow
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        bne     :+
        rts
:
        ldx     PlayerRasterDriver__playerPart
        lda     PlayerRasterDriver__ROW_STAGING_CAPACITY,x
        cmp     PlayerRasterDriver__playerCount
        jcc     ::frame_fail
        rasterLoadInactiveCount
        sta     PlayerRasterDriver__rowOwnCount
        jsr     PlayerRasterDriver__prepareRowWindows
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        bne     :+
        rts
:
        jsr     PlayerRasterDriver__admit
        cmp     #0
        jeq     ::frame_fail
        ; Count * ROW_WRITE_BYTES (5), retaining the fixed shift/add sequence.
        lda     PlayerRasterDriver__playerCount
        asl     a
        asl     a
        clc
        adc     PlayerRasterDriver__playerCount
        ldx     PlayerRasterDriver__playerPart
        beq     row_staging_length
        cmp     #0
        beq     row_staging_length
        clc
        adc     #RasterEngine__ROW_STORE_BYTES
row_staging_length:
        sta     row_length
        ; The inactive scene page also anchors the player tail offsets.
        lda     #0
        sta     KernelPointers__source
        lda     FrameDriver__shownRaster
        beq     bank1
        lda     #>raster_bank_0
        bne     selected
bank1:
        lda     #>raster_bank_1
selected:
        sta     KernelPointers__source+1
        ; Subtract the length with borrow. An empty row enters at its tail.
        lda     RasterEngine__PLAYER_TAIL_LOW,x
        sec
        sbc     row_length
        sta     KernelPointers__destination
        lda     RasterEngine__PLAYER_TAIL_HIGH,x
        sbc     #0
        clc
        adc     KernelPointers__source+1
        sta     KernelPointers__destination+1

        lda     PlayerRasterDriver__playerCount
        bne     :+
        jmp     row_staging_entry
:
        ldx     #0
        ldy     #0
        lda     PlayerRasterDriver__playerPart
        bne     row_encode_dli
        jmp     row_encode_tail
row_encode_dli:
        lda     PlayerRasterDriver__playerCount
        cmp     #RasterEngine__ROW_PREFETCH_WRITES
        bcc     :+
        lda     #RasterEngine__ROW_PREFETCH_WRITES
:
        sta     row_length
row_encode_load:
        lda     PlayerRasterDriver__ROW_ENCODE_LOAD_OPCODES,x
        sta     (KernelPointers__destination),y
        iny
        lda     plan_values, x
        sta     (KernelPointers__destination),y
        iny
        inx
        cpx     row_length
        bne     row_encode_load
        lda     PlayerRasterDriver__rowOwnCount
        bne     row_encode_skip
        lda     #PlayerRasterDriver__STA_ABSOLUTE
        sta     (KernelPointers__destination),y
        iny
        lda     #<HW_ANTIC_WSYNC
        sta     (KernelPointers__destination),y
        iny
        lda     #>HW_ANTIC_WSYNC
        sta     (KernelPointers__destination),y
        iny
        jmp     row_encode_stores
row_encode_skip:
        lda     #OPCODE_JMP_ABSOLUTE
        sta     (KernelPointers__destination),y
        iny
        tya
        clc
        adc     #JMP_OPERAND_BYTES
        adc     KernelPointers__destination
        sta     (KernelPointers__destination),y
        iny
        lda     KernelPointers__destination+1
        adc     #0
        sta     (KernelPointers__destination),y
        iny
row_encode_stores:
        ldx     #0
row_encode_store:
        lda     PlayerRasterDriver__ROW_ENCODE_STORE_OPCODES,x
        sta     (KernelPointers__destination),y
        iny
        lda     plan_registers, x
        sta     (KernelPointers__destination),y
        iny
        lda     #>HW_GTIA_COLPF3
        sta     (KernelPointers__destination),y
        iny
        inx
        cpx     row_length
        bne     row_encode_store
        cpx     PlayerRasterDriver__playerCount
        beq     row_staging_entry
row_encode_tail:
        lda     PlayerRasterDriver__ROW_ENCODE_LOAD_OPCODES
        sta     (KernelPointers__destination),y
        iny
        lda     plan_values, x
        sta     (KernelPointers__destination),y
        iny
        lda     PlayerRasterDriver__ROW_ENCODE_STORE_OPCODES
        sta     (KernelPointers__destination),y
        iny
        lda     plan_registers, x
        sta     (KernelPointers__destination),y
        iny
        lda     #>HW_GTIA_COLPF3
        sta     (KernelPointers__destination),y
        iny
        inx
        cpx     PlayerRasterDriver__playerCount
        bne     row_encode_tail
row_staging_entry:
        ldx     PlayerRasterDriver__playerPart
        playerRasterPatchJump RasterEngine__TAIL_OPERAND
        lda     PlayerRasterDriver__rowOwnCount
        bne     row_staging_done
        playerRasterPatchJump RasterEngine__ENTRY_OPERAND
row_staging_done:
        inc     PlayerRasterDriver__playerPart
        ldx     PlayerRasterDriver__playerPart
        cpx     PlayerGraphicsDriver__bandCount
        jcc     stage_row
        rts
.endproc

; Check the three write counts required to reuse the board player program.
.macro playerRasterCheckBoardCounts counts, failed
        lda     counts
        cmp     #RasterEngine__TOP_ROW_WRITES
        bne     failed
        lda     counts+BOARD_MIDDLE_BAND
        cmp     #RasterEngine__PLAYFIELD_ROW_WRITES
        bne     failed
        lda     counts+BOARD_LOWER_BAND
        cmp     #RasterEngine__LOWER_ROW_WRITES
        bne     failed
.endmacro

BOARD_TOP = raster_player_slots_0_0
BOARD_STRIDE = RasterEngine__ROW_WRITE_BYTES
BOARD_VALUE = BOARD_TOP+RasterEngine__ROW_VALUE_OFFSET
BOARD_REGISTER = BOARD_TOP+RasterEngine__ROW_REGISTER_OFFSET
; P2/P3 are omitted from the tail-aligned top when retained.
BOARD_PAIR_OFFSET = 2*PMG_RETAINED_COUNT*BOARD_STRIDE
.assert BOARD_TOP+BOARD_PAIR_OFFSET+(TOP_CONTROL_WRITES+2*BOARD_PAIR_PLAYERS)*BOARD_STRIDE = raster_player_tail_0_0, lderror, "Board pair layout"
.assert PlayerRasterDriver__WINDOW_COLOR_FIRST .mod 2 = 0, error, "Pair colors must differ only in bit zero"

; Both callers require two submitted planes. Check their common layout before
; touching the inactive program. On success C is set, destination points at
; the scene page and A holds the low byte of the top entry.
.proc raster_select_board_pair
        lda     PlayerGraphicsDriver__bandCount
        cmp     #BOARD_RASTER_ROWS
        bne     miss
        lda     PlayerGraphicsDriver__objectX
        cmp     PlayerGraphicsDriver__objectX+1
        bne     miss
        lda     PlayerGraphicsDriver__objectPlayer
        ora     PlayerGraphicsDriver__submittedBlend+BOARD_LOWER_BAND
        bne     miss
        lda     PlayerGraphicsDriver__objectPlayer+1
        cmp     #1
        bne     miss
        lda     PlayerGraphicsDriver__submittedBlend+BOARD_MIDDLE_BAND
        beq     miss
        lda     FrameDriver__shownRaster
        beq     bank1
        playerRasterCheckBoardCounts RasterEngine__ownCounts0, miss
        lda     #>raster_bank_0
        bne     selected
miss:
        clc
        rts
bank1:
        playerRasterCheckBoardCounts RasterEngine__ownCounts1, miss
        lda     #>raster_bank_1
selected:
        sta     KernelPointers__destination+1
        ldy     #0
        sty     KernelPointers__destination
        ldy     #<(raster_own_tail_0_0+2)
        cmp     (KernelPointers__destination),y
        bne     miss
        dey
        lda     (KernelPointers__destination),y
        rts
.endproc

; A lit board can reuse an already encoded Player program in the inactive
; bank. Carry set means complete. On any mismatch leave the bank untouched
; and let the general planner rebuild it, including normal failure handling.
.proc raster_reuse_board_program
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING_PLAYER
        bne     rebuild
        lda     SceneLoader__displayDark
        bne     rebuild
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__BOARD
        bne     rebuild
        lda     PlayerGraphicsDriver__objectCount
        cmp     #BOARD_PAIR_PLAYERS
        bne     rebuild
        ; Both planes must finish before the lower DLI.
        ldx     #BOARD_PAIR_PLAYERS-1
plane:
        lda     PlayerRasterDriver__planeDrawn,x
        beq     rebuild
        lda     PlayerGraphicsDriver__objectFirstBand,x
        cmp     #BOARD_MIDDLE_BAND
        bne     rebuild
        lda     PlayerGraphicsDriver__objectEndBand,x
        cmp     #BOARD_LOWER_BAND
        bne     rebuild
        lda     PlayerRasterDriver__planeLastDrawn,x
        cmp     PlayerRasterDriver__ROW_BASE+GraphicsDriver__Scene__BOARD*RasterEngine__ROW_COUNT+BOARD_LOWER_BAND
        bcs     rebuild
        dex
        bpl     plane

        jsr     raster_select_board_pair
        bcc     rebuild
        ldy     player_dynamic_limit
        cpy     #PMG_RETAINED_FIRST
        beq     retained
        cpy     #PlayerGraphicsDriver__PLAYER_COUNT
        bne     rebuild
        cmp     #<BOARD_TOP
        beq     check_scene
rebuild:
        clc
        rts
retained:
        cmp     #<(BOARD_TOP+BOARD_PAIR_OFFSET)
        bne     rebuild
check_scene:
        ; Only PF3 fits the fifth scene slot. Check the actual target.
        ldy     #<(raster_own_tail_0_1-ROW_ADDRESS_LOW_BACK)
        lda     (KernelPointers__destination),y
        cmp     #<HW_GTIA_COLPF3
        bne     rebuild
        iny
        lda     (KernelPointers__destination),y
        cmp     #>HW_GTIA_COLPF3
        bne     rebuild

        ; The encoder alone writes the empty middle and prefetched bottom rows.
bottom  = raster_player_tail_0_2-RasterEngine__ROW_WRITE_BYTES-RasterEngine__ROW_STORE_BYTES
        .assert >raster_own_tail_0_2 = >raster_bank_0, lderror, "board entries must share first page"
        .assert >BOARD_TOP = >raster_bank_0, lderror, "board top must start on first page"
        .assert >(BOARD_TOP+RasterEngine__PLAYER_TOP_BYTES-1) = >BOARD_TOP, lderror, "board top crosses page"
        .assert >raster_player_tail_0_1 = (>BOARD_TOP)+1, lderror, "board middle tail moved"
        .assert >bottom = (>BOARD_TOP)+1, lderror, "board bottom moved"
        .assert >(raster_player_tail_0_2-1) = >bottom, lderror, "board bottom crosses page"
        ldx     KernelPointers__destination+1
        inx
        ldy     #<(raster_own_tail_0_1+1)
        lda     (KernelPointers__destination),y
        cmp     #<raster_player_tail_0_1
        bne     miss
        iny
        txa
        cmp     (KernelPointers__destination),y
        bne     miss
        ldy     #<(raster_own_tail_0_2+1)
        lda     (KernelPointers__destination),y
        cmp     #<bottom
        bne     miss
        iny
        txa
        cmp     (KernelPointers__destination),y
        bne     miss

        stx     KernelPointers__destination+1
        ldy     #<(bottom+RasterEngine__ROW_VALUE_OFFSET)
        lda     (KernelPointers__destination),y
        cmp     #PlayerRasterDriver__FLOW_PRIOR_OVER
        bne     miss
        ldy     #<(raster_player_tail_0_2-ROW_ADDRESS_LOW_BACK)
        lda     (KernelPointers__destination),y
        cmp     #PlayerRasterDriver__WINDOW_PRIOR
        bne     miss
        dec     KernelPointers__destination+1
        ; Only the full top must explicitly disable P2/P3.
        lda     player_dynamic_limit
        cmp     #PMG_RETAINED_FIRST
        bne     check_unused
        lda     #BOARD_PAIR_OFFSET
        sta     KernelPointers__destination
        bne     check_prior
check_unused:
        ldy     #<(BOARD_REGISTER+FIRST_RETAINED_WRITE*BOARD_STRIDE)
        lda     (KernelPointers__destination),y
        cmp     #PMG_RETAINED_FIRST
        bne     miss
        ldy     #<(BOARD_REGISTER+(FIRST_RETAINED_WRITE+2)*BOARD_STRIDE)
        lda     (KernelPointers__destination),y
        cmp     #PMG_RETAINED_FIRST+1
        bne     miss
        .repeat 2*::PMG_RETAINED_COUNT, slot
        ldy     #<(BOARD_VALUE+(::FIRST_RETAINED_WRITE+slot)*BOARD_STRIDE)
        lda     (KernelPointers__destination),y
        bne     miss
        .endrepeat
check_prior:
        ldy     #<BOARD_REGISTER
        lda     (KernelPointers__destination),y
        cmp     #PlayerRasterDriver__WINDOW_PRIOR
        bne     miss
        ldy     #<BOARD_VALUE
        lda     (KernelPointers__destination),y
        cmp     #(PlayerRasterDriver__FLOW_PRIOR_OVER | PlayerRasterDriver__WINDOW_BLEND)
        beq     patch
miss:
        clc
        rts
patch:
        ; Equal X leaves only the first opaque line as ordering key.
        ; Preserve submission order on ties, with color following HPOS.
        ldx     #0
        lda     PlayerRasterDriver__planeFirstDrawn+1
        cmp     PlayerRasterDriver__planeFirstDrawn
        bcs     :+
        inx
:
        ; Reordering changes the targets as well as the color values.
        txa
        ldy     #<(BOARD_REGISTER+BOARD_STRIDE)
        sta     (KernelPointers__destination),y
        clc
        adc     #PlayerRasterDriver__WINDOW_COLOR_FIRST
        ldy     #<(BOARD_REGISTER+2*BOARD_STRIDE)
        sta     (KernelPointers__destination),y
        eor     #1
        ldy     #<(BOARD_REGISTER+4*BOARD_STRIDE)
        sta     (KernelPointers__destination),y
        txa
        eor     #1
        ldy     #<(BOARD_REGISTER+3*BOARD_STRIDE)
        sta     (KernelPointers__destination),y
        jmp     raster_patch_pair_values
.endproc

; The matched spans use the existing order. Only the Player path changes
; the inactive raster. A mismatch returns carry clear without writing it.
; Clobbers A/X/Y and destination. Preserve R0..R3 and R8 for pixel staging.
.proc PlayerRasterDriver__patchPair
        jsr     raster_select_board_pair
        bcc     miss
        cmp     #<(BOARD_TOP+BOARD_PAIR_OFFSET)
        bne     miss
        lda     #BOARD_PAIR_OFFSET
        sta     KernelPointers__destination
        ldy     #<BOARD_VALUE
        lda     (KernelPointers__destination),y
        cmp     #(PlayerRasterDriver__FLOW_PRIOR_OVER | PlayerRasterDriver__WINDOW_BLEND)
        bne     miss
        ldy     #<(BOARD_REGISTER+BOARD_STRIDE)
        lda     (KernelPointers__destination),y
        cmp     #BOARD_PAIR_PLAYERS
        bcc     patch
miss:
        clc
        rts
patch:
        tax
        ; Fall through to the common operand writes and charge.
.endproc

; X selects the first player. The common X coordinate is already validated.
.proc raster_patch_pair_values
        lda     PlayerGraphicsDriver__objectX
        ldy     #<(BOARD_VALUE+BOARD_STRIDE)
        sta     (KernelPointers__destination),y
        ldy     #<(BOARD_VALUE+3*BOARD_STRIDE)
        sta     (KernelPointers__destination),y
        lda     PlayerGraphicsDriver__objectColor,x
        ldy     #<(BOARD_VALUE+2*BOARD_STRIDE)
        sta     (KernelPointers__destination),y
        txa
        eor     #1
        tax
        lda     PlayerGraphicsDriver__objectColor,x
        ldy     #<(BOARD_VALUE+4*BOARD_STRIDE)
        sta     (KernelPointers__destination),y
        lda     player_dynamic_limit
        asl
        tax
        clc
        lda     FrameDriver__cost__lo
        adc     PlayerRasterDriver__ROW_TOP_COST+TOP_CONTROL_WRITES,x
        sta     FrameDriver__cost__lo
        bcc     :+
        inc     FrameDriver__cost__hi
:
        sec
        rts
.endproc
