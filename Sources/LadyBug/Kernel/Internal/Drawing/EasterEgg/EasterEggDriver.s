;
; EasterEggDriver.s
; LadyBug
;
; Draws the title Easter egg with green players and white playfield pixels.
;
; Ownership: background restoration, glyph selection and fixed player positions.
; Dependencies: StartupPatchDriver, scene decoder, tile and player state. Foreground only.
; Approved exception: feature-only descriptor configuration stays in this driver.
;

EGG_PMG_FIRST = 100
EGG_GLYPH_FIRST = 44
EGG_LOGO_FIRST_ROW = 4
EGG_LOGO_OFFSET = EGG_LOGO_FIRST_ROW*TILE_ROW_COLUMNS
EGG_STRIPS = 4
EGG_HALF_CELL = TILE_PIXELS_PER_COLUMN/2
EGG_PAL_FRAMES = 4
EGG_UPPER_BYTES = 2
EGG_ROW_BYTES = 8
.assert EGG_STRIPS <= PlayerGraphicsDriver__OBJECT_CAPACITY, error, "Easter egg descriptor capacity"
.assert EGG_STRIPS*EGG_HEIGHT = 256, error, "One PMG pose per page"

EGG_LOGO_ROWS = 4
EGG_LOGO_BYTES = EGG_LOGO_ROWS*TILE_ROW_COLUMNS
egg_green      = SoftSpriteDriver__cachePixels4
egg_white      = egg_green+EGG_PLANE_BYTES
egg_background = egg_white+EGG_PLANE_BYTES

.assert egg_background+EGG_LOGO_BYTES <= SoftSpriteDriver__cachePixels4+SOFT_SPRITE_CACHE_PIXELS4_BYTES, lderror, "Title cache borrow"

; Only Title images may use these cached player rows.
player_cached_rows_first = egg_green
player_cached_rows_end = egg_white
PLAYER_CACHED_ROWS_SCENE = GraphicsDriver__Scene__TITLE
.assert player_cached_rows_first >= player_image_rows_end, lderror, "Cached player rows must follow the canonical pool"

; Tile calls can overwrite these registers after the eight rows are ready.
egg_source = KernelRegisters__R0
egg_nibble = KernelRegisters__R2
egg_any    = KernelRegisters__R3

egg_work        = KernelScratch__drawing
egg_part        = egg_work
egg_local       = egg_work+1
egg_width_cells = egg_work+2
egg_left        = egg_work+3

.segment "CODE"

; On dark Title entry, borrow cachePixels4, save four logo rows and initialize the glyph pool.
; Return the pose interval in A, measured in refreshes.
.export EasterEggDriver__prepare
.proc EasterEggDriver__prepare
        lda     #<egg_data
        sta     zx02_source
        lda     #>egg_data
        sta     zx02_source+1
        lda     #<egg_green
        sta     zx02_destination
        lda     #>egg_green
        sta     zx02_destination+1
        jsr     zx02_decode
        ldx     #EGG_LOGO_BYTES
egg_copy_background:
        dex
        lda     TileDriver__state+TileState::map+EGG_LOGO_OFFSET,x
        sta     egg_background,x
        txa
        bne     egg_copy_background
        jsr     egg_initialize_glyph_pool
        ; Four PAL or five NTSC refreshes per coordinated frame.
        jsr     StartupPatchDriver__videoStandard
        cmp     #1
        lda     #EGG_PAL_FRAMES
        adc     #0
        rts
.endproc

; Open Title frame only. The pixel x coordinate must be even and in 0..126.
; Restore only glyphs 44..79 used by the Easter egg. Preserve all four insect slots.
.export EasterEggDriver__draw
.proc EasterEggDriver__draw
        frameAdmitEasterEgg
        jsr     PlayerGraphicsDriver__clearSubmissions
        jsr     egg_submit_green_players
        lda     #0
        sta     egg_part
        sta     TileDriver__draw__band
        lda     EasterEggDriver__draw__column
        lsr
        lsr
        sta     egg_left
        ldy     #0
egg_next_part:
        ldx     egg_part
        lda     EasterEggDriver__draw__column
        and     #EGG_HALF_CELL
        cmp     #EGG_HALF_CELL
        lda     egg_width,x
        adc     #0
        sta     egg_width_cells
        txa
        clc
        adc     #EGG_LOGO_FIRST_ROW
        sta     TileDriver__draw__row
        ldx     #0
; X is the screen column, Y the linear offset in the saved logo.
; An unsigned subtraction excludes both sides of the moving rectangle.
egg_next_cell:
        txa
        sec
        sbc     egg_left
        cmp     egg_width_cells
        bcc     egg_paint
egg_uncovered:
        lda     TileDriver__state+TileState::map+EGG_LOGO_OFFSET,y
        and     #TILE_GLYPH_MASK
        cmp     #EGG_GLYPH_FIRST
        bcc     egg_advance
        cmp     #SOFT_SPRITE_FIRST_GLYPH
        bcs     egg_advance
        stx     TileDriver__draw__column
        sty     egg_local
        lda     egg_background,y
        sta     TileDriver__draw__code
        jsr     TileDriver__set
