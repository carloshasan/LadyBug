;
; TextDriver.s
; LadyBug
;
; Draws shifted characters in the scene's bitmap band.
;
; Ownership: text layout, shadow bytes and immediate or queued writes.
; Dependencies: font tables, text and queue layouts and shared scratch.
;

.assert BitmapFont__SHIFT_COUNT = TILE_PIXELS_PER_COLUMN, error, "Bitmap font glyph alignments"

.include "KernelLayouts.inc"

; Emit the lower bitmap base and row stride shared by Title and play scenes.
.macro textGeometry
        .word Screen::lower_bitmap
        .byte TILE_ROW_COLUMNS
.endmacro

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
kernel_text_glyph       = KernelRegisters__R0
kernel_text_index       = KernelRegisters__R2
kernel_text_saved_y     = KernelRegisters__R6
kernel_text_first       = KernelRegisters__R7
kernel_text_second      = KernelRegisters__R8
kernel_text_mask_first  = KernelRegisters__R9
kernel_text_mask_second = KernelRegisters__R10
kernel_text_fill        = KernelRegisters__R11

; Supported bitmap profile; View/scene coordinates must fit the loaded viewport.
KERNEL_TEXT_FIRST_LINE = 7 ; First physical bitmap row represented by the shadow.
TEXT_SHADOW_OFFSET = KERNEL_TEXT_FIRST_LINE*TILE_ROW_COLUMNS
TEXT_BITMAP_SPAN = TEXT_SHADOW_OFFSET + .sizeof(TextState::shadow)
TEXT_BASE_LIMIT = GraphicsDriver__screen__END - TEXT_BITMAP_SPAN + 1
.assert BitmapFont__ROW_BYTES = 2, error, "Text blends two bytes per row"
.assert BitmapFont__HEIGHT*BitmapFont__ROW_BYTES < 256, error, "Glyph end index must fit one byte"
.assert BitmapFont__HEIGHT*TILE_ROW_COLUMNS = .sizeof(TextState::shadow), error, "Font must fill the shadow height"
.assert .sizeof(TextState::shadow) <= 256, error, "Text shadow index must fit one byte"
.assert (<TEXT_SHADOW_OFFSET)+TILE_ROW_COLUMNS-BitmapFont__ROW_BYTES < 256, error, "First column offset overflow"

; Shared by bitmap text and cell glyphs. A holds the character.
; Resolve its shifted row pointer and leave X indexing the two column masks.
; Validate before writing either pointer byte. Clobbers A, X, Y and flags.

; Resolve the glyph pointer for the character and horizontal pixel shift.
.macro textResolveFontGlyph pixelX, lowByte, highByte, failed
        cmp     #BitmapFont__FIRST
        jcc     failed
        cmp     #(BitmapFont__LAST+1)
        jcs     failed
        sec
        sbc     #BitmapFont__FIRST
        tay
        lda     BitmapFont__HIGH,y
        jeq     failed
        sta     highByte
        lda     pixelX
        and     #(TILE_PIXELS_PER_COLUMN-1)
        tax
        lda     BitmapFont__LOW,y
        clc
        adc     BitmapFont__GLYPH_SHIFT,x
        sta     lowByte
        bcc     :+
        inc     highByte
:
.endmacro

.segment "CODE"

; Draw one shifted font character through direct or admitted bitmap-band writes.
.export TextDriver__draw
.proc TextDriver__draw
        frameGuardSceneDrawing
        lda     TextDriver__state+TextState::columns
        cmp     #TILE_ROW_COLUMNS
        jne     ::frame_fail
        lda     TextDriver__draw__line
        cmp     #KERNEL_TEXT_FIRST_LINE
        jne     ::frame_fail
        lda     TextDriver__draw__x
        lsr
        lsr
        cmp     #(TILE_ROW_COLUMNS-BitmapFont__ROW_BYTES+1)
        jcs     ::frame_fail
        sta     kernel_text_index
        lda     TextDriver__draw__ink
        cmp     #GraphicsDriver__Ink__GLYPH_PF3
        jcs     ::frame_fail
        tax
        lda     TextDriver__TEXT_FILLS,x
        sta     kernel_text_fill
        ; Include leading lines and the entire shadow in the screen bound.
        lda     TextDriver__state+TextState::address+1
        cmp     #>GraphicsDriver__screen
        jcc     ::frame_fail
        cmp     #>TEXT_BASE_LIMIT
        bcc     kernel_text_font
        jne     ::frame_fail
        lda     TextDriver__state+TextState::address
        cmp     #<TEXT_BASE_LIMIT
        jcs     ::frame_fail
