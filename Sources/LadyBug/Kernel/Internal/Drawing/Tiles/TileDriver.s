;
; TileDriver.s
; LadyBug
;
; Updates tile cells and composes their glyphs.
;
; Ownership: glyph pool, tile map, cell lookup, composition and deferred release.
; Dependencies: scene tile layout, transfer queue and shared foreground scratch.
;

.assert HeaderTileSet__TILE_BYTES = TileDriver__GLYPH_BYTES, error, "Header tile stride"

.include "KernelLayouts.inc"

; Emit the free-glyph pool with descending codes allocated from the end.
.macro tilePool capacity
        .byte capacity
        .repeat capacity, index
            .byte TILE_POOL_FIRST_GLYPH+(capacity)-1-index
        .endrepeat
        .res TILE_GLYPH_CAPACITY-(capacity), 0
        .byte capacity
.endmacro

; Initialize the working charset and its free glyphs during dark scene entry. Clobbers A and X.
.macro tileInitializeGlyphPool firstGlyph, capacity
        .local nextGlyph
        lda     #<GraphicsDriver__workingCharset
        sta     TileDriver__state+TileState::charset
        lda     #>GraphicsDriver__workingCharset
        sta     TileDriver__state+TileState::charset+1
        lda     #firstGlyph
        sta     TileDriver__state+TileState::pool_first
        ldx     #0
nextGlyph:
        sta     TileDriver__state+TileState::free,x
        clc
        adc     #1
        inx
        cpx     #(capacity)
        bne     nextGlyph
        stx     TileDriver__state+TileState::pool_count
        stx     TileDriver__state+TileState::free_count
.endmacro

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
tile_patch_difference = KernelRegisters__R8
tile_patch_map        = KernelRegisters__R10
tile_map              = KernelRegisters__R0
tile_cell             = KernelRegisters__R2
tile_offset           = KernelRegisters__R6
tile_glyph            = KernelRegisters__R6
tile_art              = KernelRegisters__R8

; Drawing finishes before raster planning borrows the same sixteen bytes.

tile_slot  = TileDriver__slot
tile_owned = TileDriver__own
tile_mode  = TileDriver__mode
tile_pf3   = TileDriver__pf3
tile_index = TileDriver__index

; Set is zero for the release checks. Both masked modes use the shared blend loop.
TILE_MODE_SET     = 0
TILE_MODE_DECAL   = 1
TILE_MODE_COMPOSE = 2
TILE_MODE_REPLACE = 3

; Cover all character rows addressable by a byte-sized sprite Y coordinate.
TILE_ROW_COUNT = 256 / TileDriver__GLYPH_BYTES
TILE_NO_DECAL = $ff

; Add the linked tile-map base to the cell offset, allowing the result to reuse the offset.
.macro tileMapAddress offset, pointer
        clc
        lda     offset
        adc     #<(TileDriver__state+TileState::map)
        sta     pointer
        lda     offset+1
        adc     #>(TileDriver__state+TileState::map)
        sta     pointer+1
.endmacro

.segment "RODATA"
TileDriver__ROW_OFFSET_LOW:
        .repeat TILE_ROW_COUNT, row
                .byte <(row * TILE_ROW_COLUMNS)
        .endrepeat
TileDriver__ROW_OFFSET_HIGH:
        .repeat TILE_ROW_COUNT, row
                .byte >(row * TILE_ROW_COLUMNS)
        .endrepeat

; Submission: validate cell requests, update map shadows and defer releases.
.segment "CODE"

; Submit a tile with an optional band-zero decal. All operations
; share the scene guard. Validate the decal before reading its art.
.export TileDriver__draw
.proc TileDriver__draw
        lda     TileDriver__draw__decalHalf
        cmp     #TILE_NO_DECAL
        beq     TileDriver__set
        lda     #TILE_MODE_DECAL
        bne     tile_operation
.endproc

