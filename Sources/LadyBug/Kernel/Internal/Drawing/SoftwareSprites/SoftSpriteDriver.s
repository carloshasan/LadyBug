;
; SoftSpriteDriver.s
; LadyBug
;
; Draws software sprites into the inactive glyph bank.
;
; Ownership: pixel shifts, cell claims, glyph merging and staged writes.
; Dependencies: scene tiles, sprite records, shifted pixels and foreground scratch.
;

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
; Composition owns both glyph pointers until the last restore. The shifted
; pixel reader uses R8/R9 independently and preserves the column geometry.
soft_source      = KernelPointers__source
soft_destination = KernelPointers__destination
soft_top_cell    = KernelRegisters__R0
soft_down        = KernelRegisters__R2
soft_offset      = KernelRegisters__R3
soft_owners      = KernelRegisters__R4
soft_cell        = KernelRegisters__R6
shift_pointer    = KernelRegisters__R8
soft_code        = KernelRegisters__R10
soft_columns     = KernelRegisters__R11
soft_index       = KernelRegisters__R12
soft_top_code    = KernelRegisters__R13  ; two consecutive glyphs per column
shift_end        = KernelRegisters__R14
shift_row        = KernelRegisters__R15

; R12 holds the slot until drawing finishes, then the old list's byte length.
; Overlay planning has released the drawing workspace. Only this call reads the saved cells.
soft_old_cells   = KernelScratch__drawing
.assert .sizeof(SoftSpriteState::cells) <= KERNEL_DRAWING_WORKSPACE_BYTES, error, "Old sprite cells exceed workspace"

; Both sprite viewports fit the two pages read by tileLoadSpriteMapCode.
.assert TITLE_MAP_ROWS <= SOFT_SPRITE_MAP_ROWS, error, "Title exceeds sprite owner span"
.assert SOFT_SPRITE_MAP_ROWS*TILE_ROW_COLUMNS <= 512, error, "Sprite map exceeds two pages"

; Y supplies the low cell byte. The indexed access handles page crossings.
; A supplies the high cell byte, leaving X free for the cell list.

; Set the owner pointer's high byte from the high cell byte in A.
.macro softSetOwnerPage
        clc
        adc     #>(SoftSpriteDriver__state+SoftSpriteState::owners)
        sta     soft_owners+1
.endmacro

; Preserve background pixels only where the packed sprite is transparent.
.macro softBlendRow background
        lda     (shift_pointer),y
        tax
        lda     TileDriver__BACKGROUND_MASK,x
        and     (background),y
        ora     (shift_pointer),y
        sta     (soft_destination),y
.endmacro

.segment "CODE"

; Compose submitted slots into the inactive glyph bank and record changed cells.
.export SoftSpriteDriver__compose
.proc SoftSpriteDriver__compose
        lda     SoftSpriteDriver__state+SoftSpriteState::charset
        ora     SoftSpriteDriver__state+SoftSpriteState::charset+1
        bne     :+
        rts
:
        ; Submission and cell ownership both assume a full-width band.
        lda     TileDriver__state+TileState::map_columns
        cmp     #TILE_ROW_COLUMNS
        jne     frame_fail
        lda     SoftSpriteDriver__state+SoftSpriteState::bank
        eor     #1
        ; Validation is complete. Only this compositor reads the glyph bank.
        sta     SoftSpriteDriver__state+SoftSpriteState::bank
        lda     SoftSpriteDriver__state+SoftSpriteState::count
        ; Cell entries are words; X walks their byte offsets directly.
        asl
        tax
        lda     #<(SoftSpriteDriver__state+SoftSpriteState::owners)
        sta     soft_owners
        txa
        beq     soft_old_done
        dex
        dex
soft_clear_old:
        lda     SoftSpriteDriver__state+SoftSpriteState::cells, x
        sta     soft_old_cells, x
        tay
        lda     SoftSpriteDriver__state+SoftSpriteState::cells+1, x
        sta     soft_old_cells+1, x
        softSetOwnerPage
        lda     #0
        sta     (soft_owners),y
        dex
        dex
        bpl     soft_clear_old
soft_old_done:
        ; FrameDriver opened an empty cell queue. Only this compositor appends cells.
        ldx     #0
