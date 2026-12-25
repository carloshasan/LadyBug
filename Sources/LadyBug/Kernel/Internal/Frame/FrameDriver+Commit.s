;
; FrameDriver+Commit.s
; LadyBug
;
; Publishes a frame or transfers the next slice during vertical blank.
;
; Ownership: bank swaps, ready flags and transfer progress.
; Dependencies: transfer routines, raster synchronization and display state.
;

.include "AtariRegisters.inc"

PUBLICATION_VCOUNT = 124
FRAME_DMA_CONTROL = $3a ; Normal width, display list and single-line player DMA.
FINAL_SLICE_CYCLES = 1792
.assert <FINAL_SLICE_CYCLES = 0, error, "Final slice uses a high-byte comparison"

.segment "CODE"

; Foreground supplies the first occupied line in A. Keep the earliest
; across all planes when deciding whether the top row can wait for transfers.
.macro frameRecordOccupiedLine
        cmp     FrameDriver__firstSafeLine
        bcs     :+
        sta     FrameDriver__firstSafeLine
:
.endmacro

; A and Z come from loading the changed raster part. Part zero requires
; the top row before transfers, regardless of the first occupied line.
.macro frameRecordColorChange
        bne     :+
        sta     FrameDriver__firstSafeLine
:
.endmacro

; Publish the prepared PMG and raster banks together in VBI.
.macro frameSwapPlayerAndRaster
        playerSwapBank
        lda     FrameDriver__shownRaster
        eor     #1
        sta     FrameDriver__shownRaster
.endmacro

; VBI only. Coordinated work swaps banks and applies the queue together.
; Live Play checks two deadlines. Both paths restore the visible top row.
.export FrameDriver__commit
.proc FrameDriver__commit
        lda     FrameDriver__splitPublication
        jne     check_playfield
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        bne     check_frame
        lda     SceneLoader__displayDark
        jeq     show_top_row
        rts
check_frame:
        lda     FrameDriver__ready
        jeq     show_top_row
        lda     HW_ANTIC_VCOUNT
        cmp     #PUBLICATION_VCOUNT
        jne     show_top_row
        bit     FrameDriver__pendingFlags
        jmi     drain_bytes
        ; Byte staging may proceed early; visible actor cells and bank swaps wait.
        lda     SceneLoader__displayDark
        bne     spacing_met
        lda     VBIService__vblankClock
        sec
        sbc     FrameDriver__lastPublicationClock
        cmp     FrameDriver__minimumFrameRefreshes
        jcc     show_top_row
spacing_met:
        bit     FrameDriver__pendingFlags
        jvs     drain_cells
publish_frame:
        lda     FrameDriver__pendingFlags
        and     #FrameDriver__PRELUDE_FLAG
        beq     prelude_complete
        jsr     top
prelude_complete:
        frameSwapPlayerAndRaster
        jsr     FrameDriver__applyQueue
        jsr     RasterEngine__synchronize
        lda     SceneLoader__displayDark
        beq     display_ready
        lda     #FRAME_DMA_CONTROL
        sta     HW_ANTIC_DMACTL
probe_display_enabled:
        lda     #0
        sta     SceneLoader__displayDark
display_ready:
        ; Start ANTIC before mask work. The player driver restores the top
        ; row after handing off P2/P3 registers and before updating pixels.
        playerCommitFrameOverlays top
probe_overlays_ready:
        lda     VBIService__vblankClock
        sta     FrameDriver__lastPublicationClock
        lda     FrameDriver__pendingFlags
        and     #FrameDriver__FRONT_SAFE_FLAG
        sta     FrameDriver__frontSafe
        lda     #0
        sta     FrameDriver__ready
        rts

; Without a new publication, re-seed the displayed Title plan here.
; A new plan seeds its own registers before the first mask copy.
show_top_row:
        lda     SceneLoader__baseScene
        bne     top
        jsr     top
        jmp     overlay_start
top:
        lda     FrameDriver__shownRaster
        bne     top_bank_1
        jmp     raster_own_entry_0_0
top_bank_1:
        jmp     raster_own_entry_1_0

; Keep ready set between slices. Publish with the last cell slice if the fixed work fits.
drain_bytes:
        jsr     FrameDriver__drainQueueSlice
        beq     show_top_row
        lda     FrameDriver__pendingFlags
        and     #($ff - FrameDriver__DRAIN_BYTES_FLAG)
        ora     #FrameDriver__DRAIN_CELLS_FLAG
        sta     FrameDriver__pendingFlags
        jmp     show_top_row
drain_cells:
        jsr     FrameDriver__drainCellSlice
        beq     show_top_row
        lda     FrameDriver__pendingFlags
        and     #($ff - FrameDriver__DRAIN_CELLS_FLAG)
        sta     FrameDriver__pendingFlags
        ; Live work returns to deadline arbitration next VBI. Its foreground
        ; charge may already belong to Player preparation.
        lda     FrameDriver__splitPublication
        bne     show_top_row
        lda     FrameDriver__cost__hi
        cmp     #>FINAL_SLICE_CYCLES
        bcs     show_top_row
        jmp     publish_frame

; Byte slices may start before the board deadline. A due cell slice owns the
; VBI. Direct publication gives the board priority if both charges cannot fit.
check_playfield:
        lda     HW_ANTIC_VCOUNT
        cmp     #PUBLICATION_VCOUNT
        jne     show_top_row
        lda     FrameDriver__ready
        beq     check_player
        bit     FrameDriver__pendingFlags
        jmi     drain_bytes
        lda     VBIService__vblankClock
        sec
        sbc     FrameDriver__playfieldDue
        bmi     check_player
        bit     FrameDriver__pendingFlags
        jvs     drain_cells
        lda     FrameDriver__playerReady
        beq     publish_playfield
        clc
        lda     FrameDriver__queueCost__lo
        adc     FrameDriver__playerCost__lo
        tax
        lda     FrameDriver__queueCost__hi
        adc     FrameDriver__playerCost__hi
        cmp     #>FrameDriver__PICTURE_TRANSFER_CYCLES
        bcc     try_both
        bne     publish_playfield
        cpx     #<FrameDriver__PICTURE_TRANSFER_CYCLES
        bcs     publish_playfield
try_both:
        jsr     commit_player_if_due
publish_playfield:
        jsr     FrameDriver__applyQueue
        ; Publish the header before the longer pixel update.
        jsr     show_top_row
        jsr     PlayerGraphicsDriver__commitOverlays
        lda     VBIService__vblankClock
        sta     FrameDriver__playfieldClock
        sta     FrameDriver__lastPublicationClock
        lda     #0
        sta     FrameDriver__ready
        rts
check_player:
        lda     FrameDriver__playerReady
        beq     finish_live
        jsr     commit_player_if_due
finish_live:
        jmp     show_top_row

; Deadlines use the sign of the wrapping clock difference on both live paths.
commit_player_if_due:
        lda     VBIService__vblankClock
        sec
        sbc     FrameDriver__playerDue
        bmi     commit_player_done
        frameSwapPlayerAndRaster
        jsr     ColorDriver__applyPlayfieldColor
        lda     VBIService__vblankClock
        sta     FrameDriver__playerClock
        sta     FrameDriver__lastPublicationClock
        lda     #0
        sta     FrameDriver__playerReady
commit_player_done:
        rts
.endproc