egg_tile_done:
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        beq     done
        ldy     egg_local
        ldx     TileDriver__draw__column
egg_advance:
        iny
        inx
        cpx     #TILE_ROW_COLUMNS
        bne     egg_next_cell
        inc     egg_part
        lda     egg_part
        cmp     #EGG_LOGO_ROWS
        bne     egg_next_part
done:   rts
; Each pose is one page of eight-byte scanlines. A two-pixel shift
; joins the previous low nibble to the current high nibble.
egg_paint:
        sta     egg_local
        stx     TileDriver__draw__column
        tya
        pha
        lda     egg_part
        lsr
        ror     a
        ror     a
        ora     egg_local
        clc
        adc     #<(egg_white-1)
        sta     egg_source
        lda     #>(egg_white-1)
        adc     EasterEggDriver__draw__pose
        sta     egg_source+1
        lda     #0
        sta     egg_any
        tax
        ldy     #0
egg_next_pixel:
        lda     EasterEggDriver__draw__column
        and     #EGG_HALF_CELL
        beq     egg_aligned
        lda     egg_local
        beq     :+
        lda     (egg_source),y
        asl
        asl
        asl
        asl
:
        sta     egg_nibble
        iny
        lda     egg_local
        cmp     #EGG_ROW_BYTES
        beq     egg_tail
        lda     (egg_source),y
        lsr
        lsr
        lsr
        lsr
        ora     egg_nibble
        jmp     egg_white_ready
egg_tail:
        lda     egg_nibble
        jmp     egg_white_ready
egg_aligned:
        iny
        lda     (egg_source),y
egg_white_ready:
        ; White ink (10) covers both bits of its pixel. Transparent pairs stay clear.
        sta     TileDriver__glyphScratch,x
        lsr
        ora     TileDriver__glyphScratch,x
        sta     TileDriver__glyphScratch+1,x
        inx
        ora     egg_any
        sta     egg_any
        inx
        tya
        clc
        adc     #EGG_ROW_BYTES-1
        tay
        cpx     #2*.sizeof(TileState::composed)
        bne     egg_next_pixel
        pla
        tay
        ldx     TileDriver__draw__column
        lda     egg_any
        jeq     egg_uncovered
        lda     egg_background,y
        sta     TileDriver__draw__code
        sty     egg_local
        lda     #TILE_PF3_FLAG
        jsr     TileDriver__replaceGlyph
        jmp     egg_tile_done
.endproc

; All poses have white ink only in the first two columns above the feet.
; Shifted poses include one additional cell for the trailing nibble.
.segment "RODATA"
egg_width: .byte EGG_UPPER_BYTES,EGG_UPPER_BYTES,EGG_UPPER_BYTES,EGG_ROW_BYTES

; Feature-private setup helpers share ordinary CODE with prepare/draw.
.segment "CODE"

; Private helper: dark Title entry only; initialize the existing free-code
; list to idle glyphs 44..79, disjoint from logo 0..40 and insect banks 80..127.
.proc egg_initialize_glyph_pool
        tileInitializeGlyphPool EGG_GLYPH_FIRST, SOFT_SPRITE_FIRST_GLYPH-EGG_GLYPH_FIRST
        rts
.endproc

; An admitted Easter egg replaces the entire queue. Each strip emits one
; descriptor in P0..P3 order. X indexes both, Y indexes the word fields.
; The draw arguments stay live throughout this leaf. Clobbers A/X/Y and flags.
.proc egg_submit_green_players
        ldx     #0
egg_next_strip:
        txa
        asl
        asl
        asl
        clc
        adc     EasterEggDriver__draw__column
        clc
        adc     #RasterEngine__PLAYFIELD_LEFT
        sta     PlayerGraphicsDriver__objectX,x
        txa
        sta     PlayerGraphicsDriver__objectPlayer,x
        lda     ColorMap__NTSC+GraphicsDriver__Color__GREEN
        sta     PlayerGraphicsDriver__objectColor,x
        lda     #0
        sta     PlayerGraphicsDriver__objectFirstBand,x
        lda     #1
        sta     PlayerGraphicsDriver__objectEndBand,x
        txa
        asl
        tay
        lda     #0
        sta     PlayerGraphicsDriver__objectFirst+1,y
        sta     PlayerGraphicsDriver__objectLength+1,y
        lda     #EGG_PMG_FIRST
        sta     PlayerGraphicsDriver__objectFirst,y
        lda     #EGG_HEIGHT
        sta     PlayerGraphicsDriver__objectLength,y
        txa
        lsr
        ror     a
        ror     a
        clc
        adc     #<egg_green
        sta     PlayerGraphicsDriver__objectSource,y
        lda     #>egg_green
        adc     EasterEggDriver__draw__pose
        sta     PlayerGraphicsDriver__objectSource+1,y
        inx
        cpx     #EGG_STRIPS
        bne     egg_next_strip
        stx     PlayerGraphicsDriver__objectCount
        rts
.endproc