soft_slots:
        stx     soft_index
        lda     SoftSpriteDriver__SLOT_MASKS,x
        and     SoftSpriteDriver__state+SoftSpriteState::active
        beq     soft_next_slot
        lda     SoftSpriteDriver__state+SoftSpriteState::y_positions, x
        and     #(TileDriver__GLYPH_BYTES-1)
        sta     soft_offset
        lda     SoftSpriteDriver__state+SoftSpriteState::y_positions, x
        lsr
        lsr
        lsr
        tay
        lda     SoftSpriteDriver__state+SoftSpriteState::x_positions, x
        lsr
        lsr
        clc
        adc     TileDriver__ROW_OFFSET_LOW,y
        sta     soft_top_cell
        lda     TileDriver__ROW_OFFSET_HIGH,y
        adc     #0
        sta     soft_top_cell+1
        ; The bank bit and four slots keep both shifts below 256.
        lda     SoftSpriteDriver__state+SoftSpriteState::bank
        asl
        asl
        adc     soft_index
        ; Reserve six glyphs per slot even when the third column is empty.
        asl
        sta     soft_top_code
        asl
        adc     soft_top_code
        adc     SoftSpriteDriver__state+SoftSpriteState::first
        sta     soft_top_code
        jsr     soft_draw_slot
soft_next_slot:
        ldx     soft_index
        inx
        cpx     #SoftSpriteDriver__SLOT_COUNT
        bne     soft_slots
        ; Before restoration each store corresponds to exactly one new owner.
        ; Save the previous list's byte length before replacing its count.
        lda     SoftSpriteDriver__state+SoftSpriteState::count
        asl
        sta     soft_index
        lda     FrameDriver__stores
        sta     SoftSpriteDriver__state+SoftSpriteState::count
        ldx     #0
        cpx     soft_index
        beq     soft_complete
soft_restores:
        ldy     soft_old_cells, x
        lda     soft_old_cells+1, x
        sta     soft_cell+1
        softSetOwnerPage
        lda     (soft_owners),y
        bne     soft_no_restore
        sty     soft_cell
        lda     soft_cell+1
        tileLoadSpriteMapCode
        frameAppendCell TileDriver__state+TileState::map_address, soft_cell
soft_no_restore:
        inx
        inx
        cpx     soft_index
        bne     soft_restores
soft_complete:
        rts
.endproc

; X selects the slot. Draw at most two cell segments per column.
; Bias pointers so the same Y indexes both source and destination in either cell.
.proc soft_draw_slot
        lda     SoftSpriteDriver__selectedPixelLow,x
        sec
        sbc     soft_offset
        sta     shift_pointer
        lda     SoftSpriteDriver__selectedPixelHigh,x
        sbc     #0
        sta     shift_pointer+1
        ; Only a horizontal shift can spill eight pixels into a third column.
        lda     SoftSpriteDriver__state+SoftSpriteState::x_positions,x
        and     #(SHIFT_ALIGNMENTS-1)
        cmp     #1
        lda     #SOFT_SPRITE_WIDTH_COLUMNS
        adc     #0
        sta     soft_columns
shift_next_column:
        lda     #0
        sta     soft_down
        lda     #SHIFT_ROWS
        sta     shift_end
        ldy     soft_offset
shift_until_opaque:
        lda     (shift_pointer),y
        bne     shift_claim
        iny
        cpy     shift_end
        bne     shift_until_opaque
        beq     shift_segment_done
shift_claim:
        sty     shift_row
        jsr     soft_claim_cell
        bcs     shift_segment_done
        lda     soft_down
        beq     shift_first_byte
        sec
        lda     soft_destination
        sbc     #SHIFT_ROWS
        sta     soft_destination
        bcs     shift_first_byte
        dec     soft_destination+1
shift_first_byte:
        ldy     shift_row
shift_next_byte:
        softBlendRow soft_destination
        iny
        cpy     shift_end
        bne     shift_next_byte
shift_segment_done:
        lda     soft_down
        bne     shift_column_done
        lda     soft_offset
        beq     shift_column_done
        clc
        adc     #SHIFT_ROWS
        sta     shift_end
        inc     soft_down
        jmp     shift_until_opaque
shift_column_done:
        dec     soft_columns
        beq     shift_drawn
        inc     soft_top_code
        inc     soft_top_code
        inc     soft_top_cell
        bne     :+
        inc     soft_top_cell+1
:
        clc
        lda     shift_pointer
        adc     #SHIFT_ROWS
        sta     shift_pointer
        bcc     :+
        inc     shift_pointer+1
:
        jmp     shift_next_column
shift_drawn:
        rts
.endproc

; Claim the cell on the first opaque byte in a column segment.
; Carry set means the first claim already merged the entire clipped segment.
; Otherwise soft_destination addresses the glyph for the caller to blend.
.proc soft_claim_cell
        lda     soft_down
        beq     :+
        lda     #TILE_ROW_COLUMNS
:
        clc
        adc     soft_top_cell
        tay
        lda     soft_top_cell+1
        adc     #0
        sta     soft_cell+1
        softSetOwnerPage
        lda     (soft_owners),y
        beq     :+
        sta     soft_code
        tileWorkingGlyphAddress soft_code, soft_destination
        clc
        rts
