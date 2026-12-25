;
; ColorDriver.s
; LadyBug
;
; Patches an existing color write in the inactive raster bank.
;
; Ownership: color lookup and row patching.
; Dependencies: scene rows, inactive bank and drawing scratch.
;

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
color_row       = KernelRegisters__R0
color_remaining = KernelRegisters__R2
color_value     = KernelRegisters__R6

.segment "CODE"

; VBI-only, after swapping a validated Play player bank. Apply PF3 to
; both banks so the current value is available for the next preparation.
.proc ColorDriver__applyPlayfieldColor
value:
        lda     #0
        sta     raster_own_tail_0_1-RasterEngine__ROW_WRITE_BYTES+RasterEngine__ROW_VALUE_OFFSET
        sta     raster_own_tail_1_1-RasterEngine__ROW_WRITE_BYTES+RasterEngine__ROW_VALUE_OFFSET
        rts
.endproc

; Validate an open-frame request, resolve its color index and stage the write.
.export ColorDriver__set
.proc ColorDriver__set
        frameGuardBankDrawing
        ldx     ColorDriver__set__part
        cpx     PlayerGraphicsDriver__bandCount
        bcs     rejected
        lda     ColorDriver__set__register
        cmp     #GraphicsDriver__ColorRegister__PF0
        bcc     rejected
        cmp     #(GraphicsDriver__ColorRegister__BACKGROUND+1)
        bcs     rejected
        ; Resolve only after the open-frame/part/register guards have accepted work.
        ; Y is free here; X must retain the selected raster part.
        ldy     ColorDriver__set__color
        cpy     #GraphicsDriver__Color__COUNT
        bcs     rejected
        lda     ColorMap__NTSC,y
        sta     color_value
        lda     FrameDriver__playerPreparationState
        beq     general
        ; A split submission owns exactly the final PF3 operand in both board rows.
        bmi     rejected
        cpx     #1
        bne     rejected
        lda     ColorDriver__set__register
        cmp     #GraphicsDriver__ColorRegister__PF3
        bne     rejected
        lda     RasterEngine__ownCounts0+1
        cmp     #RasterEngine__PLAYFIELD_ROW_WRITES
        bne     rejected
        cmp     RasterEngine__ownCounts1+1
        bne     rejected
        lda     raster_own_tail_0_1-ROW_ADDRESS_LOW_BACK
        cmp     #<HW_GTIA_COLPF3
        bne     rejected
        cmp     raster_own_tail_1_1-ROW_ADDRESS_LOW_BACK
        bne     rejected
        lda     raster_own_tail_0_1-ROW_ADDRESS_HIGH_BACK
        cmp     #>HW_GTIA_COLPF3
        bne     rejected
        cmp     raster_own_tail_1_1-ROW_ADDRESS_HIGH_BACK
        bne     rejected
        lda     color_value
        sta     ColorDriver__applyPlayfieldColor::value+1
        frameMarkPlayerColorStaged
        rts
rejected:
        jmp     frame_fail
general:
        lda     RasterEngine__ENTRY_OPERAND,x
        sta     color_row
        ldy     FrameDriver__shownRaster
        bne     color_bank0
        lda     #>raster_bank_1
        ldy     RasterEngine__ownCounts1, x
        jmp     color_count
color_bank0:
        lda     #>raster_bank_0
        ldy     RasterEngine__ownCounts0, x
color_count:
        sty     color_remaining
        jeq     frame_fail
        ; A nonempty scene entry always targets a slot on this bank page.
        ; Empty rows can jump to player code on another page.
        sta     color_row+1
        ldy     #0
        lda     (color_row),y
        sta     color_row
        ; Top rows use ordinary load/store pairs throughout.
        ldy     #RasterEngine__ROW_REGISTER_OFFSET
        cpx     #0
        beq     color_simple
        ; DLI rows prefetch up to three values. X follows their immediate
        ; operands and Y follows the corresponding stores after WSYNC.
        lda     color_remaining
        cmp     #RasterEngine__ROW_PREFETCH_WRITES
        bcc     :+
        lda     #RasterEngine__ROW_PREFETCH_WRITES
:
        asl
        clc
        adc     #RasterEngine__ROW_PREFETCH_REGISTER_BIAS
        tay
        ldx     #RasterEngine__ROW_VALUE_OFFSET
color_prefetch_next:
        lda     (color_row),y
        cmp     ColorDriver__set__register
        beq     color_prefetched
        dec     color_remaining
        beq     color_missing
.repeat ::RasterEngine__ROW_LOAD_BYTES
        inx
.endrepeat
.repeat ::RasterEngine__ROW_STORE_BYTES
        iny
.endrepeat
        cpx     #(RasterEngine__ROW_VALUE_OFFSET+RasterEngine__ROW_PREFETCH_WRITES*RasterEngine__ROW_LOAD_BYTES)
        bne     color_prefetch_next
        ldy     #RasterEngine__ROW_PREFETCH_REGISTER_OFFSET
color_simple:
        lda     (color_row),y
        cmp     ColorDriver__set__register
        beq     color_pair
        tya
        clc
        adc     #RasterEngine__ROW_WRITE_BYTES
        tay
        dec     color_remaining
        bne     color_simple
color_missing:
        jmp     frame_fail
color_prefetched:
        txa
        tay
        jmp     color_patch
color_pair:
        ; Ordinary stores have a fixed distance back to the immediate.
.repeat ::RasterEngine__ROW_REGISTER_OFFSET-::RasterEngine__ROW_VALUE_OFFSET
        dey
.endrepeat
color_patch:
        lda     (color_row),y
        cmp     color_value
        beq     color_return
        lda     color_value
        sta     (color_row),y
        lda     ColorDriver__set__part
        frameRecordColorChange
color_return:
        rts
.endproc
