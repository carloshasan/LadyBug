;
; SoftSpriteDriver+Submission.s
; LadyBug
;
; Submits software sprites to the open frame.
;
; Ownership: slot checks, pixel alignment and activation.
; Dependencies: scene image bindings, sprite cache and frame drawing guard.
;

; Foreground scratch after cache lookup returns.
soft_slot_alignment = KernelRegisters__R5
; An eight-pixel sprite occupies two full columns before shifting.
SPRITE_X_LIMIT = (TILE_ROW_COLUMNS-SOFT_SPRITE_WIDTH_COLUMNS)*TILE_PIXELS_PER_COLUMN+1

.segment "CODE"

; Both foreground queue entries supply A=0. The overlay sorter and Easter egg
; boundary check read every Y before filtering inactive slots. X and pixel
; bindings are read only for submitted slots. Preserve A/X/Y and flags.
.proc SoftSpriteDriver__clearSubmissions
        sta     SoftSpriteDriver__state+SoftSpriteState::active
        .repeat ::SoftSpriteDriver__SLOT_COUNT, slot
        sta     SoftSpriteDriver__state+SoftSpriteState::y_positions+slot
        .endrepeat
        rts
.endproc

; Validate and submit one software-image slot to the open frame.
.export SoftSpriteDriver__submit
; Root-qualified shared exits let long-branch macros retain in-range short branches.
.proc SoftSpriteDriver__submit
        frameGuardQueueDrawing ::frame_return
        cmp     #FrameDriver__State__BUILDING
        jne     ::frame_fail
        lda     SoftSpriteDriver__submit__overlay
        cmp     #GraphicsDriver__Color__COUNT
        jcs     ::frame_fail
        lda     SoftSpriteDriver__submit__slot
        cmp     #SoftSpriteDriver__SLOT_COUNT
        jcs     ::frame_fail
        lda     SoftSpriteDriver__submit__x
        cmp     #SPRITE_X_LIMIT
        jcs     ::frame_fail
        lda     SoftSpriteDriver__submit__y
        cmp     SoftSpriteDriver__yLimit
        jcs     ::frame_fail
        lda     SoftSpriteDriver__cacheState
        beq     slot_aligned
        ldx     SoftSpriteDriver__submit__image
        jsr     cache_lookup
        jcs     ::frame_return
        asl     a
        asl     a
        sta     soft_slot_alignment
        lda     SoftSpriteDriver__submit__x
        and     #(TILE_PIXELS_PER_COLUMN-1)
        ora     soft_slot_alignment
        tax
        ldy     SoftSpriteDriver__submit__slot
        lda     shift_address_low,x
        sta     SoftSpriteDriver__selectedPixelLow,y
        lda     shift_address_high,x
        sta     SoftSpriteDriver__selectedPixelHigh,y
        jmp     slot_position
slot_aligned:
        lda     SoftSpriteDriver__submit__x
        and     #(TILE_PIXELS_PER_COLUMN-1)
        jne     ::frame_fail
        lda     SoftSpriteDriver__submit__image
        cmp     #CACHE_FIXED_POSE_TABLE_SIZE
        jcs     ::frame_fail
        tax
        lda     cache_fixed_pose_address_high,x
        jeq     ::frame_fail
        ldy     SoftSpriteDriver__submit__slot
        sta     SoftSpriteDriver__selectedPixelHigh,y
        lda     cache_fixed_pose_address_low,x
        sta     SoftSpriteDriver__selectedPixelLow,y
slot_position:
        ; Both paths retain the validated slot in Y.
        playerStageOverlay SoftSpriteDriver__submit__image, SoftSpriteDriver__submit__overlay
        lda     SoftSpriteDriver__submit__x
        sta     SoftSpriteDriver__state+SoftSpriteState::x_positions, y
        lda     SoftSpriteDriver__submit__y
        sta     SoftSpriteDriver__state+SoftSpriteState::y_positions, y
        lda     SoftSpriteDriver__SLOT_MASKS,y
        ora     SoftSpriteDriver__state+SoftSpriteState::active
        sta     SoftSpriteDriver__state+SoftSpriteState::active
        rts
.endproc