; Apply the prepared glyph to the cell and update its shadows.
.export TileDriver__compose
.proc TileDriver__compose
        lda     TileDriver__compose__column
        sta     TileDriver__draw__column
        lda     TileDriver__compose__row
        sta     TileDriver__draw__row
        lda     #0
        sta     TileDriver__draw__band
        lda     #TILE_MODE_COMPOSE
        bne     tile_operation
.endproc

; Assembly only. Apply glyphScratch ink/mask pairs to the original band-zero
; cell supplied in draw inputs. A is the color bit (0 or $80). Requires an
; independent slot per covered cell and a single write per cell in this frame.
.proc TileDriver__replaceGlyph
        sta     tile_pf3
        lda     #TILE_MODE_REPLACE
        bne     tile_operation
.endproc

; Assembly only. Set uses the draw arguments and ignores decalHalf.
.proc TileDriver__set
        lda     #TILE_MODE_SET
        ; Fall through to the shared tile operation.
.endproc

.proc tile_operation
        sta     tile_mode
        frameGuardSceneDrawing
        ; Enabled maps all use the same 40-column row table. Width zero disables a band.
        ldx     TileDriver__draw__band
        cpx     #.sizeof(TileState::map_columns)
        bcs     invalid_cell
        lda     TileDriver__state+TileState::map_columns,x
        cmp     #TILE_ROW_COLUMNS
        bne     invalid_cell
        lda     TileDriver__draw__column
        cmp     #TILE_ROW_COLUMNS
        bcs     invalid_cell
        ldy     TileDriver__draw__row
        cpy     #TILE_ROW_COUNT
        bcc     locate
invalid_cell:
        jmp     frame_fail
locate:
        ; CPY left carry clear for the low byte.
        adc     TileDriver__ROW_OFFSET_LOW,y
        sta     tile_cell
        lda     TileDriver__ROW_OFFSET_HIGH,y
        adc     #0
        sta     tile_cell+1
        txa
        asl
        tax
        ; Tile records use interleaved words; queue descriptors use split planes.
        lda     tile_cell+1
        cmp     TileDriver__state+TileState::map_length+1, x
        bcc     tile_length_valid
        bne     invalid_cell
        lda     tile_cell
        cmp     TileDriver__state+TileState::map_length, x
        bcs     invalid_cell
tile_length_valid:
        clc
        lda     tile_cell
        adc     TileDriver__state+TileState::map_offset, x
        sta     tile_offset
        lda     tile_cell+1
        adc     TileDriver__state+TileState::map_offset+1, x
        sta     tile_offset+1
        cmp     #>.sizeof(TileState::map)
        bcc     tile_map_valid
        bne     invalid_cell
        lda     tile_offset
        cmp     #<.sizeof(TileState::map)
        bcs     invalid_cell
tile_map_valid:
        tileMapAddress tile_offset, tile_map
        clc
        lda     tile_cell
        adc     TileDriver__state+TileState::map_address, x
        sta     transfer_destination
        lda     tile_cell+1
        adc     TileDriver__state+TileState::map_address+1, x
        sta     transfer_destination+1
        cmp     #>GraphicsDriver__screen
        bcc     invalid_cell
        cmp     #>GraphicsDriver__screen__END
        bcs     invalid_cell
        lda     #0
        sta     tile_owned
        cpx     #0
        bne     tile_compare
        ldy     #0
        lda     (tile_map),y
        and     #TILE_GLYPH_MASK
        sta     tile_slot
        sec
        sbc     TileDriver__state+TileState::pool_first
        bcc     tile_compare
        cmp     TileDriver__state+TileState::pool_count
        bcs     tile_compare
        lda     tile_mode
        bne     tile_pool_owned
        ; Set retains the slot for both a no-op and a PF3-only change.
        lda     TileDriver__draw__code
        and     #TILE_GLYPH_MASK
        cmp     tile_slot
        beq     tile_compare
        lda     TileDriver__state+TileState::released_count
        cmp     #.sizeof(TileState::released_code)
        jcs     frame_fail
