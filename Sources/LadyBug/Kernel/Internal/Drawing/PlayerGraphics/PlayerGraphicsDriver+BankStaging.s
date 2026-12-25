;
; PlayerGraphicsDriver+BankStaging.s
; LadyBug
;
; Loads static images into both PMG banks and updates the inactive bank.
;
; Ownership: bank selection, pixel copies, overlay publication and per-bank coverage.
; Dependencies: DMA pages, validated images, foreground scratch and sealed overlay plan.
;

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
pm_held_player = KernelRegisters__R0
pm_held_first  = KernelRegisters__R2
pm_held_length = KernelRegisters__R4
pm_index       = KernelRegisters__R8
pm_count       = KernelRegisters__R9
pm_page        = KernelRegisters__R10

.segment "CODE"

; Bind bank zero after scene reset and page decoding, with DMA off. Clobbers A and N/Z.
.macro playerBindInitialBank
        lda     PlayerGraphicsDriver__pages
        sta     HW_ANTIC_PMBASE
.endmacro

; VBI only. Select the other bank and its loaded DMA page. Clobbers A/X and N/Z.
.macro playerSwapBank
        .assert PlayerGraphicsDriver__BANK_COUNT = 2, error, "PMG bank toggle requires two banks"
        lda     PlayerGraphicsDriver__shownBank
        eor     #1
        sta     PlayerGraphicsDriver__shownBank
        tax
        lda     PlayerGraphicsDriver__pages, x
        sta     HW_ANTIC_PMBASE
.endmacro

; Foreground only. SoftSpriteDriver validated the image, color and slot in Y.
; Color item zero hides a player. Preserve Y for the slot position and active bit.
.macro playerStageOverlay image, color
        lda     image
        sta     overlay_image,y
        ldx     color
        lda     ColorMap__NTSC,x
        sta     overlay_color+1,y
.endmacro

; Coordinated VBI after transfers. Clobbers A/X/Y, flags and VBI transfer scratch.
; Install a plan or retire the previous one. Live Playfield always has a plan.
.macro playerCommitFrameOverlays publishTop
        .local  no_masks, restore_top, published
        lda     overlay_pending_last
        bmi     no_masks
        jsr     publishTop
        jsr     PlayerGraphicsDriver__commitOverlays
        jmp     published
no_masks:
        lda     overlay_active
        beq     restore_top
        ; Restore P2/P3 defaults before the new top row claims them.
        lda     overlay_retained_x
        sta     HW_GTIA_HPOSP2
        sta     HW_GTIA_HPOSP2+1
        lda     overlay_color+5
        sta     HW_GTIA_COLPM2
        lda     overlay_color+6
        sta     HW_GTIA_COLPM2+1
restore_top:
        jsr     publishTop
        ; Bitmap cleanup can wait until the header is ready.
        lda     overlay_active
        beq     published
        jsr     PlayerGraphicsDriver__stopOverlays
published:
.endmacro

; Scene entry with DMA off. Copy two consecutive P0/P1 strips, one byte per line,
; into both banks. Clobbers A, Y and N/Z.
.macro playerSeedPair pixels, height, firstLine
        ldy     #height-1
:
        lda     pixels,y
        sta     PlayerGraphicsDriver__pixels0+firstLine,y
        sta     PlayerGraphicsDriver__pixels1+firstLine,y
        lda     pixels+height,y
        sta     PlayerGraphicsDriver__pixels0+PlayerGraphicsDriver__BAND_LOOKUP_SIZE+firstLine,y
        sta     PlayerGraphicsDriver__pixels1+PlayerGraphicsDriver__BAND_LOOKUP_SIZE+firstLine,y
        dey
        bpl     :-
.endmacro

; Select retained player fields and leave the old count in X and PMBASE in Y.
.macro playerSelectRetainedBank retained, page
        lda     #<(retained+RetainedPlayerState::players)
        sta     pm_held_player
        lda     #>(retained+RetainedPlayerState::players)
        sta     pm_held_player+1
        lda     #<(retained+RetainedPlayerState::first_lines)
        sta     pm_held_first
        lda     #>(retained+RetainedPlayerState::first_lines)
        sta     pm_held_first+1
        lda     #<(retained+RetainedPlayerState::lengths)
        sta     pm_held_length
        lda     #>(retained+RetainedPlayerState::lengths)
        sta     pm_held_length+1
        ldx     retained+RetainedPlayerState::count
        ldy     page
.endmacro

