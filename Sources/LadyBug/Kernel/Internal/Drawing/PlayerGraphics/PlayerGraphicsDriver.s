;
; PlayerGraphicsDriver.s
; LadyBug
;
; Assigns image planes to hardware players across raster bands.
;
; Ownership: DMA pages, image descriptors and nonoverlapping player assignments.
; Dependencies: image recipes and scene bands.
;

.include "AtariRegisters.inc"

PLAYER_FIRST_LINE = 20
; One block covers the DMA pages, band count and scanline lookup.
PLAYER_BAND_BYTES = PlayerGraphicsDriver__shownBank-PlayerGraphicsDriver__pages
; Emit the two PMBASE page values for player DMA.
.macro playerBasePages
        .byte >(PlayerGraphicsDriver__pixels0-PMG_PLAYER_OFFSET)
        .byte >(PlayerGraphicsDriver__pixels1-PMG_PLAYER_OFFSET)
.endmacro
.assert PlayerGraphicsDriver__bandCount-PlayerGraphicsDriver__pages = PlayerGraphicsDriver__BANK_COUNT, error, "PMG page span"

.segment "CODE"

; X selects the recipe. Leave Y at the descriptor word offset for image_extent.

; Stage the selected plane's color and source pointer in the current object descriptor.
.macro playerStagePlane colors, sourceLow, sourceHigh
        lda     colors,x
        tay
        lda     ColorMap__NTSC,y
        ldy     PlayerGraphicsDriver__objectCount
        sta     PlayerGraphicsDriver__objectColor,y
        tya
        asl
        tay
        lda     sourceLow,x
        sta     PlayerGraphicsDriver__objectSource,y
        lda     sourceHigh,x
        sta     PlayerGraphicsDriver__objectSource+1,y
.endmacro

; Append validated player-plane descriptors for the selected image.
.export PlayerGraphicsDriver__submit
.proc PlayerGraphicsDriver__submit
        frameGuardBankDrawing
        lda     PlayerGraphicsDriver__submit__image
        sec
        ; Normalize the composed image ID, independent of PNG plane IDs.
        sbc     #PLAYER_IMAGE_FIRST
        jcc     frame_fail
        cmp     #PlayerSprites__COUNT
        jcs     frame_fail
        ; X retains the normalized image index through every plane.
        tax
        lda     PlayerSprites__PLANES,x
        jeq     frame_fail
        clc
        adc     PlayerGraphicsDriver__objectCount
        cmp     #(PlayerGraphicsDriver__OBJECT_CAPACITY+1)
        jcs     frame_fail
        lda     PlayerGraphicsDriver__submit__line
        clc
        adc     PlayerGraphicsDriver__firstLine
        ; Wrapped negative content lines enter the hidden upper PMG rows.
        sta     PlayerGraphicsDriver__first
        tay
        lda     PlayerGraphicsDriver__bandOf, y
        sta     PlayerGraphicsDriver__firstBand
        lda     PlayerGraphicsDriver__first
        clc
        adc     PlayerSprites__HEIGHT,x
        bcc     image_end_valid
        ; An exclusive end of 256 fits; larger spans would enter the next player.
        jne     frame_return
image_end_valid:
        tay
        dey
        lda     PlayerGraphicsDriver__bandOf, y
        clc
        adc     #1
        sta     PlayerGraphicsDriver__endBand
        lda     #0
        sta     PlayerGraphicsDriver__plane
image_plane:
        lda     PlayerSprites__FLAGS,x
        and     #PlayerSprites__FREE
        bne     image_find_player
        lda     PlayerGraphicsDriver__plane
        jmp     image_player_selected
image_find_player:
        lda     #0
        sta     PlayerGraphicsDriver__player
image_try_player:
        ldy     #0
image_check_object:
        cpy     PlayerGraphicsDriver__objectCount
        beq     image_free_selected
        lda     PlayerGraphicsDriver__objectPlayer,y
        cmp     PlayerGraphicsDriver__player
        bne     image_next_object
        lda     PlayerGraphicsDriver__firstBand
        cmp     PlayerGraphicsDriver__objectEndBand,y
        bcs     image_next_object
        lda     PlayerGraphicsDriver__objectFirstBand,y
        cmp     PlayerGraphicsDriver__endBand
        bcc     image_player_busy