tile_pool_owned:
        inc     tile_owned
tile_compare:
        lda     tile_mode
        bne     tile_compose
        ; A plain draw falls through to the store.
.endproc

.proc tile_store
        ldy     #0
        lda     TileDriver__draw__code
        cmp     (tile_map),y
        beq     done
        lda     SceneLoader__displayDark
        bne     tile_direct
        lda     #1
        jsr     FrameDriver__admitRun
        bcs     done
        lda     TileDriver__draw__code
        sta     FrameDriver__payload, x
        jmp     tile_keep
tile_direct:
        lda     TileDriver__draw__code
        sta     (transfer_destination),y
tile_keep:
        ldy     #0
        lda     TileDriver__draw__code
        sta     (tile_map),y
        lda     tile_mode
        bne     done
        lda     tile_owned
        beq     done
        lda     tile_slot
        ldx     TileDriver__state+TileState::released_count
        sta     TileDriver__state+TileState::released_code, x
        txa
        asl
        tax
        lda     tile_cell
        sta     TileDriver__state+TileState::released_cell, x
        lda     tile_cell+1
        sta     TileDriver__state+TileState::released_cell+1, x
        inc     TileDriver__state+TileState::released_count
done:
        rts
.endproc

; Composition: recover or allocate owned glyphs and merge their art.
.proc tile_compose
        lda     tile_mode
        cmp     #TILE_MODE_REPLACE
        bne     tile_read_art
        ; Replacement always starts from the supplied background, even when
        ; the cell already owns a glyph. No release or recovery is needed.
        lda     TileDriver__draw__code
        and     #TILE_GLYPH_MASK
        jsr     tile_charset_pointer
        lda     tile_owned
        jne     tile_blend
        jmp     tile_take_free
tile_read_art:
        cmp     #TILE_MODE_COMPOSE
        bne     tile_read_flag
        lda     TileDriver__compose__pf3
        jmp     tile_flag
tile_read_flag:
        lda     TileDriver__draw__band
        bne     invalid_decal
        ldx     TileDriver__draw__decalHalf
        cpx     #Decals__COUNT
        bcc     read_decal
invalid_decal:
        jmp     frame_fail
read_decal:
        lda     Decals__HALF_LOW,x
        sta     tile_art
        lda     Decals__HALF_HIGH,x
        sta     tile_art+1
        ldy     #Decals__PF3_OFFSET
        lda     (tile_art),y
tile_flag:
        beq     :+
        lda     #TILE_PF3_FLAG
:
        sta     tile_pf3
        lda     tile_mode
        cmp     #TILE_MODE_COMPOSE
        bne     tile_select_slot
        ; Generic overlays use the effective glyph, including queued changes.
        ldy     #0
        lda     (tile_map),y
        pha
        ldx     tile_owned
        beq     :+
        and     #TILE_PF3_FLAG
        ora     tile_pf3
        sta     tile_pf3
:
        pla
        and     #TILE_GLYPH_MASK
        jsr     tile_charset_pointer
        lda     tile_owned
        beq     tile_search_released
        jsr     tile_find_pending
        jcc     tile_blend
        jsr     tile_pending_pointer
        jmp     tile_blend
tile_select_slot:
        lda     tile_owned
        bne     tile_check_pending
tile_search_released:
        ; A cell can reclaim its own still-visible glyph, never another cell's.
        ldx     #0
tile_recover_search:
        cpx     TileDriver__state+TileState::released_count
        beq     tile_take_free
        txa
        asl
        tay
        lda     TileDriver__state+TileState::released_cell, y
        cmp     tile_cell
        bne     tile_recover_next
        lda     TileDriver__state+TileState::released_cell+1, y
        cmp     tile_cell+1
        beq     tile_recover
tile_recover_next:
        inx
        bne     tile_recover_search
tile_recover:
        lda     TileDriver__state+TileState::released_code, x
        sta     tile_slot
        inc     tile_owned
        dec     TileDriver__state+TileState::released_count