; Clear old spans and copy submitted player pixels into the inactive PMG bank.
.export PlayerGraphicsDriver__stageInactiveBank
.proc PlayerGraphicsDriver__stageInactiveBank
COPY_GROUP_ROWS = 4
        ; Select full field addresses; held banks need no shared offsets or page.
        lda     PlayerGraphicsDriver__shownBank
        beq     pm_select1
        ; Dark scene setup can select either bank directly while DMA is off.
pm_select0:
        playerSelectRetainedBank PlayerGraphicsDriver__retained0, PlayerGraphicsDriver__pages
        jmp     pm_selected
pm_select1:
        playerSelectRetainedBank PlayerGraphicsDriver__retained1, PlayerGraphicsDriver__pages+1
pm_selected:
        stx     pm_count
        tya
        clc
        adc     #>PMG_PLAYER_OFFSET
        sta     pm_page
        lda     #0
        sta     pm_index
; A zero length byte covers all 256 rows. Clear those in full.
; For an equal-length replacement on the same player, the copy itself
; overwrites the overlap. Clear only the exposed prefix or suffix.
pm_clear_next:
        lda     pm_index
        cmp     pm_count
        beq     pm_copy_start
        tay
        lda     (pm_held_player),y
        clc
        adc     pm_page
        sta     KernelPointers__destination+1
        lda     (pm_held_first),y
        sta     KernelPointers__destination
        lda     (pm_held_length),y
        tax
        beq     full
        cpy     PlayerGraphicsDriver__objectCount
        bcs     full
        lda     (pm_held_player),y
        cmp     PlayerGraphicsDriver__objectPlayer,y
        bne     full
        tya
        asl
        tay
        txa
        cmp     PlayerGraphicsDriver__objectLength,y
        bne     full
        lda     PlayerGraphicsDriver__objectFirst,y
        sec
        sbc     KernelPointers__destination
        beq     covered
        bcc     upward
        cmp     PlayerGraphicsDriver__objectLength,y
        bcs     full
        tax
        bne     full
upward:
        ; A holds the negative displacement. Carry after adding the old
        ; length means the new span ends at or after the old start.
        clc
        adc     PlayerGraphicsDriver__objectLength,y
        bcc     full
        tay
        sta     KernelPointers__source
        txa
        sec
        sbc     KernelPointers__source
        tax
        jmp     partial
full:
        ldy     #0
partial:
        lda     #0
pm_clear_row:
        sta     (KernelPointers__destination),y
        iny
        dex
        bne     pm_clear_row
covered:
        inc     pm_index
        bne     pm_clear_next
pm_copy_start:
        lda     #0
        sta     pm_index
pm_copy_next:
        ldx     pm_index
        cpx     PlayerGraphicsDriver__objectCount
        beq     pm_coverage_count
        txa
        tay
        lda     PlayerGraphicsDriver__objectPlayer,x
        sta     (pm_held_player),y
        clc
        adc     pm_page
        sta     KernelPointers__destination+1
        ; X indexes submitted words, Y indexes compact retained bytes.
        txa
        asl
        tax
        lda     PlayerGraphicsDriver__objectSource,x
        sta     KernelPointers__source
        lda     PlayerGraphicsDriver__objectSource+1,x
        sta     KernelPointers__source+1
        lda     PlayerGraphicsDriver__objectFirst,x
        sta     (pm_held_first),y
        sta     KernelPointers__destination
        lda     PlayerGraphicsDriver__objectLength,x
        sta     (pm_held_length),y
        tay
        and     #(COPY_GROUP_ROWS-1)
        beq     group
        ; Copy the short remainder first, then groups of four.
        tax
remainder:
        dey
        lda     (KernelPointers__source),y
        sta     (KernelPointers__destination),y
        dex
        bne     remainder
        tya
        beq     copied
group:
.repeat COPY_GROUP_ROWS
        dey
        lda     (KernelPointers__source),y
        sta     (KernelPointers__destination),y
.endrepeat
        tya
        bne     group
copied:
        inc     pm_index
        bne     pm_copy_next
pm_coverage_count:
        lda     PlayerGraphicsDriver__objectCount
        ; Record coverage in the same bank that received the pixels.
        ldy     #(RetainedPlayerState::count-RetainedPlayerState::players)
        sta     (pm_held_player),y
        rts
.endproc

