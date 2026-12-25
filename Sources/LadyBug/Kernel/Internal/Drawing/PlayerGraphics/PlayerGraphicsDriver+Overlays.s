;
; PlayerGraphicsDriver+Overlays.s
; LadyBug
;
; Colors software sprites with hardware players P2 and P3.
;
; Ownership: overlay scheduling and mask publication for each row.
; Dependencies: validated sprite slots, retained image, cached Title strips and raster dispatch.
;

; Foreground owns the next plan until FrameDriver seals the queue. Only VBI
; changes pixels in both banks. A Player-only swap leaves this plan intact.

.include "AtariDisplayList.inc"

; Item zero hides a player. Items 1..4 are slots and 5..6 are retained planes.
; Each plane starts with its first item. Six items on two planes require at
; most four further changes, even when both retained planes are present.
OVERLAY_ROWS = SOFT_SPRITE_MAP_ROWS
OVERLAY_EVENTS = SoftSpriteDriver__SLOT_COUNT+1
.assert 2*OVERLAY_EVENTS <= $80, error, "Overlay event indices must have bit 7 clear"
.assert SoftSpriteDriver__SLOT_COUNT = 4, error, "Overlay sorting network needs four slots"
.assert TITLE_LAST_OVERLAY_ROW > 0 .and TITLE_LAST_OVERLAY_ROW <= BOARD_LAST_OVERLAY_ROW, error, "Title overlay span"
.assert SoftSpriteMasks__COUNT = SoftSprites__COUNT, error, "One mask per software image"
.assert SoftSpriteMasks__SPRITE_BYTES = 8, error, "Each mask expands to sixteen PMG rows"

; Mode 5 doubles each glyph line. The cached strips start on a row boundary.
OVERLAY_ROW_LINES = 2*TileDriver__GLYPH_BYTES
OVERLAY_TITLE_LINE = 36
.assert EGG_PMG_FIRST = OVERLAY_TITLE_LINE+EGG_LOGO_FIRST_ROW*OVERLAY_ROW_LINES, error, "Easter egg row alignment"
.assert EGG_STRIPS = 4, error, "Easter egg submits P0..P3 in order"
.assert (>player_cached_rows_first) > (>(player_image_rows_end-1)), lderror, "Cached strips need distinct source pages"

; Reserve and clear the whole Board row, but restore only the retained
; image at its original PMG address.
OVERLAY_BOARD_LINE = 42
RETAINED_HEIGHT = 14
RETAINED_FIRST_LINE = PLAYER_FIRST_LINE+PlayerGraphicsDriver__RETAINED_LINE
RETAINED_ROW = (RETAINED_FIRST_LINE-OVERLAY_BOARD_LINE)/OVERLAY_ROW_LINES
RETAINED_ROW_START = OVERLAY_BOARD_LINE+RETAINED_ROW*OVERLAY_ROW_LINES
.assert RETAINED_ROW = SoftSpriteDriver__SLOT_COUNT+1, error, "Planner shares row index with first retained item"
.assert RETAINED_FIRST_LINE+RETAINED_HEIGHT <= RETAINED_ROW_START+OVERLAY_ROW_LINES, error, "Retained image crosses rows"

; Planning finishes before the compositor borrows the drawing workspace.
; Each lane ends with a zero item for an unused player.
overlay_row2 = KernelScratch__drawing
overlay_row3 = overlay_row2+OVERLAY_ROWS+1
overlay_pos = overlay_row3+OVERLAY_ROWS+1
.assert 2*(OVERLAY_ROWS+1)+7 <= KERNEL_DRAWING_WORKSPACE_BYTES, error, "Overlay scratch overflow"

.segment "BSS"

overlay_active:             .res    1
overlay_retained_planes:    .res    1
overlay_visible_planes:     .res    1
overlay_retained_x:         .res    1
overlay_image:              .res    4
overlay_shown_image:        .res    4
overlay_line:               .res    4
overlay_lane:               .res    4
overlay_shown_line:         .res    4
overlay_shown_lane:         .res    4
overlay_list:               .res    OVERLAY_ROWS-1
overlay_front:              .res    1
overlay_color:             .res    7
overlay_pending_last:       .res    1  ; Last event in either bank, or $ff for no coordinated plan.
overlay_last:               .res    1