tile_recover_shift:
        cpx     TileDriver__state+TileState::released_count
        beq     tile_check_pending
        lda     TileDriver__state+TileState::released_code+1, x
        sta     TileDriver__state+TileState::released_code, x
        txa
        asl
        tay
        lda     TileDriver__state+TileState::released_cell+2, y
        sta     TileDriver__state+TileState::released_cell, y
        lda     TileDriver__state+TileState::released_cell+3, y
        sta     TileDriver__state+TileState::released_cell+1, y
        inx
        bne     tile_recover_shift
tile_check_pending:
        ; Decals and recovered cells blend against their supplied base.
        jsr     tile_find_pending
        jmp     tile_make_glyph
tile_take_free:
        ldx     TileDriver__state+TileState::free_count
        jeq     frame_fail
        dex
        stx     TileDriver__state+TileState::free_count
        lda     TileDriver__state+TileState::free, x
        sta     tile_slot
tile_make_glyph:
        lda     tile_mode
        cmp     #TILE_MODE_COMPOSE
        bcs     tile_blend
        ; Character zero on the board is blank. A newly allocated slot
        ; is safe to fill directly. Recovered glyphs still require staging.
        lda     TileDriver__draw__code
        ora     tile_owned
        bne     tile_blend_decal
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__BOARD
        bne     tile_blend_decal
        lda     tile_slot
        jsr     tile_charset_pointer
        ldy     #Decals__HEIGHT-1
tile_copy_decal:
        lda     (tile_art),y
        sta     (tile_glyph),y
        dey
        bpl     tile_copy_decal
        jmp     tile_point_cell
tile_blend_decal:
        ; A zero pixel preserves its background pair. Packed decals need no mask scratch.
        lda     TileDriver__draw__code
        and     #TILE_GLYPH_MASK
        jsr     tile_charset_pointer
        ldy     #Decals__HEIGHT-1
tile_decal_row:
        lda     (tile_art),y
        tax
        lda     TileDriver__BACKGROUND_MASK,x
        and     (tile_glyph),y
        ora     (tile_art),y
        sta     TileDriver__state+TileState::composed,y
        dey
        bpl     tile_decal_row
        jmp     tile_composed
tile_blend:
        ; Each row consumes one ink/mask pair from the shared workspace.
        ldx     #2*(TileDriver__GLYPH_BYTES-1)
        ldy     #TileDriver__GLYPH_BYTES-1
tile_art_row:
        lda     TileDriver__glyphScratch+1,x
        eor     #255
        and     (tile_glyph),y
        ora     TileDriver__glyphScratch,x
        sta     TileDriver__state+TileState::composed,y
        dex
        dex
        dey
        bpl     tile_art_row
tile_composed:
        lda     tile_owned
        jeq     tile_fresh_glyph
        lda     tile_mode
        cmp     #TILE_MODE_REPLACE
        beq     tile_compare_committed
        ; No pending entry means the committed glyph is already effective.
        ldx     tile_index
        cpx     TileDriver__state+TileState::recomposed_count
        beq     tile_compare_committed
        jsr     tile_pending_pointer
        jsr     tile_same_glyph
        beq     tile_point_cell
        ; Remove the changed entry in place. Keep later entries in queue order.
        clc
        lda     tile_glyph
        adc     #TileDriver__GLYPH_BYTES
        sta     tile_art
        lda     tile_glyph+1
        adc     #0
        sta     tile_art+1
        dec     TileDriver__state+TileState::recomposed_count
        ; X walks codes. Y advances continuously through both pixel spans.
        ; Each glyph ends on an eight-byte boundary, including when Y wraps.
        ldx     tile_index
        ldy     #0
tile_pending_shift:
        cpx     TileDriver__state+TileState::recomposed_count
        beq     tile_compare_committed
        lda     TileDriver__state+TileState::recomposed_code+1,x
        sta     TileDriver__state+TileState::recomposed_code,x
