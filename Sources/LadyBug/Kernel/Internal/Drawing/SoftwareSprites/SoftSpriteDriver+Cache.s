;
; SoftSpriteDriver+Cache.s
; LadyBug
;
; Caches Title poses and four insect species for play.
;
; Ownership: pose lookup and shifted pixels.
; Dependencies: scene cache settings, sprite pixels and foreground scratch.
;

.assert SoftSprites__HEIGHT = SHIFT_ROWS, error, "Sprite cache height"
.assert SoftSprites__ROW_BYTES = SOFT_SPRITE_WIDTH_COLUMNS, error, "Sprite cache row stride"
.assert SoftSprites__SPRITE_BYTES = 16, error, "Pixel selection shifts the image ID by four"
.assert SOFT_SPRITE_POSE_INDEX_SIZE = SoftSprites__COUNT, error, "Pose directory size mismatch"

; Swift8 owns scalar/slot fields; KernelState allocates the larger pixel spans.

; Preparation runs before composition, sharing its existing foreground work.

; Shared zero-page registers for this foreground phase. VBI, DLI and audio use separate scratch.
pixel_source      = KernelRegisters__R0
pixel_destination = KernelRegisters__R2
pixel_image       = KernelRegisters__R4
pixel_position    = KernelRegisters__R5
pixel_slot        = KernelRegisters__R9
pixel_bank_end    = KernelRegisters__R13

; Cache preparation finishes before composition borrows the same 24 bytes.
shift_pixels = KernelScratch__drawing

SHIFT_ROWS       = TileDriver__GLYPH_BYTES
SHIFT_BYTES      = SHIFT_ROWS*SHIFT_COLUMNS
SHIFT_ALIGNMENTS = TILE_PIXELS_PER_COLUMN

; State 0 selects fixed images, 1 requests directory initialization.
CACHE_POSE_BASE = 2
CACHE_POSE_MISSING = $ff
POSES_PER_SPECIES = 12
CACHE_POSE_COUNT = SoftSpriteDriver__SLOT_COUNT * POSES_PER_SPECIES

.assert SOFT_SPRITE_POSE_INDEX_SIZE .mod POSES_PER_SPECIES = 0, error, "Partial species in pose directory"
.assert SOFT_SPRITE_POSE_INDEX_SIZE < 256, error, "Exclusive species end must fit in a byte"

.segment "CODE"

; Board image in X. Return a pose in A with carry clear, or block the frame
; with carry set. Clobbers A/X/Y and foreground pixel scratch, never slots.
.proc cache_lookup
        cpx     #SOFT_SPRITE_POSE_INDEX_SIZE
        bcs     failed
        lda     SoftSpriteDriver__cacheState
        cmp     #1
        bne     prepared
        jsr     cache_clear_directory
        lda     #CACHE_POSE_BASE
        sta     SoftSpriteDriver__cacheState
prepared:
        lda     SoftSpriteDriver__poseIndex,x
        cmp     #CACHE_POSE_MISSING
        bne     found
        lda     SoftSpriteDriver__cacheState
        cmp     #CACHE_POSE_BASE+CACHE_POSE_COUNT
        bcs     failed
        ; Find the first image past the requested species. At most eight banks.
        stx     pixel_position
        lda     #0
next_bank:
        clc
        adc     #POSES_PER_SPECIES
        cmp     pixel_position
        bcc     next_bank
        beq     next_bank
        jsr     cache_generate
        ldx     pixel_position
        lda     SoftSpriteDriver__poseIndex,x
        cmp     #CACHE_POSE_MISSING
        beq     failed
found:
        rts
failed:
        sec
        jmp     frame_fail
.endproc

; A is the exclusive image limit. Generate all four alignments for each
; image in the admitted species. Preserve pixel_position for the lookup.
.proc cache_generate
        sta     pixel_bank_end
        sec
        sbc     #POSES_PER_SPECIES
        sta     pixel_image
cache_next_image:
        ldx     pixel_image
        jsr     cache_select_pixels
        lda     SoftSpriteDriver__cacheState
        sec
        sbc     #CACHE_POSE_BASE
        sta     SoftSpriteDriver__poseIndex,x
        asl     a
        asl     a
        sta     pixel_slot
        ; Four adjacent slots per pose. The low two bits select alignment.
        jsr     cache_expand
        jmp     store
advance:
        ; Shift the previous alignment right by one two-bit pixel in place.
        ldx     #SHIFT_ROWS-1
shift_row:
        lsr     shift_pixels,x
        ror     shift_pixels+SHIFT_ROWS,x
        ror     shift_pixels+2*SHIFT_ROWS,x
        lsr     shift_pixels,x
        ror     shift_pixels+SHIFT_ROWS,x
        ror     shift_pixels+2*SHIFT_ROWS,x
        dex
        bpl     shift_row
store:
        ldx     pixel_slot
        lda     shift_address_low,x
        sta     pixel_destination
        lda     shift_address_high,x
        sta     pixel_destination+1
        jsr     cache_store
        inc     pixel_slot
        lda     pixel_slot
        and     #(SHIFT_ALIGNMENTS-1)
        bne     advance
        inc     SoftSpriteDriver__cacheState
        inc     pixel_image
        lda     pixel_image
        cmp     pixel_bank_end
        bne     cache_next_image
        rts
