;
; PatchDriver.s
; LadyBug
;
; Queues changed bytes from repeated patch rows.
;
; Ownership: patch decoding and transfer requests.
; Dependencies: patch records, frame limits, tile shadows and foreground scratch.
;

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
patch_groups = KernelRegisters__R0
patch_width  = KernelRegisters__R1
patch_rows   = KernelRegisters__R2
patch_column = KernelRegisters__R3
patch_end    = KernelRegisters__R6

.segment "CODE"

; Open frame only. Admit contiguous changed bytes once per span, then mirror
; each queued byte. Clobbers A/X/Y, foreground pointers and drawing scratch.
.export PatchDriver__draw
.proc PatchDriver__draw
        frameGuardQueueDrawing patch_return
        cmp     #FrameDriver__State__BUILDING
        beq     patch_open
        jmp     ::frame_fail
patch_return:
        rts
patch_open:
        ldx     PatchDriver__draw__patch
        cpx     #TIME_BAR_PATCH_COUNT
        bcc     patch_lookup
        jmp     ::frame_fail
patch_lookup:
        lda     time_bar_patch_low,x
        sta     KernelPointers__source
        lda     time_bar_patch_high,x
        sta     KernelPointers__source+1
        ldy     #0
        lda     (KernelPointers__source),y
        sta     patch_groups
        iny
patch_group:
        ; Y skips the group count on the first header only.
        lda     (KernelPointers__source),y
        sta     KernelPointers__destination
        iny
        lda     (KernelPointers__source),y
        sta     KernelPointers__destination+1
        iny
        lda     (KernelPointers__source),y
        sta     patch_width
        iny
        lda     (KernelPointers__source),y
        sta     patch_rows
        tya
        sec
        adc     KernelPointers__source
        sta     KernelPointers__source
        bcc     patch_row
        inc     KernelPointers__source+1
patch_row:
        ldy     #0
patch_scan:
        lda     (KernelPointers__source),y
        cmp     (KernelPointers__destination),y
        bne     patch_changed
        iny
        cpy     patch_width
        bcc     patch_scan
        jmp     patch_row_done

patch_changed:
        sty     patch_column
        tya
        clc
        adc     KernelPointers__destination
        sta     transfer_destination
        lda     KernelPointers__destination+1
        adc     #0
        sta     transfer_destination+1
patch_span:
        iny
        cpy     patch_width
        beq     patch_admit
        lda     (KernelPointers__source),y
        cmp     (KernelPointers__destination),y
        bne     patch_span
patch_admit:
        sty     patch_end
        tya
        sec
        sbc     patch_column
        jsr     FrameDriver__admitRun
        bcc     patch_copy
        rts
patch_copy:
        ldy     patch_column
patch_copy_byte:
        lda     (KernelPointers__source),y
        sta     FrameDriver__payload,x
        inx
        iny
        cpy     patch_end
        bcc     patch_copy_byte
        jsr     TileDriver__mirrorPatch
        ldy     patch_end
        ; A span ends at the row boundary or at a known unchanged byte.
        iny
        cpy     patch_width
        bcc     patch_scan
patch_row_done:
        dec     patch_rows
        beq     patch_next_group
        lda     #TILE_ROW_COLUMNS
        clc
        adc     KernelPointers__destination
        sta     KernelPointers__destination
        bcc     patch_row
        inc     KernelPointers__destination+1
        jmp     patch_row
patch_next_group:
        clc
        lda     KernelPointers__source
        adc     patch_width
        sta     KernelPointers__source
        bcc     :+
        inc     KernelPointers__source+1
:
        ldy     #0
        dec     patch_groups
        jne     patch_group
        rts
.endproc