tile_shift_row:
        lda     (tile_art),y
        sta     (tile_glyph),y
        iny
        tya
        and     #(TileDriver__GLYPH_BYTES-1)
        bne     tile_shift_row
        cpy     #0
        bne     :+
        inc     tile_art+1
        inc     tile_glyph+1
:
        inx
        bne     tile_pending_shift
tile_compare_committed:
        lda     tile_slot
        jsr     tile_charset_pointer
        jsr     tile_same_glyph
        beq     tile_point_cell
        ldx     TileDriver__state+TileState::recomposed_count
        cpx     #.sizeof(TileState::recomposed_code)
        jcs     frame_fail
        lda     tile_slot
        sta     TileDriver__state+TileState::recomposed_code, x
        jsr     tile_pending_pointer
        inc     TileDriver__state+TileState::recomposed_count
        jsr     tile_write_composed
        jmp     tile_point_cell
tile_fresh_glyph:
        lda     tile_slot
        jsr     tile_charset_pointer
        jsr     tile_write_composed
tile_point_cell:
        lda     tile_slot
        ora     tile_pf3
        sta     TileDriver__draw__code
        jmp     tile_store
.endproc

; Scale the glyph index in A by eight, shifting into the caller-cleared high byte.
.macro tileGlyphOffset pointer
        .repeat 3
        asl
        rol     pointer+1
        .endrepeat
.endmacro

; A glyph number to the existing charset pointer; no multiplication routine.
.proc tile_charset_pointer
        ldx     #0
        stx     tile_glyph+1
        tileGlyphOffset tile_glyph
        clc
        adc     TileDriver__state+TileState::charset
        sta     tile_glyph
        lda     tile_glyph+1
        adc     TileDriver__state+TileState::charset+1
        sta     tile_glyph+1
        rts
.endproc

; Form the pending glyph pointer from the index in A and a cleared high byte.
.macro tilePendingGlyphAddress pointer
        tileGlyphOffset pointer
        clc
        adc     #<(TileDriver__state+TileState::recomposed_glyph)
        sta     pointer
        lda     pointer+1
        adc     #>(TileDriver__state+TileState::recomposed_glyph)
        sta     pointer+1
.endmacro

.proc tile_pending_pointer
        txa
        ldx     #0
        stx     tile_glyph+1
        tilePendingGlyphAddress tile_glyph
        rts
.endproc

; Find a pending glyph by code. Branch with X = index if found or count if missing. Clobbers A.
.macro tileFindPendingGlyph code, found, missing
        .local nextGlyph
        ldx     #0
nextGlyph:
        cpx     TileDriver__state+TileState::recomposed_count
        beq     missing
        lda     TileDriver__state+TileState::recomposed_code, x
        cmp     code
        beq     found
        inx
        bne     nextGlyph
.endmacro

; Form an aligned working-charset pointer from the glyph code in A and code.
.macro tileWorkingGlyphAddress code, pointer
        asl
        asl
        asl
        sta     pointer
        lda     code
        lsr
        lsr
        lsr
        lsr
        lsr
        ora     #>GraphicsDriver__workingCharset
        sta     pointer+1
.endmacro

; Sprite viewport only. Y is the low cell byte and Z must reflect the high
; byte (0 or 1). Return the full map code in A, preserving X and Y.
.macro tileLoadSpriteMapCode
        .local high_map, map_ready
        bne     high_map
        lda     TileDriver__state+TileState::map,y
        jmp     map_ready
high_map:
        lda     TileDriver__state+TileState::map+256,y
map_ready:
.endmacro

.assert TILE_POOL_FIRST_GLYPH >= 256 / TileDriver__GLYPH_BYTES, error, "Board charset page must be shared"

