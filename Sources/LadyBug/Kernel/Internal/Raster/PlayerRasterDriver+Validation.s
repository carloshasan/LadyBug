;
; PlayerRasterDriver+Validation.s
; LadyBug
;
; Checks player descriptors and finds the first and last nonzero bitmap rows.
;
; Ownership: span validation and rejection of invalid descriptors.
; Dependencies: player descriptors, row bounds and shared foreground registers.
;

; Kernel registers: local views of the shared 16-byte foreground workspace.
; This leaf scan borrows bytes 12..14; no nested borrower or VBI/DLI/audio may use them.
; Length is a word; position holds an extent/address low byte during validation/scans.
extent_length   = KernelRegisters__R12
extent_position = KernelRegisters__R14

; Validate one bounded descriptor/extent operation; all scratch dies on return.
; X remains the descriptor index; Y is its word offset or a validated ROM offset.
.segment "CODE"

; Validate submitted player spans and find their first/last nonzero bitmap rows.
.export PlayerRasterDriver__prepare
.proc PlayerRasterDriver__prepare
        lda     PlayerGraphicsDriver__objectCount
        cmp     #PlayerGraphicsDriver__OBJECT_CAPACITY+1
        bcs     row_extent_failed
        ldx     #0
row_extent_next:
        cpx     PlayerGraphicsDriver__objectCount
        bcc     :+
        rts
:
        lda     #0
        sta     PlayerRasterDriver__planeDrawn, x
        txa
        asl
        tay
        ; The last row offset (length - 1) fits a byte exactly for lengths
        ; 1..256. Preserve the full word for the source bounds check.
        lda     PlayerGraphicsDriver__objectLength,y
        sta     extent_length
        sec
        sbc     #1
        sta     extent_position
        lda     PlayerGraphicsDriver__objectLength+1,y
        sta     extent_length+1
        sbc     #0
        bne     row_extent_failed
        ; Both first and last rows must stay in the same player page.
        lda     PlayerGraphicsDriver__objectFirst+1,y
        bne     row_extent_failed
        lda     PlayerGraphicsDriver__objectFirst,y
        clc
        adc     extent_position
        bcs     row_extent_failed
        lda     PlayerGraphicsDriver__objectPlayer,x
        cmp     #PlayerGraphicsDriver__PLAYER_COUNT
        bcc     row_extent_player_valid
row_extent_failed:
        jmp     ::frame_fail
row_extent_player_valid:
        ; Validate the entire immutable source span before reading any byte.
        lda     PlayerGraphicsDriver__objectSource,y
        sta     KernelPointers__source
        lda     PlayerGraphicsDriver__objectSource+1,y
        sta     KernelPointers__source+1
        cmp     #>PlayerSprites__PIXELS
        bcc     row_extent_failed
        bne     row_extent_source_first_valid
        lda     KernelPointers__source
        cmp     #<PlayerSprites__PIXELS
        bcc     row_extent_failed
row_extent_source_first_valid:
        lda     KernelPointers__source
        clc
        adc     extent_length
        sta     extent_position
        lda     KernelPointers__source+1
        adc     extent_length+1
        bcs     row_extent_failed
        cmp     #>player_image_rows_end
        bcc     row_extent_source_valid
        beq     :+
        jmp     row_extent_cached_source
:
        lda     extent_position
        cmp     #<player_image_rows_end
        bcc     row_extent_source_valid
        bne     row_extent_failed
row_extent_source_valid:
        lda     PlayerGraphicsDriver__objectFirst,y
        sta     extent_position
        ldy     #0
row_extent_first:
        lda     (KernelPointers__source),y
        bne     row_extent_found
        iny
        cpy     extent_length
        bne     row_extent_first
        beq     row_extent_advance
row_extent_found:
        tya
        clc
        adc     extent_position
        sta     PlayerRasterDriver__planeFirstDrawn, x
        frameRecordOccupiedLine
        ; The immutable span contains the byte just found, so this reverse scan
        ; necessarily terminates within the same validated 1...256-byte span.
        ldy     extent_length
        dey
row_extent_last:
        lda     (KernelPointers__source),y
        bne     row_extent_last_found
        dey
        jmp     row_extent_last
row_extent_last_found:
        tya
        clc
        adc     extent_position
        sta     PlayerRasterDriver__planeLastDrawn, x
        lda     #1
        sta     PlayerRasterDriver__planeDrawn, x
row_extent_advance:
        inx
        jmp     row_extent_next

; Local helper: A=end high, extent_position=end low; source and length were
; already validated as a non-wrapping span. Admit only the configured cached region and scene.
row_extent_cached_source:
        cmp     #>player_cached_rows_end
        bcc     cached_source_upper_valid
        bne     cached_source_failed
        lda     extent_position
        cmp     #<player_cached_rows_end
        bcc     cached_source_upper_valid
        bne     cached_source_failed
cached_source_upper_valid:
        lda     SceneLoader__baseScene
        cmp     #PLAYER_CACHED_ROWS_SCENE
        bne     cached_source_failed
        lda     KernelPointers__source+1
        cmp     #>player_cached_rows_first
        bcc     cached_source_failed
        bne     cached_source_valid
        lda     KernelPointers__source
        cmp     #<player_cached_rows_first
        bcc     cached_source_failed
cached_source_valid:
        jmp     row_extent_source_valid
cached_source_failed:
        jmp     row_extent_failed
.endproc
