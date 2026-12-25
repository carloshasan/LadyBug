;
; FrameDriver+Transfer.s
; LadyBug
;
; Applies queued byte and cell writes during vertical blank.
;
; Ownership: VBI transfers, reset and dedicated zero-page scratch.
; Dependencies: queue layout, frame state and raster state.
;

; The foreground fills the queues. Swift8 sets ready to hand them to VBI.
; Validated buffers only; D=0, clobbers A/X/Y/flags, balanced stack.
.include "KernelLayouts.inc"

; For sliced transfers, foreground seeds the index and source before setting ready.
; VBI preserves both across slices. Overlay drawing borrows the source only after retirement.
.segment "ZEROPAGE"

vbi_source:         .res 2
vbi_destination:    .res 2
vbi_length:         .res 1
vbi_bytes_left:     .res 1
vbi_runs_left:      .res 1
vbi_index:          .res 1

.segment "CODE"

; Begin consuming a nonempty queue in admission order.
.macro frameStartPayload
        lda     #<FrameDriver__payload
        sta     vbi_source
        lda     #>FrameDriver__payload
        sta     vbi_source+1
.endmacro

; X = vbi_index, A = length (zero means 256). Restore X and return bytes copied modulo 256 in Y.
.macro frameCopyRun
        .local copy
        ldy     FrameDriver__destination__lo, x
        sty     vbi_destination
        ldy     FrameDriver__destination__hi, x
        sty     vbi_destination+1
        tax
        ldy     #0
copy:
        lda     (vbi_source),y
        sta     (vbi_destination),y
        iny
        dex
        bne     copy
        ldx     vbi_index
.endmacro

; Advance to the next payload byte. Y retains the length for partial destination updates.
.macro frameAdvancePayload
        tya
        clc
        adc     vbi_source
        sta     vbi_source
        bcc     :+
        inc     vbi_source+1
:
.endmacro

; Store cell X with Y zero. Advance X and leave its flags for the caller.
.macro frameStoreCell
        lda     FrameDriver__cellAddress__lo, x
        sta     vbi_destination
        lda     FrameDriver__cellAddress__hi, x
        sta     vbi_destination+1
        lda     FrameDriver__cellCode, x
        sta     (vbi_destination),y
        inx
.endmacro

; VBI only. Apply the sealed queue in order. Cell stores follow all byte runs.
.export FrameDriver__applyQueue
.proc FrameDriver__applyQueue
        ; A sealed queue has 0..256 runs. Check both bytes once so X wrapping
        ; to zero ends a full page of descriptors without skipping its first run.
        lda     FrameDriver__runs__lo
        ora     FrameDriver__runs__hi
        beq     cells
        frameStartPayload
        ldx     #0
next:
        lda     FrameDriver__length, x
        stx     vbi_index
        frameCopyRun
        inx
        cpx     FrameDriver__runs__lo
        beq     cells
        frameAdvancePayload
        jmp     next
cells:
        ldx     #0
        ldy     #0
next_cell:
        cpx     FrameDriver__stores
        beq     cells_done
        frameStoreCell
        bne     next_cell
cells_done:
        ; Both consumers are finished. Retire the sealed queue together.
        lda     #0
.endproc

; Fall through from publication or enter with A = 0 during dark scene reset.
.proc frame_retire_queue
        sta     FrameDriver__runs__lo
        sta     FrameDriver__runs__hi
        sta     FrameDriver__payloadBytes__lo
        sta     FrameDriver__payloadBytes__hi
        sta     FrameDriver__stores
        rts
.endproc

; On scene entry, discard queued work and clear publication/drain progress.
; Low-level leaf only: high-level scene/reset coordination remains Swift8.
; Caller has disabled NMI and DMA before invalidating publication.
.export FrameDriver__resetTransfers
.proc FrameDriver__resetTransfers
        lda     #0
        sta     FrameDriver__ready
        sta     FrameDriver__shownRaster
        sta     PlayerGraphicsDriver__shownBank
        sta     FrameDriver__frontSafe
        sta     FrameDriver__pendingFlags
        sta     FrameDriver__splitPublication
        sta     FrameDriver__playfieldClock
        sta     FrameDriver__playerClock
        sta     FrameDriver__playerReady
        sta     FrameDriver__playerPreparationState
        jmp     frame_retire_queue
.endproc
