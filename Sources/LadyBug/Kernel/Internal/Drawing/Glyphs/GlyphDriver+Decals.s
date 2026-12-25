;
; GlyphDriver+Decals.s
; LadyBug
;
; Draws two decal halves using their pixel values to infer coverage.
;
; Ownership: decal conversion in the shared drawing workspace.
; Dependencies: decal pointers, TileDriver coverage masks, Kernel registers and glyph compositor.
;

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
decal_shift_bits = KernelRegisters__R2

; Two source columns plus one for horizontal spill.
DECAL_STRIDE = 3
DECAL_BYTES = Decals__HEIGHT * DECAL_STRIDE
decal_ink = KernelScratch__drawing
decal_mask = decal_ink + DECAL_BYTES
.assert 2*DECAL_BYTES <= KERNEL_DRAWING_WORKSPACE_BYTES, error, "Decal workspace overflow"

; The ink and coverage planes share the drawing workspace. GlyphDriver consumes
; them synchronously after the tail-call; no workspace borrower may intervene.
.segment "CODE"

; Prepare paired decal ink/masks, then tail-call the generic glyph compositor.
.export GlyphDriver__drawDecal
.proc GlyphDriver__drawDecal
        frameGuardQueueDrawing frame_return
        ldx     GlyphDriver__drawDecal__leftHalf
        cpx     #Decals__COUNT
        jcs     frame_fail
        lda     Decals__HALF_LOW,x
        sta     KernelPointers__source
        lda     Decals__HALF_HIGH,x
        sta     KernelPointers__source+1
        ldx     GlyphDriver__drawDecal__rightHalf
        cpx     #Decals__COUNT
        jcs     frame_fail
        lda     Decals__HALF_LOW,x
        sta     KernelPointers__destination
        lda     Decals__HALF_HIGH,x
        sta     KernelPointers__destination+1
        ldy     #Decals__PF3_OFFSET
        lda     (KernelPointers__source),y
        sta     GlyphDriver__pf3
        eor     (KernelPointers__destination),y
        jne     frame_fail
        ; Preserve all eight rows; placement belongs to the caller.
        ldy     #0
        ldx     #0
decal_row:
        lda     (KernelPointers__source),y
        sta     decal_ink, x
        lda     (KernelPointers__destination),y
        sta     decal_ink+1, x
        lda     #0
        sta     decal_ink+2, x
        iny
        inx
        inx
        inx
        cpx     #DECAL_BYTES
        bne     decal_row
        lda     GlyphDriver__drawDecal__x
        and     #(TILE_PIXELS_PER_COLUMN-1)
        asl
        sta     decal_shift_bits
        beq     decal_ready
decal_shift:
        ldx     #0
decal_shift_row:
        lsr     decal_ink, x
        ror     decal_ink+1, x
        ror     decal_ink+2, x
        inx
        inx
        inx
        cpx     #DECAL_BYTES
        bne     decal_shift_row
        dec     decal_shift_bits
        bne     decal_shift
decal_ready:
        ; Whole-pixel shifts preserve two-bit pairs, including the spill column.
        ldx     #(DECAL_BYTES-1)
coverage:
        lda     decal_ink,x
        tay
        lda     TileDriver__BACKGROUND_MASK,y
        eor     #$ff
        sta     decal_mask,x
        dex
        bpl     coverage
        lda     #<decal_ink
        sta     GlyphDriver__bits__lo
        lda     #>decal_ink
        sta     GlyphDriver__bits__hi
        lda     #<decal_mask
        sta     GlyphDriver__mask__lo
        lda     #>decal_mask
        sta     GlyphDriver__mask__hi
        lda     #DECAL_STRIDE
        sta     GlyphDriver__width
        sta     GlyphDriver__maskStride
        lda     #Decals__HEIGHT
        sta     GlyphDriver__height
        lda     #255
        sta     GlyphDriver__fill
        lda     GlyphDriver__drawDecal__x
        sta     GlyphDriver__originX
        lda     GlyphDriver__drawDecal__line
        sta     GlyphDriver__line
        jmp     GlyphDriver__drawGlyph
.endproc