; Keep the four indexed event tables together within a page for the IRQ.
overlay_x2:                 .res    2*OVERLAY_EVENTS
overlay_x3:                 .res    2*OVERLAY_EVENTS
overlay_c2:                 .res    2*OVERLAY_EVENTS
overlay_c3:                 .res    2*OVERLAY_EVENTS
.assert (>overlay_x2) = (>(*-1)), lderror, "Overlay events cross a page"

.segment "CODE"

overlay_first2    = KernelRegisters__R0
overlay_first3    = KernelRegisters__R1
overlay_slot      = KernelRegisters__R2
overlay_start_row = KernelRegisters__R3
overlay_end_row   = KernelRegisters__R4
overlay_cur2      = KernelRegisters__R5
overlay_cur3      = KernelRegisters__R6
overlay_idx       = KernelRegisters__R7

; A fixed sorting network orders masks by vertical position. A mask must
; keep the same player for its whole extent, including straddled rows.
overlay_order     = KernelRegisters__R8

; Seed two slot indices in ascending Y order.
.macro overlayPair left, right
        ldx     #left
        ldy     #right
        lda     SoftSpriteDriver__state+SoftSpriteState::y_positions+right
        cmp     SoftSpriteDriver__state+SoftSpriteState::y_positions+left
        bcs     :+
        ldx     #right
        ldy     #left
:
        stx     overlay_order+left
        sty     overlay_order+right
.endmacro

; Compare and exchange two entries in the partially sorted slot list.
.macro overlaySort left, right
        ldx     overlay_order+left
        ldy     overlay_order+right
        lda     SoftSpriteDriver__state+SoftSpriteState::y_positions, y
        cmp     SoftSpriteDriver__state+SoftSpriteState::y_positions, x
        bcs     :+
        stx     overlay_order+right
        sty     overlay_order+left
:
.endmacro

; Reserve all rows touched by a 16-line mask. The lower row of a
; straddling mask stays occupied but needs no register change.
.macro overlayTry table, first, free, other
        ldy     overlay_start_row
        lda     table, y
        bne     other
        ldy     overlay_end_row
        lda     table, y
        bne     other
free:
        lda     #$80
        sta     table, y
        ldy     overlay_start_row
        txa
        clc
        adc     #1
        sta     table, y
        cpy     first
        bcs     :+
        sty     first
:
.endmacro

; Item 0 means hidden. The first item in each lane starts at the header.
.macro overlayFirst table, first, cur
        ldy     first
        lda     table, y
        sta     cur
        lda     #0
        sta     table, y
.endmacro

.proc PlayerGraphicsDriver__planOverlays
        ; Only a submitted software image can request a coordinated overlay.
        ; Live board work owns independent slots.
        lda     FrameDriver__splitPublication
        bne     plan_masks
        lda     #$ff
        sta     overlay_pending_last
        lda     SoftSpriteDriver__state+SoftSpriteState::active
        beq     skip
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__BOARD+1
        bcs     skip
        ldx     PlayerGraphicsDriver__objectCount
:
        dex
        bmi     plan_masks
        lda     PlayerGraphicsDriver__objectPlayer, x
        cmp     #2
        bcc     :-

        ; The raster validator admitted either ordinary artwork or cached
        ; Title strips. Only the latter replace the queue with P0..P3 in order.
        lda     SceneLoader__baseScene
        bne     skip
        cpx     #EGG_STRIPS-1
        bne     skip
        lda     PlayerGraphicsDriver__objectSource+2*(EGG_STRIPS-1)+1
        cmp     #>player_cached_rows_first
        bcc     skip

        ; If a slot reaches the strips, leave P2/P3 to the Easter egg.
        ldx     #SoftSpriteDriver__SLOT_COUNT-1