; The first Board charset page contains only shared glyphs. The first
; nine glyphs are sparse. For the others, rows 2 and 7 distinguish dense
; artwork. Reuse the resulting address for a full blend. X holds the glyph code without PF3.
.macro tileSelectSpriteBackground pointer, sparse, resolved, general
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__BOARD
        jne     general
        cpx     #9
        bcc     sparse
        cpx     #256 / TileDriver__GLYPH_BYTES
        jcs     general
        txa
        asl
        asl
        asl
        tay
        lda     GraphicsDriver__workingCharset+2,y
        ora     GraphicsDriver__workingCharset+7,y
        beq     sparse
        sty     pointer
        lda     #>GraphicsDriver__workingCharset
        sta     pointer+1
        jmp     resolved
.endmacro

; X is the shared tile code. Restore the top edge and the single pickup
; pixel only where the clipped sprite is transparent. Clobbers A/X/Y.
.macro tileMergeSparseRows destination, scratch
        .local pickup, dot, write_dot, done
        txa
        beq     done
        stx     scratch+1
        asl
        asl
        asl
        tax
        lda     GraphicsDriver__workingCharset, x
        beq     pickup
        sta     scratch
        ldy     #0
        lda     (destination), y
        tax
        lda     TileDriver__BACKGROUND_MASK, x
        and     scratch
        ora     (destination), y
        sta     (destination), y
pickup:
        ldx     scratch+1
        cpx     #3
        bcc     done
        cpx     #9
        bcs     done
        ldy     #5
        cpx     #6
        bcc     dot
        dey
        lda     (destination), y
        and     #$c0
        bne     done
        lda     (destination), y
        ora     #$80
        bne     write_dot
dot:
        lda     (destination), y
        and     #3
        bne     done
        lda     (destination), y
        ora     #2
write_dot:
        sta     (destination), y
done:
.endmacro

; Resolve a sprite cell's background before pending glyphs retire. Clobbers A/X/Y.
.macro tileBackgroundAddress code, pointer
        .local pending, committed, ready
        ; Scene setup pairs every sprite-enabled glyph pool with the working charset.
        lda     TileDriver__state+TileState::recomposed_count
        beq     committed
        ; Immutable maze art cannot occur in the pending pool.
        lda     code
        cmp     TileDriver__state+TileState::pool_first
        bcc     committed
        tileFindPendingGlyph code, pending, committed
pending:
        txa
        ldy     #0
        sty     pointer+1
        tilePendingGlyphAddress pointer
        jmp     ready
committed:
        lda     code
        tileWorkingGlyphAddress code, pointer
ready:
.endmacro

; Save the index across blending. Carry indicates a match.
.proc tile_find_pending
        tileFindPendingGlyph tile_slot, tile_find_found, tile_find_missing
tile_find_missing:
        stx     tile_index
        clc
        rts
tile_find_found:
        stx     tile_index
        sec
        rts
.endproc

.proc tile_same_glyph
        ldy     #0
tile_same_row:
        lda     (tile_glyph),y
        cmp     TileDriver__state+TileState::composed, y
        bne     tile_same_return
        iny
        cpy     #TileDriver__GLYPH_BYTES
        bne     tile_same_row
tile_same_return:
        rts
.endproc

.proc tile_write_composed
        ldy     #0
tile_write_row:
        lda     TileDriver__state+TileState::composed, y
        sta     (tile_glyph),y
        iny
        cpy     #TileDriver__GLYPH_BYTES
        bne     tile_write_row
        rts
.endproc

; FrameDriver.finishQueue owns the open queue. Build pending glyph transfers
; and release deferred cell-owned glyphs before sealing.
; C clear on success. Both admission and release overflow return C set with the frame blocked.
.proc TileDriver__build
        lda     #0
        sta     tile_index
tile_build_next:
        ldx     tile_index
        cpx     TileDriver__state+TileState::recomposed_count
        beq     tile_build_release
        lda     TileDriver__state+TileState::recomposed_code, x
        jsr     tile_charset_pointer
        lda     tile_glyph
        sta     transfer_destination
        lda     tile_glyph+1
        sta     transfer_destination+1
        ldx     tile_index
        jsr     tile_pending_pointer
        lda     SceneLoader__displayDark
        bne     tile_build_direct
        lda     #TileDriver__GLYPH_BYTES
        jsr     FrameDriver__admitRun
        jcs     frame_return
        ldy     #0