:
        sty     soft_cell
        ; The owner page fits in a byte, so the page addition left carry clear.
        lda     soft_top_code
        adc     soft_down
        sta     (soft_owners),y
        sta     soft_code
        tileWorkingGlyphAddress soft_code, soft_destination
        lda     FrameDriver__stores
        asl
        tax
        tya
        sta     SoftSpriteDriver__state+SoftSpriteState::cells, x
        lda     soft_cell+1
        sta     SoftSpriteDriver__state+SoftSpriteState::cells+1, x
        ; Y still holds the low cell byte, A the high byte.
        tileLoadSpriteMapCode
        cmp     #TILE_PF3_FLAG
        and     #TILE_GLYPH_MASK
        tax
        ; Later sprites share this cell's glyph. Queue it once, preserving PF3.
        lda     soft_code
        bcc     :+
        ora     #TILE_PF3_FLAG
:
        frameAppendCell TileDriver__state+TileState::map_address, soft_cell
        ; Copy the clipped sprite segment once, then let the tile owner
        ; restore any visible background pixels on its sparse rows.
        tileSelectSpriteBackground soft_source, sparse, resolved, background
sparse:
        ldy     soft_offset
        bne     clipped
        ldy     #SHIFT_ROWS-1
        .repeat ::SHIFT_ROWS
        lda     (shift_pointer), y
        sta     (soft_destination), y
        dey
        .endrepeat
        jmp     ink
clipped:
        lda     soft_down
        bne     lower
        ldy     #SHIFT_ROWS-1
upper_copy:
        lda     (shift_pointer), y
        sta     (soft_destination), y
        dey
        cpy     soft_offset
        bcs     upper_copy
        lda     #0
upper_clear:
        sta     (soft_destination), y
        dey
        bpl     upper_clear
        bmi     ink
lower:
        ldy     #SHIFT_ROWS-1
        lda     #0
lower_clear:
        sta     (soft_destination), y
        dey
        cpy     soft_offset
        bcs     lower_clear
        ; The loop ends with Y below the offset and carry clear.
        lda     shift_pointer
        adc     #SHIFT_ROWS
        sta     soft_source
        lda     shift_pointer+1
        adc     #0
        sta     soft_source+1
lower_copy:
        lda     (soft_source), y
        sta     (soft_destination), y
        dey
        bpl     lower_copy
ink:
        tileMergeSparseRows soft_destination, soft_source
        ; Signal a complete segment. The next segment starts at row eight.
        ldy     #SHIFT_ROWS
        sec
        rts
background:
        ; The cell queue now owns the foreground code. Reuse its register for the background.
        stx     soft_code
        tileBackgroundAddress soft_code, soft_source
resolved:
        lda     soft_offset
        beq     soft_aligned
        ldy     #TileDriver__GLYPH_BYTES-1
        ; Fixed eight-byte glyph, same descending stores, no per-image expansion.
.repeat ::TileDriver__GLYPH_BYTES-1
        lda     (soft_source), y
        sta     (soft_destination), y
        dey
.endrepeat
        lda     (soft_source), y
        sta     (soft_destination), y
        clc
        rts
soft_aligned:
        ; First claim covers the entire glyph. Merge directly from its base.
        ldy     #TileDriver__GLYPH_BYTES-1
.repeat ::TileDriver__GLYPH_BYTES, row
        softBlendRow soft_source
.if row < ::TileDriver__GLYPH_BYTES-1
        dey
.endif
.endrepeat
        sec
        rts
.endproc

; Board reloads retain the pose directory. Only the active cell count is live.
.proc SoftSpriteDriver__resetScene
        ; Two overlapping page stores clear everything before the cell list.
        .assert SoftSpriteState::cells >= 256 .and SoftSpriteState::cells <= 512, error, "Sprite reset span"
        lda     #0
        tax
clear:  sta     SoftSpriteDriver__state,x
        sta     SoftSpriteDriver__state+SoftSpriteState::cells-256, x
        inx
        bne     clear
        sta     SoftSpriteDriver__state+SoftSpriteState::count
        ; Disabled scenes have no valid sprite Y. A is still zero after the clear.
        tay
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__BOARD
        beq     board
        stx     SoftSpriteDriver__cacheState
        cmp     #GraphicsDriver__Scene__TITLE
        bne     done
        ldy     #(TITLE_MAP_ROWS-1)*TileDriver__GLYPH_BYTES+1
        bne     enable
board:  ldy     #(SOFT_SPRITE_MAP_ROWS-1)*TileDriver__GLYPH_BYTES+1
        lda     SoftSpriteDriver__cacheState
        bne     enable
        inc     SoftSpriteDriver__cacheState
enable: lda     #>GraphicsDriver__workingCharset
        sta     SoftSpriteDriver__state+SoftSpriteState::charset+1
        lda     #SOFT_SPRITE_FIRST_GLYPH
        sta     SoftSpriteDriver__state+SoftSpriteState::first
done:   sty     SoftSpriteDriver__yLimit
        rts
.endproc