:
        lda     SoftSpriteDriver__state+SoftSpriteState::y_positions, x
        cmp     #(EGG_LOGO_FIRST_ROW-1)*TileDriver__GLYPH_BYTES+1
        bcs     skip
        dex
        bpl     :-

        ; plan_masks returns X at the last event. At most four mask events
        ; precede the single change back to both cached strips.
        jsr     plan_masks
        inx
        lda     PlayerGraphicsDriver__objectX+2
        sta     overlay_x2, x
        lda     PlayerGraphicsDriver__objectX+3
        sta     overlay_x3, x
        lda     PlayerGraphicsDriver__objectColor+2
        sta     overlay_c2, x
        lda     PlayerGraphicsDriver__objectColor+3
        sta     overlay_c3, x
        lda     #DL_MODE_5 | DL_DLI
        sta     overlay_list+EGG_LOGO_FIRST_ROW-1
        stx     overlay_pending_last
skip:
        rts
plan_masks:
        lda     #0
        sta     overlay_pos
        sta     overlay_color
        .repeat ::OVERLAY_ROWS+1, i
        sta     overlay_row2+i
        sta     overlay_row3+i
        .endrepeat
        lda     #OVERLAY_ROWS
        sta     overlay_first2
        sta     overlay_first3
        ; Reserve only the planes published by the pending nest redraw.
        lda     overlay_retained_x
        beq     slots
        ldx     overlay_retained_planes
        beq     slots
        sta     overlay_pos+5
        sta     overlay_pos+6
        lda     #RETAINED_ROW
        sta     overlay_first2
        sta     overlay_row2+RETAINED_ROW
        dex
        beq     slots
        sta     overlay_first3
        lda     #6
        sta     overlay_row3+RETAINED_ROW
slots:
        overlayPair 0, 1
        overlayPair 2, 3
        overlaySort 0, 2
        overlaySort 1, 3
        overlaySort 1, 2
        lda     #0
        sta     overlay_slot
loop:
        ldy     overlay_slot
        ldx     overlay_order, y
        lda     #0
        sta     overlay_line, x
        lda     SoftSpriteDriver__SLOT_MASKS, x
        and     SoftSpriteDriver__state+SoftSpriteState::active
        jeq     next
        ; Only an aligned mask fits in one row.
        lda     SoftSpriteDriver__state+SoftSpriteState::y_positions, x
        lsr
        lsr
        lsr
        sta     overlay_start_row
        tay
        lda     SoftSpriteDriver__state+SoftSpriteState::y_positions, x
        and     #7
        beq     :+
        iny
:
        sty     overlay_end_row
        ; An empty lane needs no collision check. Y already holds the end row.
        lda     overlay_first2
        cmp     #OVERLAY_ROWS
        beq     free2
        lda     overlay_first3
        cmp     #OVERLAY_ROWS
        beq     free3
        overlayTry overlay_row2, overlay_first2, free2, try3
        lda     #0
        beq     placed
try3:
        overlayTry overlay_row3, overlay_first3, free3, next
        lda     #1
placed:
        sta     overlay_lane, x
        ; Mode 5 doubles the row. Y <= 80 leaves carry clear after both ASL and ADC.
        lda     SoftSpriteDriver__state+SoftSpriteState::y_positions, x
        asl
        ldy     SceneLoader__baseScene
        bne     board
        adc     #OVERLAY_TITLE_LINE
        bne     located
board:
        adc     #OVERLAY_BOARD_LINE
located:
        sta     overlay_line, x
        lda     SoftSpriteDriver__state+SoftSpriteState::x_positions, x
        adc     #RasterEngine__PLAYFIELD_LEFT
        sta     overlay_pos+1, x
next:
        inc     overlay_slot
        lda     overlay_slot
        cmp     #SoftSpriteDriver__SLOT_COUNT
        jcc     loop
        overlayFirst overlay_row2, overlay_first2, overlay_cur2
        overlayFirst overlay_row3, overlay_first3, overlay_cur3
        lda     overlay_front
        eor     #OVERLAY_EVENTS
        tax
        ldy     #0
        jmp     emit
