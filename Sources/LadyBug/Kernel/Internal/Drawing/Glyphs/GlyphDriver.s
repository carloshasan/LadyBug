;
; GlyphDriver.s
; LadyBug
;
; Prepares bitmap font pixels for tile cells.
;
; Ownership: font shifts, ink selection and temporary glyph masks.
; Dependencies: font tables, TileDriver and shared drawing workspace.
;

; Borrow two drawing-workspace bytes through drawGlyph's return; no intervening borrower.
; Nested TileDriver.compose uses separate glyphScratch/registers.
glyph_mask = KernelScratch__drawing

.segment "CODE"

; Tail-call composition while the prepared font mask is live. Rejection returns to draw.
.export GlyphDriver__prepareGlyph
.proc GlyphDriver__prepareGlyph
        frameGuardQueueDrawing frame_return
        lda     GlyphDriver__prepareGlyph__character
        textResolveFontGlyph GlyphDriver__prepareGlyph__x, GlyphDriver__bits__lo, GlyphDriver__bits__hi, frame_fail
        lda     BitmapFont__GLYPH_MASK_FIRST,x
        sta     glyph_mask
        lda     BitmapFont__GLYPH_MASK_SECOND,x
        sta     glyph_mask+1
        lda     #<glyph_mask
        sta     GlyphDriver__mask__lo
        lda     #>glyph_mask
        sta     GlyphDriver__mask__hi
        lda     #0
        sta     GlyphDriver__maskStride
        lda     #BitmapFont__ROW_BYTES
        sta     GlyphDriver__width
        lda     #BitmapFont__HEIGHT
        sta     GlyphDriver__height
        lda     GlyphDriver__prepareGlyph__ink
        cmp     #(2*GraphicsDriver__Ink__GLYPH_PF3)
        jcs     frame_fail
        pha
        and     #GraphicsDriver__Ink__GLYPH_PF3
        lsr
        lsr
        sta     GlyphDriver__pf3
        pla
        and     #(GraphicsDriver__Ink__GLYPH_PF3-1)
        tax
        lda     TextDriver__TEXT_FILLS,x
        sta     GlyphDriver__fill
        lda     GlyphDriver__prepareGlyph__x
        sta     GlyphDriver__originX
        lda     GlyphDriver__prepareGlyph__line
        sta     GlyphDriver__line
        jmp     GlyphDriver__drawGlyph
.endproc

; Prepare interleaved ink and mask bytes in the existing cell scratch.
; Foreground leaf, borrows both pointers and R0..R3 until return.
; The font has one mask per column. Decals advance both streams per row.
.export GlyphDriver__prepareCell
.proc GlyphDriver__prepareCell
target_line = KernelRegisters__R0
ink_offset  = KernelRegisters__R1
remaining   = KernelRegisters__R2
active      = KernelRegisters__R3
        lda     GlyphDriver__bits__lo
        sta     KernelPointers__source
        lda     GlyphDriver__bits__hi
        sta     KernelPointers__source+1
        lda     GlyphDriver__mask__lo
        sta     KernelPointers__destination
        lda     GlyphDriver__mask__hi
        sta     KernelPointers__destination+1
        lda     #0
        sta     active
        ldx     #(2*TileDriver__GLYPH_BYTES-1)
clear:
        sta     TileDriver__glyphScratch,x
        dex
        bpl     clear
        lda     GlyphDriver__prepareCell__column
        sta     ink_offset
        lda     GlyphDriver__line
        sta     target_line
        lda     GlyphDriver__height
        sta     remaining
row:
        lda     target_line
        lsr
        lsr
        lsr
        cmp     GlyphDriver__prepareCell__row
        bne     next
        lda     target_line
        and     #(TileDriver__GLYPH_BYTES-1)
        asl
        tax
        ldy     GlyphDriver__prepareCell__column
        lda     GlyphDriver__maskStride
        beq     :+
        ldy     ink_offset
:
        lda     (KernelPointers__destination),y
        beq     next
        sta     TileDriver__glyphScratch+1,x
        ldy     ink_offset
        lda     (KernelPointers__source),y
        and     GlyphDriver__fill
        sta     TileDriver__glyphScratch,x
        lda     #1
        sta     active
next:
        inc     target_line
        clc
        lda     ink_offset
        adc     GlyphDriver__width
        sta     ink_offset
        dec     remaining
        bne     row
        lda     active
        rts
.endproc