image_next_object:
        iny
        bne     image_check_object
image_player_busy:
        inc     PlayerGraphicsDriver__player
        lda     PlayerGraphicsDriver__player
image_free_limit:
        cmp     #PlayerGraphicsDriver__PLAYER_COUNT                                      ; SELF MODIFYING CODE
        bcc     image_try_player
        jmp     frame_fail
image_free_selected:
        lda     PlayerGraphicsDriver__player
image_player_selected:
        ldy     PlayerGraphicsDriver__objectCount
        sta     PlayerGraphicsDriver__objectPlayer,y
        lda     PlayerGraphicsDriver__plane
        beq     image_base_x
        lda     PlayerSprites__FLAGS,x
        and     #PlayerSprites__SIDE_BY_SIDE
        beq     image_base_x
        lda     PlayerGraphicsDriver__submit__x
        clc
        adc     #PlayerSprites__WIDTH
        jcs     frame_fail
        jmp     image_screen_x
image_base_x:
        lda     PlayerGraphicsDriver__submit__x
image_screen_x:
        clc
        adc     #RasterEngine__PLAYFIELD_LEFT
        jcs     frame_fail
        sta     PlayerGraphicsDriver__objectX,y
        lda     PlayerGraphicsDriver__firstBand
        sta     PlayerGraphicsDriver__objectFirstBand,y
        lda     PlayerGraphicsDriver__endBand
        sta     PlayerGraphicsDriver__objectEndBand,y
        lda     PlayerGraphicsDriver__plane
        beq     image_primary
        playerStagePlane PlayerSprites__COLOR1, PlayerSprites__LOW1, PlayerSprites__HIGH1
        jmp     image_extent
image_primary:
        playerStagePlane PlayerSprites__COLOR0, PlayerSprites__LOW0, PlayerSprites__HIGH0
image_extent:
        lda     PlayerSprites__HEIGHT,x
        sta     PlayerGraphicsDriver__objectLength,y
        lda     #0
        sta     PlayerGraphicsDriver__objectLength+1,y
        sta     PlayerGraphicsDriver__objectFirst+1,y
        lda     PlayerGraphicsDriver__first
        sta     PlayerGraphicsDriver__objectFirst,y
        inc     PlayerGraphicsDriver__objectCount
        inc     PlayerGraphicsDriver__plane
        lda     PlayerGraphicsDriver__plane
        cmp     PlayerSprites__PLANES,x
        jcc     image_plane
        lda     PlayerSprites__FLAGS,x
        and     #PlayerSprites__BLEND
        beq     image_done
        ldy     PlayerGraphicsDriver__firstBand
        lda     #1
image_blend:
        sta     PlayerGraphicsDriver__submittedBlend, y
        iny
        cpy     PlayerGraphicsDriver__endBand
        bcc     image_blend
image_done:
        rts
.endproc

; One operand limits free allocation, top-row planning and board program reuse.
player_dynamic_limit = PlayerGraphicsDriver__submit::image_free_limit+1