.endproc

; Expand the canonical rows into three columns with an empty spill column.
.proc cache_expand
        ldy     #0
        ldx     #0
build_row:
        lda     (pixel_source),y
        sta     shift_pixels,x
        iny
        lda     (pixel_source),y
        sta     shift_pixels+SHIFT_ROWS,x
        iny
        lda     #0
        sta     shift_pixels+2*SHIFT_ROWS,x
        inx
        cpx     #SHIFT_ROWS
        bne     build_row
        rts
.endproc

; Store one alignment without consuming the working pixels. Keep the loop
; and the PC after BPL on one page to save 23 cycles per alignment.
.proc cache_store
        ldy     #SHIFT_BYTES-1
cache_store_pixels:
        lda     shift_pixels,y
        sta     (pixel_destination),y
        dey
        bpl     cache_store_pixels
cache_store_done:
.assert (>cache_store_pixels) = (>cache_store_done), lderror, "Cache copy crosses a page"
        rts
.endproc

; Setup only. X is the PNG cell ID. Set pixel_source to base + 16*X.
; Preserve X for the pose directory. Clobber A/Y.
.proc cache_select_pixels
        lda     #0
        sta     pixel_source+1
        txa
        ldy     #4
:
        asl     a
        rol     pixel_source+1
        dey
        bne     :-
        clc
        adc     #<SoftSprites__PIXELS
        sta     pixel_source
        lda     pixel_source+1
        adc     #>SoftSprites__PIXELS
        sta     pixel_source+1
        rts
.endproc

; Title entry before the optional Credit overlay. Skip unmapped images.
.proc SoftSpriteDriver__prepareTitle
        ldx     #CACHE_TITLE_FIRST_IMAGE
next:
        lda     cache_fixed_pose_address_high,x
        beq     skip
        stx     pixel_image
        jsr     cache_prepare_fixed
        ldx     pixel_image
skip:
        inx
        cpx     #CACHE_FIXED_POSE_TABLE_SIZE
        bne     next
        rts
.endproc

; Setup only. Warm a Board species or prepare Instruction image 0.
.export SoftSpriteDriver__prepare
.proc SoftSpriteDriver__prepare
        ldx     SoftSpriteDriver__prepare__image
        lda     SoftSpriteDriver__cacheState
        jne     cache_lookup
        ; Only Instruction prepares a single fixed image. Title owns its whole set.
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__INSTRUCTION
        bne     invalid
        txa
        bne     invalid
        lda     #>SoftSpriteDriver__cachePixels2
        ldy     #<SoftSpriteDriver__cachePixels2
        jmp     cache_store_fixed
invalid:
        jmp     frame_fail
.endproc

; Title supplies a valid image in X and its destination high byte in A.
.proc cache_prepare_fixed
        ldy     cache_fixed_pose_address_low,x
        ; Fall through to the shared fixed-image conversion.
.endproc

; X selects the source image, A/Y the destination high/low. Preserve pixel_image.
.proc cache_store_fixed
        sta     pixel_destination+1
        sty     pixel_destination
        jsr     cache_select_pixels
        jsr     cache_expand
        jmp     cache_store
.endproc

; Clear the pose directory in two equal halves, two bytes per iteration.
.proc cache_clear_directory
        ldy     #0
        lda     #CACHE_POSE_MISSING
:
        sta     SoftSpriteDriver__poseIndex,y
        sta     SoftSpriteDriver__poseIndex+SOFT_SPRITE_POSE_INDEX_SIZE/2,y
        iny
        cpy     #SOFT_SPRITE_POSE_INDEX_SIZE/2
        bne     :-
        rts
.endproc

; Pose-address tables resolve the relocatable prepared-pixel spans.

.segment "RODATA"

; Emit the selected address byte of each shifted-image cache slot across all spans.
.macro softCacheSlotAddresses selectByte
        .repeat SOFT_SPRITE_CACHE_SPANS, bank
            .assert .ident(.sprintf("SOFT_SPRITE_CACHE_PIXELS%d_BYTES", bank)) .mod SHIFT_BYTES = 0, error, "Partial shifted image in cache"
            .repeat .ident(.sprintf("SOFT_SPRITE_CACHE_PIXELS%d_BYTES", bank))/SHIFT_BYTES, pose
                .byte selectByte(.ident(.sprintf("SoftSpriteDriver__cachePixels%d", bank))+pose*SHIFT_BYTES)
            .endrepeat
        .endrepeat
.endmacro

shift_address_low:
        softCacheSlotAddresses <
shift_address_high:
        softCacheSlotAddresses >
shift_address_end:
.assert shift_address_high-shift_address_low = CACHE_POSE_COUNT*SHIFT_ALIGNMENTS, error, "Pose capacity mismatch"
.assert shift_address_end-shift_address_high = shift_address_high-shift_address_low, error, "Pose table size mismatch"