; Live Board only. Reuse two matching 16-row spans in the inactive bank.
; Carry set after staging both pixels and raster, clear for general staging.
; X indexes the retained spans. Save it across the raster patch.
.proc PlayerGraphicsDriver__stagePair
HEIGHT = 16
MAX_SHIFT = 4
        lda     PlayerGraphicsDriver__objectCount
        cmp     #2
        bne     general
        ; Validate each complete span before reading pixels. Keep the source
        ; pointers in R0..R3 through patchPair so the copy needs no reload.
        .repeat 2, plane
        ldy     PlayerGraphicsDriver__objectSource+2*plane
        lda     PlayerGraphicsDriver__objectSource+2*plane+1
        sty     KernelRegisters__R0+2*plane
        sta     KernelRegisters__R0+2*plane+1
        cpy     #<PlayerSprites__PIXELS
        sbc     #>PlayerSprites__PIXELS
        bcc     general
        cpy     #<(player_image_rows_end-HEIGHT+1)
        lda     KernelRegisters__R0+2*plane+1
        sbc     #>(player_image_rows_end-HEIGHT+1)
        bcs     general
        .endrepeat
        lda     player_dynamic_limit
        cmp     #PMG_RETAINED_FIRST
        beq     pair
general:
        clc
        rts
pair:
        lda     PlayerGraphicsDriver__objectFirst
        cmp     PlayerGraphicsDriver__objectFirst+2
        bne     miss
        ; Keep the entire pair between the Board header and lower DLI.
        cmp     #42
        bcc     miss
        cmp     #203
        bcs     miss
        lda     PlayerGraphicsDriver__objectLength
        cmp     #HEIGHT
        bne     miss
        cmp     PlayerGraphicsDriver__objectLength+2
        bne     miss
        lda     PlayerGraphicsDriver__objectLength+1
        ora     PlayerGraphicsDriver__objectLength+3
        ora     PlayerGraphicsDriver__objectFirst+1
        ora     PlayerGraphicsDriver__objectFirst+3
        bne     miss
        lda     FrameDriver__shownRaster
        cmp     PlayerGraphicsDriver__shownBank
        bne     miss
        ldx     #0
        cmp     #0
        bne     inspect
        ldx     #(PlayerGraphicsDriver__retained1-PlayerGraphicsDriver__retained0)
inspect:
held = PlayerGraphicsDriver__retained0
        lda     held+RetainedPlayerState::count, x
        cmp     #2
        bne     miss
        lda     held+RetainedPlayerState::players, x
        bne     miss
        lda     held+RetainedPlayerState::players+1, x
        cmp     #1
        bne     miss
        lda     held+RetainedPlayerState::lengths, x
        cmp     #HEIGHT
        bne     miss
        cmp     held+RetainedPlayerState::lengths+1, x
        bne     miss
        lda     held+RetainedPlayerState::first_lines, x
        cmp     held+RetainedPlayerState::first_lines+1, x
        bne     miss
        ; Equal first lines leave carry set. Bias the signed delta into 0..8.
        sbc     PlayerGraphicsDriver__objectFirst
        clc
        adc     #MAX_SHIFT
        cmp     #2*MAX_SHIFT+1
        bcc     near
miss:
        clc
        rts
near:
        stx     pm_index
        jsr     PlayerRasterDriver__patchPair
        bcc     miss
        ldx     pm_index
        ldy     held+RetainedPlayerState::first_lines, x
        lda     PlayerGraphicsDriver__objectFirst
        sta     held+RetainedPlayerState::first_lines, x
        sta     held+RetainedPlayerState::first_lines+1, x
        cpx     #0
        beq     pixels0
        lda     #>PlayerGraphicsDriver__pixels1
        bne     pixels
pixels0:
        lda     #>PlayerGraphicsDriver__pixels0
pixels:
        sta     KernelPointers__destination+1
        clc
        adc     #1
        sta     KernelPointers__source+1
        ; Clear only exposed lines. For upward motion the same line
        ; indices address the suffix by shifting both bases by one height.
        cpy     PlayerGraphicsDriver__objectFirst
        beq     copy
        lda     #0
        bcc     prefix
        lda     #HEIGHT
        sta     KernelPointers__destination
        sta     KernelPointers__source
        lda     #0
suffix:
        dey
        sta     (KernelPointers__destination),y
        sta     (KernelPointers__source),y
        cpy     PlayerGraphicsDriver__objectFirst
        bne     suffix
        beq     copy
prefix:
        sta     KernelPointers__destination
        sta     KernelPointers__source
:
        sta     (KernelPointers__destination),y
        sta     (KernelPointers__source),y
        iny
        cpy     PlayerGraphicsDriver__objectFirst
        bne     :-
copy:
        sty     KernelPointers__destination
        sty     KernelPointers__source
        ldy     #HEIGHT-1
pair_rows:
        .repeat 4
        lda     (KernelRegisters__R0), y
        sta     (KernelPointers__destination), y
        lda     (KernelRegisters__R2), y
        sta     (KernelPointers__source), y
        dey
        .endrepeat
        bpl     pair_rows
        sec
        rts
.endproc