kernel_text_font:
        lda     TextDriver__draw__character
        textResolveFontGlyph TextDriver__draw__x, kernel_text_glyph, kernel_text_glyph+1, ::frame_fail
        lda     BitmapFont__GLYPH_MASK_FIRST,x
        eor     #255
        sta     kernel_text_mask_first
        lda     BitmapFont__GLYPH_MASK_SECOND,x
        eor     #255
        sta     kernel_text_mask_second
        ; The column plus the low offset fits a byte. Only adding the
        ; loaded screen base can carry into the high byte.
        lda     kernel_text_index
        clc
        adc     #<TEXT_SHADOW_OFFSET
        adc     TextDriver__state+TextState::address
        sta     transfer_destination
        lda     TextDriver__state+TextState::address+1
        adc     #>TEXT_SHADOW_OFFSET
        sta     transfer_destination+1
        ; Y walks both bytes of every row. admitRun preserves Y.
        ldy     #0
kernel_text_row:
        ldx     kernel_text_index
        lda     (kernel_text_glyph),y
        and     kernel_text_fill
        sta     kernel_text_first
        lda     TextDriver__state+TextState::shadow,x
        and     kernel_text_mask_first
        ora     kernel_text_first
        sta     kernel_text_first
        iny
        lda     (kernel_text_glyph),y
        and     kernel_text_fill
        sta     kernel_text_second
        lda     TextDriver__state+TextState::shadow+1,x
        and     kernel_text_mask_second
        ora     kernel_text_second
        sta     kernel_text_second
        cmp     TextDriver__state+TextState::shadow+1,x
        bne     kernel_text_changed
        lda     kernel_text_first
        cmp     TextDriver__state+TextState::shadow,x
        beq     kernel_text_next
kernel_text_changed:
        lda     SceneLoader__displayDark
        bne     kernel_text_direct
        lda     #BitmapFont__ROW_BYTES
        jsr     FrameDriver__admitRun
        bcs     kernel_text_return
        lda     kernel_text_first
        sta     FrameDriver__payload, x
        inx
        lda     kernel_text_second
        sta     FrameDriver__payload, x
        jmp     kernel_text_keep
kernel_text_direct:
        sty     kernel_text_saved_y
        ldy     #0
        lda     kernel_text_first
        sta     (transfer_destination),y
        iny
        lda     kernel_text_second
        sta     (transfer_destination),y
        ldy     kernel_text_saved_y
kernel_text_keep:
        ; Admission returned the payload offset in X.
        ldx     kernel_text_index
        lda     kernel_text_first
        sta     TextDriver__state+TextState::shadow,x
        lda     kernel_text_second
        sta     TextDriver__state+TextState::shadow+1,x
kernel_text_next:
        iny
        cpy     #BitmapFont__HEIGHT*BitmapFont__ROW_BYTES
        beq     kernel_text_return
        clc
        lda     kernel_text_index
        adc     #TILE_ROW_COLUMNS
        sta     kernel_text_index
        clc
        lda     transfer_destination
        adc     #TILE_ROW_COLUMNS
        sta     transfer_destination
        bcc     kernel_text_row
        inc     transfer_destination+1
        jmp     kernel_text_row
kernel_text_return:
        rts
.endproc

; The first five Title rows are copied from the displayed footer.
.proc TextDriver__resetScene
        lda     SceneLoader__baseScene
        bne     done
        ldx     #5*TILE_ROW_COLUMNS
copy:   lda     Screen::lower_bitmap+TEXT_SHADOW_OFFSET-1,x
        sta     TextDriver__state+TextState::shadow-1,x
        dex
        bne     copy
done:   rts
.endproc
