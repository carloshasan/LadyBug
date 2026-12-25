;
; FrameDriver+Admission.s
; LadyBug
;
; Queues cell writes and merges adjacent transfers when they fit.
;
; Ownership: cell encoding, queue limits and transfer costs.
; Dependencies: validated destinations, run lengths and shared scratch.
;

.include "KernelLayouts.inc"

; Drainable transfer charges in cycles. Payload bytes are charged once at sealing.
FrameDriver__TRANSFER_RUN_CHARGE = 78
FrameDriver__TRANSFER_CELL_CHARGE = 39

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
transfer_destination    = KernelRegisters__R4
transfer_payload_offset = KernelRegisters__R12

.segment "CODE"

; The compositor bounds new and vacated cells together. Finalization validates destinations.
; Append the code in A at base + offset (two words). Preserve X and clobber A/Y.
.macro frameAppendCell base, offset
        ldy     FrameDriver__stores
        sta     FrameDriver__cellCode, y
        clc
        lda     offset
        adc     base
        sta     FrameDriver__cellAddress__lo, y
        lda     offset+1
        adc     base+1
        sta     FrameDriver__cellAddress__hi, y
        inc     FrameDriver__stores
.endmacro

; Internal: validate the software compositor's ordered stores in place, then submit
; with submitPreparedFrame. Foreground only, with ready clear.
.proc FrameDriver__finalizeCells
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING
        bne     cells_done
        ldx     #0
        lda     FrameDriver__queueCost__lo
        ldy     FrameDriver__stores
        cpy     #FrameDriver__CELL_CAPACITY+1
        bcs     cells_fail
cells_next:
        cpx     FrameDriver__stores
        beq     charged
        ldy     FrameDriver__cellAddress__hi,x
        cpy     #>GraphicsDriver__screen
        bcc     cells_fail
        cpy     #>GraphicsDriver__screen__END
        bcs     cells_fail
        ; A valid destination leaves carry clear for the charge.
        adc     #FrameDriver__TRANSFER_CELL_CHARGE
        bcc     :+
        inc     FrameDriver__queueCost__hi
:
        inx
        bne     cells_next
charged:
        sta     FrameDriver__queueCost__lo
cells_done:
        rts
cells_fail:
        sta     FrameDriver__queueCost__lo
        stx     FrameDriver__stores
        jmp     ::frame_fail
.endproc

; Check a batch of live Board writes without reserving or blocking the queue.
; Every run owns at least one payload byte, so room for all the bytes also
; guarantees enough descriptors. No other producer may intervene before admission.
.macro frameCheckPlayfieldSpace byteCount, fallback
        .assert byteCount > 0 .and byteCount <= FrameDriver__TRANSFER_CAPACITY, error, "Invalid batch size"
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING
        bne     fallback
        lda     FrameDriver__ready
        ora     FrameDriver__payloadBytes__hi
        ora     FrameDriver__runs__hi
        bne     fallback
        lda     FrameDriver__splitPublication
        beq     fallback
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__BOARD
        bne     fallback
        lda     FrameDriver__payloadBytes__lo
        cmp     #FrameDriver__TRANSFER_CAPACITY-byteCount+1
        bcs     fallback
.endmacro

; Foreground only. A = nonzero byte count, transfer_destination already validated.
; C clear: X and transfer_payload_offset hold the new span's payload offset.
; C set: frame blocked, payload untouched. Clobbers A/X, flags, R12 and runBytes.
.export FrameDriver__admitRun
.proc FrameDriver__admitRun
        sta     FrameDriver__runBytes
        lda     FrameDriver__runs__hi
        ora     FrameDriver__payloadBytes__hi
        bne     rejected
        lda     FrameDriver__payloadBytes__lo
        sta     transfer_payload_offset
        clc
        adc     FrameDriver__runBytes
        bcc     payload_fits
        bne     rejected
        inc     FrameDriver__payloadBytes__hi
payload_fits:
        ; All rejection checks are complete. Reserve the span before encoding it.
        sta     FrameDriver__payloadBytes__lo
        lda     FrameDriver__runs__lo
        beq     new_run
        ; Merge only when the new destination immediately follows the last run.
        tax
        dex
        clc
        lda     FrameDriver__destination__lo, x
        adc     FrameDriver__length, x
        ; EOR tests low-byte equality without losing the carry into the high byte.
        eor     transfer_destination
        bne     new_run
        lda     FrameDriver__destination__hi, x
        adc     #0                  ; A full 256-byte run cannot pass the payload check above.
        cmp     transfer_destination+1
        bne     new_run
        clc
        lda     FrameDriver__length, x
        adc     FrameDriver__runBytes
        sta     FrameDriver__length, x
        ; A merge filling all 256 bytes wraps the active length to zero.
        jmp     admitted
new_run:
        ldx     FrameDriver__runs__lo
        lda     transfer_destination
        sta     FrameDriver__destination__lo, x
        lda     transfer_destination+1
        sta     FrameDriver__destination__hi, x
        lda     FrameDriver__runBytes
        sta     FrameDriver__length, x
        inc     FrameDriver__runs__lo
        bne     :+
        inc     FrameDriver__runs__hi
:
        clc
        lda     FrameDriver__queueCost__lo
        adc     #FrameDriver__TRANSFER_RUN_CHARGE
        sta     FrameDriver__queueCost__lo
        bcc     admitted
        inc     FrameDriver__queueCost__hi
admitted:
        ldx     transfer_payload_offset
        clc
        rts
rejected:
        sec
        jmp     ::frame_fail
.endproc