scan:
        lda     overlay_row2, y
        ora     overlay_row3, y
        and     #$7f
        beq     empty
        lda     overlay_row2, y
        beq     :+
        bmi     :+
        sta     overlay_cur2
:
        lda     overlay_row3, y
        beq     :+
        bmi     :+
        sta     overlay_cur3
:
        inx
emit:
        sty     overlay_idx
        ; Emit both channels for the header and each subsequent change.
        ldy     overlay_cur2
        lda     overlay_pos, y
        sta     overlay_x2, x
        lda     overlay_color, y
        sta     overlay_c2, x
        ldy     overlay_cur3
        lda     overlay_pos, y
        sta     overlay_x3, x
        lda     overlay_color, y
        sta     overlay_c3, x
        ldy     overlay_idx
        beq     advance
        lda     #DL_MODE_5 | DL_DLI
        bne     store
empty:
        lda     #DL_MODE_5
store:
        sta     overlay_list-1, y
advance:
        iny
        cpy     #OVERLAY_ROWS
        bne     scan
        stx     overlay_pending_last
        rts
.endproc

; Index 0 is the first mode-5 LMS. Only the opcode changes.
; Both lists start with an LMS and two address bytes. Title's final
; character row already owns the prompt interrupt, so leave it alone.
.macro overlayPublishList reset
        .local board, rows
        .if reset
        lda     #DL_MODE_5 | DL_LMS
        .else
        lda     overlay_list
        ora     #DL_LMS
        .endif
        ; Y indexes the plan. X includes the scene's LMS offset.
        ; The shared store skips the two LMS address bytes.
        ldx     SceneLoader__baseScene
        bne     board
        sta     GraphicsDriver__displayList+TITLE_PLAYFIELD_LMS
        ldx     #TITLE_PLAYFIELD_LMS+TITLE_LAST_OVERLAY_ROW
        ldy     #TITLE_LAST_OVERLAY_ROW
        bne     rows
board:
        sta     GraphicsDriver__displayList+BOARD_PLAYFIELD_LMS
        ldx     #BOARD_PLAYFIELD_LMS+BOARD_LAST_OVERLAY_ROW
        ldy     #BOARD_LAST_OVERLAY_ROW
rows:
        .if reset
        lda     #DL_MODE_5
        .else
        lda     overlay_list, y
        .endif
        sta     GraphicsDriver__displayList+2, x
        dex
        dey
        bne     rows
.endmacro

; Y selects the first scanline. The two short entries require A=0
; and a biased Y so their final two or four stores erase the exposed edge.
.macro overlayClearLane page0, page1, four, two
        lda     #0
        .repeat OVERLAY_ROW_LINES, i
        .if i = 12
four:
        .elseif i = 14
two:
        .endif
        sta     page0+i, y
        sta     page1+i, y
        .endrepeat
        rts
.endmacro

; Borrow only the VBI's own pointer after all queue transfers have retired.
.macro overlayDrawLane page0, page1
        ldy     #0
:
        .repeat 4, i
        lda     (vbi_source), y
        sta     page0+2*i, x
        sta     page1+2*i, x
        sta     page0+2*i+1, x
        sta     page1+2*i+1, x
        iny
        .endrepeat
        cpy     #SoftSpriteMasks__SPRITE_BYTES
        beq     :+
        ; After the first four source rows CPY leaves carry clear.
        txa
        adc     #8
        tax
        jmp     :-
:
        rts
.endmacro

overlay_p2a = PlayerGraphicsDriver__pixels0+$200
overlay_p2b = PlayerGraphicsDriver__pixels1+$200
overlay_p3a = PlayerGraphicsDriver__pixels0+$300
overlay_p3b = PlayerGraphicsDriver__pixels1+$300

; Full clears return A=0 and preserve X/Y for the slot retirement loop.
overlay_clear2:
        overlayClearLane overlay_p2a, overlay_p2b, overlay_clear_p2_four, overlay_clear_p2_two
overlay_clear3:
        overlayClearLane overlay_p3a, overlay_p3b, overlay_clear_p3_four, overlay_clear_p3_two

