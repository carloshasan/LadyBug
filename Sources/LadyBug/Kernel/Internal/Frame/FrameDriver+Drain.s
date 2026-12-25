;
; FrameDriver+Drain.s
; LadyBug
;
; Spreads sealed byte and cell transfers across vertical blanks.
;
; Ownership: foreground setup and a transfer cursor advanced only by VBI.
; Dependencies: queues, phase flags and transfer scratch.
;

DRAIN_BYTES_PER_VBI = 32
DRAIN_RUNS_PER_VBI  = 8
DRAIN_CELLS_PER_VBI = 16

.segment "CODE"

; Foreground only. Fixed work fits and ready is clear. VBI owns the cursor after sealing.
.export FrameDriver__prepareDrain
.proc FrameDriver__prepareDrain
        lda     #0
        sta     vbi_index
        lda     FrameDriver__runs__lo
        ora     FrameDriver__runs__hi
        beq     cells_first
        frameStartPayload
        lda     FrameDriver__pendingFlags
        ora     #FrameDriver__DRAIN_BYTES_FLAG
        bne     set_phase
cells_first:
        lda     FrameDriver__pendingFlags
        ora     #FrameDriver__DRAIN_CELLS_FLAG
set_phase:
        sta     FrameDriver__pendingFlags
        rts
.endproc

; VBI only. Limit both payload size and run overhead. Resume a partial run in place.
; Bool result in A: 1 when complete, 0 while byte work remains.
.export FrameDriver__drainQueueSlice
.proc FrameDriver__drainQueueSlice
        lda     #DRAIN_BYTES_PER_VBI
        sta     vbi_bytes_left
        lda     #DRAIN_RUNS_PER_VBI
        sta     vbi_runs_left
next:
        lda     FrameDriver__runs__lo
        ora     FrameDriver__runs__hi
        beq     done
        lda     vbi_bytes_left
        beq     pending
        lda     vbi_runs_left
        beq     pending
        dec     vbi_runs_left
        ldx     vbi_index
        lda     FrameDriver__length, x
        beq     full_slice          ; Zero denotes 256 bytes, always larger than the slice.
        cmp     vbi_bytes_left
        bcc     copy_slice
full_slice:
        lda     vbi_bytes_left
copy_slice:
        sta     vbi_length
        frameCopyRun
        frameAdvancePayload
        lda     vbi_bytes_left
        sec
        sbc     vbi_length
        sta     vbi_bytes_left
        lda     FrameDriver__length, x
        sec
        sbc     vbi_length
        sta     FrameDriver__length, x
        ; Subtraction wraps for 256. Retire a completed run before reading another length.
        beq     retire
        ; Only a partial run needs its destination advanced for the next VBI.
        tya
        clc
        adc     FrameDriver__destination__lo, x
        sta     FrameDriver__destination__lo, x
        bcc     :+
        inc     FrameDriver__destination__hi, x
:
pending:
        lda     #0
        rts
retire:
        lda     FrameDriver__runs__lo
        bne     :+
        dec     FrameDriver__runs__hi
:
        dec     FrameDriver__runs__lo
        inc     vbi_index
        jmp     next
done:
        lda     #0
        sta     FrameDriver__payloadBytes__lo
        sta     FrameDriver__payloadBytes__hi
        sta     vbi_index
        lda     #1
        rts
.endproc

; VBI only. Resume at the first unwritten cell.
; Bool result in A: 1 when complete, 0 while cell work remains.
.export FrameDriver__drainCellSlice
.proc FrameDriver__drainCellSlice
        ; prepareDrain and the last byte slice both start cells at zero.
        ; Only complete groups leave a cursor for the next VBI.
        .assert DRAIN_CELLS_PER_VBI = 16, error, "Cell slice uses the low nibble"
        ldx     vbi_index
        ldy     #0
        cpx     FrameDriver__stores
        beq     done
next:
        frameStoreCell
        cpx     FrameDriver__stores
        beq     done
        txa
        and     #(DRAIN_CELLS_PER_VBI-1)
        bne     next
        stx     vbi_index
        rts
done:
        lda     #0
        sta     FrameDriver__stores
        sta     vbi_index
        lda     #1
        rts
.endproc