tile_build_payload:
        lda     (tile_glyph),y
        sta     FrameDriver__payload, x
        inx
        iny
        cpy     #TileDriver__GLYPH_BYTES
        bne     tile_build_payload
        beq     tile_build_advance
tile_build_direct:
        ldy     #0
tile_build_direct_row:
        lda     (tile_glyph),y
        sta     (transfer_destination),y
        iny
        cpy     #TileDriver__GLYPH_BYTES
        bne     tile_build_direct_row
tile_build_advance:
        inc     tile_index
        jmp     tile_build_next
tile_build_release:
        clc
        lda     TileDriver__state+TileState::free_count
        adc     TileDriver__state+TileState::released_count
        cmp     #.sizeof(TileState::free)+1
        jcs     frame_fail
        ldy     TileDriver__state+TileState::free_count
        ldx     #0
tile_build_free:
        cpx     TileDriver__state+TileState::released_count
        beq     tile_build_done
        lda     TileDriver__state+TileState::released_code, x
        sta     TileDriver__state+TileState::free, y
        iny
        inx
        bne     tile_build_free
tile_build_done:
        sty     TileDriver__state+TileState::free_count
        lda     #0
        sta     TileDriver__state+TileState::released_count
        clc
        rts
.endproc

.segment "RODATA"
; Keep the background only where the foreground two-bit pixel is zero.
TileDriver__BACKGROUND_MASK:
.repeat 256, bits
        .byte $ff ^ ((((bits >> 1) | bits) & TILE_PIXEL_LOW_BITS) * 3)
.endrepeat

.segment "CODE"

; Public assembly API: Mirror raw patch writes into overlapping map shadows; no glyph allocation.
; Immutable time-bar rows lie entirely inside or outside each board map.
; Read the admitted span at transfer_destination from the queue. Clobbers A/X/Y.
.export TileDriver__mirrorPatch
.proc TileDriver__mirrorPatch
        ldx     #0
tile_patch_map_band:
        sec
        lda     transfer_destination
        sbc     TileDriver__state+TileState::map_address, x
        sta     tile_patch_difference
        lda     transfer_destination+1
        sbc     TileDriver__state+TileState::map_address+1, x
        bcc     tile_patch_map_next
        sta     tile_patch_difference+1
        cmp     TileDriver__state+TileState::map_length+1, x
        bcc     tile_patch_map_found
        bne     tile_patch_map_next
        lda     tile_patch_difference
        cmp     TileDriver__state+TileState::map_length, x
        bcs     tile_patch_map_next
tile_patch_map_found:
        clc
        lda     tile_patch_difference
        adc     TileDriver__state+TileState::map_offset, x
        sta     tile_patch_map
        lda     tile_patch_difference+1
        adc     TileDriver__state+TileState::map_offset+1, x
        sta     tile_patch_map+1
        tileMapAddress tile_patch_map, tile_patch_map
        ldy     #0
        ldx     transfer_payload_offset
tile_patch_copy:
        lda     FrameDriver__payload,x
        sta     (tile_patch_map),y
        inx
        iny
        cpy     FrameDriver__runBytes
        bcc     tile_patch_copy
        rts
tile_patch_map_next:
        inx
        inx
        cpx     #(2*.sizeof(TileState::map_columns))
        bcc     tile_patch_map_band
        rts
.endproc

; Until TileDriver resets the pool, keep shared glyphs and the old free list untouched.
; Clobbers A and N/Z.
.proc TileDriver__disableGlyphPool
        lda     #0
        sta     TileDriver__state+TileState::pool_count
        sta     TileDriver__state+TileState::free_count
        rts
.endproc