overlay_draw2:
        overlayDrawLane overlay_p2a, overlay_p2b
overlay_draw3:
        overlayDrawLane overlay_p3a, overlay_p3b

; The two immutable artwork addresses are bound once while DMA is off.
; Only VBI overwrites retained pixels. Retire slot masks before restoring
; the original body.
overlay_restore_body:
        lda     overlay_retained_planes
        beq     body_done
        sta     overlay_visible_planes
        ldy     #RETAINED_HEIGHT-1
overlay_source2:
        lda     $ffff, y
        sta     overlay_p2a+RETAINED_FIRST_LINE, y
        sta     overlay_p2b+RETAINED_FIRST_LINE, y
        dey
        bpl     overlay_source2
        lda     overlay_retained_planes
        cmp     #2
        bne     body_done
        ldy     #RETAINED_HEIGHT-1
overlay_source3:
        lda     $ffff, y
        sta     overlay_p3a+RETAINED_FIRST_LINE, y
        sta     overlay_p3b+RETAINED_FIRST_LINE, y
        dey
        bpl     overlay_source3
body_done:
        rts

; VBI after queue retirement. Clobbers A/X/Y, flags, vbi_length and vbi_source.
; Both banks and the list must be ready before the first scheduled DLI.
.proc PlayerGraphicsDriver__commitOverlays
        ; Title has no header DLI. Seed its first positions and colors
        ; before drawing masks, then install the DLIs before the next row change.
        lda     overlay_front
        eor     #OVERLAY_EVENTS
        sta     overlay_front
        lda     overlay_pending_last
        sta     overlay_last
        lda     #1
        sta     overlay_active
        lda     SceneLoader__baseScene
        bne     :+
        jsr     overlay_start
:
        ; Erase exposed edges before any new mask can overlap an old one.
        ldx     #SoftSpriteDriver__SLOT_COUNT-1
retire:
        ldy     overlay_shown_line, x
        beq     advance
        lda     overlay_shown_lane, x
        cmp     overlay_lane, x
        bne     full
        ; Equal lanes leave carry set.
        lda     overlay_line, x
        sbc     overlay_shown_line, x
        beq     advance
        ; Moving up exposes the tail at the original Y. Moving down
        ; biases Y so the same tail stores clear the leading edge.
        ; A matching CMP leaves carry set for the subtraction.
        cmp     #4
        beq     four
        cmp     #2
        beq     two
        cmp     #$fc                    ; -4
        beq     bottom4
        cmp     #$fe                    ; -2
        bne     full
        beq     bottom2
four:
        tya
        sbc     #12
        tay
bottom4:
        lda     overlay_shown_lane, x
        bne     four3
        jsr     overlay_clear_p2_four
        jmp     advance
four3:
        lda     #0
        jsr     overlay_clear_p3_four
        jmp     advance
two:
        tya
        sbc     #14
        tay
bottom2:
        lda     overlay_shown_lane, x
        bne     two3
        jsr     overlay_clear_p2_two
        jmp     advance
two3:
        lda     #0
        jsr     overlay_clear_p3_two
        jmp     advance
full:
        lda     overlay_shown_lane, x
        bne     full3
        jsr     overlay_clear2
        jmp     advance
full3:
        jsr     overlay_clear3
advance:
        dex
        bpl     retire
        lda     overlay_retained_x
        beq     hide
        lda     overlay_visible_planes
        bne     masks
        jsr     overlay_restore_body
        jmp     masks
hide:
        lda     overlay_visible_planes
        beq     masks
        ldy     #RETAINED_ROW_START
        jsr     overlay_clear2
        lda     overlay_visible_planes
        cmp     #2
        bne     hidden
        jsr     overlay_clear3
hidden:
        lda     #0
        sta     overlay_visible_planes
masks:
        ; Title submits top to bottom. Draw the line 36 mask first.
        ldx     #0