; On dark scene entry, retain the first coincident-plane image and its metadata in both PMG banks.
; The scene reserves P2/P3. Keep their descriptors out of the dynamic held lists.
.export PlayerGraphicsDriver__retain
.proc PlayerGraphicsDriver__retain
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING
        bne     retained_done
        lda     SceneLoader__displayDark
        beq     retained_fail
        lda     PlayerGraphicsDriver__objectCount
        beq     retained_done
        cmp     #PMG_RETAINED_COUNT+1
        bcs     retained_fail
        lda     #PMG_RETAINED_FIRST
        sta     player_dynamic_limit                          ; SELF MODIFYING CODE
        lda     PlayerGraphicsDriver__objectX
        sta     PlayerGraphicsDriver__retainedX
        ldx     #PMG_RETAINED_FIRST
        stx     PlayerGraphicsDriver__objectPlayer
        inx
        stx     PlayerGraphicsDriver__objectPlayer+1
        jsr     PlayerGraphicsDriver__stageInactiveBank::pm_select1
        jsr     PlayerGraphicsDriver__stageInactiveBank::pm_select0
        lda     PlayerGraphicsDriver__objectColor
        sta     overlay_color+5
        sta     HW_GTIA_COLPM2
        lda     #0
        sta     PlayerGraphicsDriver__retained0+RetainedPlayerState::count
        sta     PlayerGraphicsDriver__retained1+RetainedPlayerState::count
        ; A single-plane image leaves P3 blank. Never read a stale second color.
        ldx     PlayerGraphicsDriver__objectCount
        ; Bind the VBI restore operands while DMA is off.
        stx     overlay_retained_planes
        stx     overlay_visible_planes
        ldy     PlayerGraphicsDriver__objectSource
        sty     overlay_source2+1
        ldy     PlayerGraphicsDriver__objectSource+1
        sty     overlay_source2+2
        cpx     #2
        bne     :+
        ldy     PlayerGraphicsDriver__objectSource+2
        sty     overlay_source3+1
        ldy     PlayerGraphicsDriver__objectSource+3
        sty     overlay_source3+2
:
        sta     PlayerGraphicsDriver__objectCount
        dex
        beq     retained_color
        lda     PlayerGraphicsDriver__objectColor+1
retained_color:
        sta     overlay_color+6
        sta     HW_GTIA_COLPM2+1
retained_done:
        rts
retained_fail:
        jmp     frame_fail
.endproc

; Queue retained-image visibility, preserving pending work when rejected.
.export PlayerGraphicsDriver__setRetainedVisible
.proc PlayerGraphicsDriver__setRetainedVisible
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING
        bne     retained_visible_done
        lda     #<HW_GTIA_HPOSP2
        sta     transfer_destination
        lda     #>HW_GTIA_HPOSP2
        sta     transfer_destination+1
        lda     #PMG_RETAINED_COUNT
        jsr     FrameDriver__admitRun
        bcs     retained_visible_done
        lda     PlayerGraphicsDriver__setRetainedVisible__visible
        beq     retained_visible_store
        lda     PlayerGraphicsDriver__retainedX
retained_visible_store:
        sta     overlay_retained_x
        sta     FrameDriver__payload, x
        sta     FrameDriver__payload+1, x
retained_visible_done:
        rts
.endproc

; Assembly-only helper: caller has checked ready and imageState before clearing submissions.
; FrameDriver.beginFrame also uses this entry before opening new preparation.
.proc PlayerGraphicsDriver__clearSubmissions
        lda     #0
        sta     PlayerGraphicsDriver__objectCount
        ldx     #RasterEngine__ROW_COUNT-1
clear_player_blend:
        sta     PlayerGraphicsDriver__submittedBlend, x
        dex
        bpl     clear_player_blend
        rts
.endproc

; Clear the PMG banks and discard retained coverage while DMA is off.
.proc PlayerGraphicsDriver__resetScene
        ; Release P2/P3 for both raster planning and free-player allocation.
        lda     #PlayerGraphicsDriver__PLAYER_COUNT
        sta     player_dynamic_limit                          ; SELF MODIFYING CODE
        lda     #0
        tax
clear:
        .repeat ::PMG_BANK_BYTES/256, page
        sta     PlayerGraphicsDriver__pixels0+page*256,x
        sta     PlayerGraphicsDriver__pixels1+page*256,x
        .endrepeat
        inx
        bne     clear
        sta     overlay_active
        sta     overlay_front
        sta     overlay_retained_planes
        sta     overlay_visible_planes
        sta     overlay_retained_x
        sta     overlay_shown_line
        sta     overlay_shown_line+1
        sta     overlay_shown_line+2
        sta     overlay_shown_line+3
        sta     PlayerGraphicsDriver__retainedX
        sta     PlayerGraphicsDriver__objectCount
        sta     PlayerGraphicsDriver__retained0+RetainedPlayerState::count
        sta     PlayerGraphicsDriver__retained1+RetainedPlayerState::count
        lda     #PLAYER_FIRST_LINE
        sta     PlayerGraphicsDriver__firstLine
        rts
.endproc