; Each supported map occupies one full page and a partial page.
.proc TileDriver__resetScene
        tiles = TileDriver__state
        play_bytes = Screen::lower_bitmap-Screen::playfield
        title_bytes = TITLE_MAP_ROWS*TILE_ROW_COLUMNS
        .assert title_bytes > 256 .and title_bytes < 512, error, "Expected a partial second Title page"
        .assert play_bytes > 256 .and play_bytes < 512, error, "Expected a partial second playfield page"
        .assert Screen::HEADER_BYTES < 256, error, "Expected a byte-sized header"
        .assert play_bytes+Screen::HEADER_BYTES = .sizeof(TileState::map), error, "Wrong tile map span"
        lda     #0
        sta     tiles+TileState::released_count
        sta     tiles+TileState::recomposed_count
        tax
first:  lda     Screen::playfield,x
        sta     tiles+TileState::map,x
        inx
        bne     first
        ldx     tiles+TileState::map_length
rest:   lda     Screen::playfield+255,x
        sta     tiles+TileState::map+255,x
        dex
        bne     rest
        ldx     tiles+TileState::map_length+2
        beq     done
header: lda     Screen::header-1,x
        sta     tiles+TileState::map+play_bytes-1,x
        dex
        bne     header
done:   rts
.endproc

; The lower run uses consecutive payload offsets and shadow columns.
.macro tileStripCell code, offset
        lda     code
        sta     FrameDriver__payload+offset, x
        sta     (tile_map), y
.endmacro

; BoardRenderer supplies shared glyphs. Check both destinations before
; the first admission. A=0 requests individual drawing without mutation.
.export TileDriver__drawStrip
.proc TileDriver__drawStrip
        frameCheckPlayfieldSpace 6, fallback
        lda     TileDriver__drawStrip__column
        cmp     #2
        bcc     fallback
        cmp     #TILE_ROW_COLUMNS-2
        bcs     fallback
        ldy     TileDriver__drawStrip__row
        cpy     #SOFT_SPRITE_MAP_ROWS-1
        bcs     fallback
        adc     TileDriver__ROW_OFFSET_LOW, y
        sta     transfer_destination
        lda     TileDriver__ROW_OFFSET_HIGH, y
        adc     #0
        sta     transfer_destination+1
        tileMapAddress transfer_destination, tile_map
        ldy     #0
        lda     (tile_map), y
        and     #TILE_GLYPH_MASK
        cmp     #TILE_POOL_FIRST_GLYPH
        bcs     fallback
        ldy     #TILE_ROW_COLUMNS+2
check:
        lda     (tile_map), y
        and     #TILE_GLYPH_MASK
        cmp     #TILE_POOL_FIRST_GLYPH
        bcs     fallback
        dey
        cpy     #TILE_ROW_COLUMNS-2
        bcs     check
        bcc     accepted
fallback:
        lda     #0
        rts
accepted:
        ; The loop exits with carry clear. Board band zero starts at map offset zero.
        lda     transfer_destination
        adc     TileDriver__state+TileState::map_address
        sta     transfer_destination
        lda     transfer_destination+1
        adc     TileDriver__state+TileState::map_address+1
        sta     transfer_destination+1
        lda     #1
        jsr     FrameDriver__admitRun
        bcs     done
        ldy     #0
        tileStripCell TileDriver__drawStrip__above, 0
        ; Successful admission leaves carry clear.
        lda     transfer_destination
        adc     #TILE_ROW_COLUMNS-2
        sta     transfer_destination
        bcc     :+
        inc     transfer_destination+1
:
        lda     #5
        jsr     FrameDriver__admitRun
        bcs     done
        ldy     #TILE_ROW_COLUMNS-2
        tileStripCell TileDriver__drawStrip__left, 0
        iny
        tileStripCell TileDriver__drawStrip__innerLeft, 1
        iny
        tileStripCell TileDriver__drawStrip__center, 2
        iny
        tileStripCell TileDriver__drawStrip__innerRight, 3
        iny
        tileStripCell TileDriver__drawStrip__right, 4
done:
        lda     #1
        rts
.endproc