loop:
        lda     overlay_line, x
        cmp     overlay_shown_line, x
        bne     redraw
        cmp     #0
        beq     next
        lda     overlay_shown_lane, x
        cmp     overlay_lane, x
        bne     redraw
        lda     overlay_shown_image, x
        cmp     overlay_image, x
        beq     next
redraw:
        lda     overlay_line, x
        sta     overlay_shown_line, x
        beq     next
        stx     vbi_length
        lda     overlay_image, x
        sta     overlay_shown_image, x
        ; Split the image index into a page and an eight-byte offset.
        ; Add the offset first so its carry reaches the page addition.
        tay
        .repeat 5
        lsr
        .endrepeat
        sta     vbi_source+1
        tya
        asl
        asl
        asl
        clc
        adc     #<SoftSpriteMasks__PIXELS
        sta     vbi_source
        lda     vbi_source+1
        adc     #>SoftSpriteMasks__PIXELS
        sta     vbi_source+1
        lda     overlay_lane, x
        sta     overlay_shown_lane, x
        ; The planner assigns lane 0 or 1. Keep it in carry while X takes the scanline.
        lsr
        lda     overlay_line, x
        tax
        bcs     other
        jsr     overlay_draw2
        jmp     again
other:
        jsr     overlay_draw3
again:
        ldx     vbi_length
next:
        inx
        cpx     #SoftSpriteDriver__SLOT_COUNT
        bne     loop
        overlayPublishList 0
        rts
.endproc

; Coordinated Title or Board publication without a plan restores the original list and retained pixels.
.proc PlayerGraphicsDriver__stopOverlays
        ldx     #SoftSpriteDriver__SLOT_COUNT-1
retire:
        ldy     overlay_shown_line, x
        beq     next
        lda     overlay_shown_lane, x
        bne     other
        jsr     overlay_clear2
        jmp     cleared
other:
        jsr     overlay_clear3
cleared:
        ; Both full clears leave zero in A. Retire only after both banks.
        sta     overlay_shown_line, x
next:
        dex
        bpl     retire
        lda     overlay_visible_planes
        bne     :+
        jsr     overlay_restore_body
:
        overlayPublishList 1
        lda     #0
        sta     overlay_active
        rts
.endproc

; The header tail selected the next scene row. Title already started in VBI.
overlay_header:
        lda     SceneLoader__baseScene
        beq     :+
        jsr     overlay_start
:
        jmp     raster_player_dli_return

; Title starts above its first fixed DLI, so VBI seeds the same chain.
overlay_start:
        lda     overlay_active
        beq     idle
        ldx     overlay_front
        lda     overlay_x2, x
        sta     HW_GTIA_HPOSP2
        lda     overlay_x3, x
        sta     HW_GTIA_HPOSP2+1
        lda     overlay_c2, x
        sta     HW_GTIA_COLPM2
        lda     overlay_c3, x
        sta     HW_GTIA_COLPM2+1
        cpx     overlay_last
        beq     idle
        inx
        rasterInsertOverlays
        jmp     overlay_prefetch
idle:
        rts

; Patch the next interrupt only after the current stores have finished.
; Two immediate loads before WSYNC avoid the late mode-5 fetch window.
overlay_irq:
        lda     #0
        ldy     #0
        sta     HW_ANTIC_WSYNC
        sta     HW_GTIA_HPOSP2
        sty     HW_GTIA_HPOSP2+1
overlay_ink2:
        lda     #0
        sta     HW_GTIA_COLPM2
overlay_ink3:
        lda     #0
        sta     HW_GTIA_COLPM2+1
overlay_current:
        ldx     #0
        cpx     overlay_last
        beq     raster_resume_scene
        inx
        jsr     overlay_prefetch
        jmp     raster_player_dli_return

overlay_prefetch:
        stx     overlay_current+1
        lda     overlay_x2, x
        sta     overlay_irq+1
        lda     overlay_x3, x
        sta     overlay_irq+3
        lda     overlay_c2, x
        sta     overlay_ink2+1
        lda     overlay_c3, x
        sta     overlay_ink3+1
        rts

; Keep the final DLI exit within branch range of overlay_current.
        rasterResumeScene
