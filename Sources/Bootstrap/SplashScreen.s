;
; SplashScreen.s
; LadyBug
;
; Reference Fuji, timed CPU rainbow before game expansion.
;
; Ownership: splash decompression, display setup and timed CPU-driven color animation.
; Dependencies: Bootstrap entry with IRQ/NMI/DMA disabled, shared ZX02 decoder,
; Atari register definitions and embedded splash assets; no OS calls.
;
; ANTIC E inks: 0 black, 1 Fuji rainbow, 2 white ATARI/slogan.
; Interrupts remain disabled throughout; showSplash returns with DMA off for unpacking.
;

.include "AtariRegisters.inc"

.import zx02_decode
.importzp zx02_source, zx02_destination

SPLASH_FRAME_COUNT  = 240
SPLASH_BITMAP       = $c000
SPLASH_TOP_END      = SPLASH_BITMAP+4040
SPLASH_BOTTOM       = $e000
SPLASH_DISPLAY_LIST = $ee38

.segment "BOOTSTRAP"

; Public API - Show the splash with IRQ/NMI/DMA disabled; return with DMA disabled.
.export showSplash
.proc showSplash
        lda     #<splash_packed
        sta     zx02_source
        lda     #>splash_packed
        sta     zx02_source+1
        lda     #<SPLASH_BITMAP
        sta     zx02_destination
        lda     #>SPLASH_BITMAP
        sta     zx02_destination+1
        jsr     zx02_decode
        lda     #<splash_bottom_packed
        sta     zx02_source
        lda     #>splash_bottom_packed
        sta     zx02_source+1
        lda     #<SPLASH_BOTTOM
        sta     zx02_destination
        lda     #>SPLASH_BOTTOM
        sta     zx02_destination+1
        jsr     zx02_decode

        ; Discard the loader's graphics state; interrupts stay disabled throughout.
        lda     #0
        sta     HW_GTIA_PRIOR
        sta     HW_GTIA_GRACTL
        sta     HW_GTIA_COLBK
        sta     HW_GTIA_COLPF2
        sta     splash_phase
        ldx     #4
clear_players:
        sta     HW_GTIA_GRAFP0,x
        dex
        bpl     clear_players
        lda     #$0e
        sta     HW_GTIA_COLPF1
        lda     #<SPLASH_DISPLAY_LIST
        sta     HW_ANTIC_DLISTL
        lda     #>SPLASH_DISPLAY_LIST
        sta     HW_ANTIC_DLISTH
        jsr     wait_for_blank
        lda     #$22
        sta     HW_ANTIC_DMACTL
        lda     #SPLASH_FRAME_COUNT
        sta     splash_frames                   ; Four seconds at 60 Hz; NTSC target.

frame_start:
        ; Observe the transition into scanline 30, then align color to line 32.
wait_before_display:
        lda     HW_ANTIC_VCOUNT
        cmp     #14
        bne     wait_before_display
wait_display_edge:
        lda     HW_ANTIC_VCOUNT
        cmp     #15
        bne     wait_display_edge
        sta     HW_ANTIC_WSYNC                  ; Start preparing row 0 on scanline 31.
        lda     splash_phase
        lsr     a
        lsr     a                               ; Advance the rainbow once every four refreshes.
        tax
        ldy     #192
draw_row:
        lda     splash_colors,x
        sta     HW_ANTIC_WSYNC
        sta     HW_GTIA_COLPF0                  ; Only Fuji ink changes; black/white stay fixed.
        inx
        txa
        and     #(splash_colors_end-splash_colors-1)
        tax
        dey
        bne     draw_row
        inc     splash_phase
        dec     splash_frames
        bne     frame_start

        ; Release the display during blanking before normal unpacking resumes.
        jsr     wait_for_blank
        lda     #0
        sta     HW_ANTIC_DMACTL
        sta     HW_GTIA_COLPF2
        rts

        ; Return once ANTIC reaches the bottom blanking interval.
wait_for_blank:
        lda     HW_ANTIC_VCOUNT
        cmp     #124
        bcc     wait_for_blank
        rts
.endproc

; Private state - Frame countdown and color-wave phase.
splash_frames:
        .byte   0
splash_phase:
        .byte   0

; Display data - A power-of-two color wave, wrapped once per scanline.
splash_colors:
        .byte   $b0, $b4, $b8, $bc, $be, $bc, $b8, $b4, $c0, $c4, $c8, $cc, $ce, $cc, $c8, $c4
        .byte   $e0, $e4, $e8, $ec, $ee, $ec, $e8, $e4, $10, $14, $18, $1c, $1e, $1c, $18, $14
        .byte   $20, $24, $28, $2c, $2e, $2c, $28, $24, $40, $44, $48, $4c, $4e, $4c, $48, $44
        .byte   $60, $64, $68, $6c, $6e, $6c, $68, $64, $80, $84, $88, $8c, $8e, $8c, $88, $84
splash_colors_end:
.assert splash_colors_end-splash_colors = 64, error, "Color wave must have 64 entries"
.assert SPLASH_TOP_END <= SPLASH_BITMAP+$1000, error, "Top bitmap crosses ANTIC 4 KB boundary"
.assert SPLASH_DISPLAY_LIST <= SPLASH_BOTTOM+$1000, error, "Bottom bitmap crosses ANTIC 4 KB boundary"

; Packed artwork - Top bitmap, followed by the bottom bitmap and display list.
splash_packed:
        .byte   $2a, $00, $97, $01, $ff, $d7, $01, $ff, $d7, $01, $ff, $d7, $01, $ff, $d7, $4f
        .byte   $ff, $ce, $3f, $01, $54, $55, $55, $15, $40, $ee, $5f, $4f, $ff, $5f, $4f, $ff
        .byte   $5f, $01, $5f, $4f, $ff, $0a, $05, $0f, $50, $b9, $7f, $4f, $fc, $28, $15, $3e
        .byte   $54, $bc, $20, $50, $05, $ae, $f0, $55, $a0, $55, $af, $ac, $38, $01, $2a, $40
        .byte   $e0, $40, $82, $01, $bb, $83, $05, $83, $50, $ea, $80, $15, $20, $00, $00, $0a
        .byte   $54, $ea, $0e, $55, $0a, $55, $bf, $00, $01, $54, $a0, $15, $0a, $40, $be, $0f
        .byte   $05, $77, $31, $f5, $41, $55, $4e, $5d, $9f, $8d, $97, $4f, $0f, $55, $b0, $01
        .byte   $b8, $3e, $40, $82, $15, $0d, $40, $17, $5f, $f1, $a5, $8c, $2d, $4f, $5e, $b0
        .byte   $4f, $c2, $00, $82, $00, $ba, $c3, $54, $82, $15, $aa, $0e, $50, $0a, $05, $ea
        .byte   $0e, $40, $0a, $01, $a8, $38, $00, $3f, $00, $c2, $54, $a0, $15, $fd, $aa, $aa
        .byte   $00

splash_bottom_packed:
        .byte   $3a, $00, $34, $05, $55, $50, $15, $23, $55, $55, $d6, $01, $a4, $4e, $2a, $00
        .byte   $0f, $00, $b0, $50, $e5, $17, $93, $01, $ba, $d7, $01, $ff, $cc, $02, $80, $aa
        .byte   $92, $08, $0d, $00, $2a, $00, $0a, $a0, $6e, $4f, $51, $38, $4f, $11, $43, $08
        .byte   $a0, $7a, $4f, $23, $2a, $a8, $50, $08, $4f, $2b, $a8, $fc, $3f, $aa, $c0, $00
        .byte   $28, $00, $2b, $02, $f0, $00, $fe, $55, $dc, $04, $09, $84, $8a, $4f, $bb, $0a
        .byte   $2a, $bb, $23, $a8, $2a, $52, $08, $4f, $ff, $67, $df, $f1, $02, $05, $44, $80
        .byte   $09, $4e, $4f, $a0, $02, $af, $c8, $0a, $a8, $fb, $23, $a0, $0a, $50, $08, $4e
        .byte   $2a, $af, $c8, $aa, $a0, $fb, $55, $3e, $44, $09, $43, $4e, $80, $e8, $20, $0a
        .byte   $a0, $54, $09, $4e, $2b, $00, $e2, $2b, $2a, $80, $f9, $5e, $4a, $4f, $88, $80
        .byte   $02, $d4, $08, $4f, $eb, $23, $02, $a8, $e8, $20, $2a, $a8, $54, $09, $4f, $ea
        .byte   $22, $00, $aa, $ae, $d5, $04, $44, $5e, $09, $53, $4f, $4f, $ad, $3a, $01, $ed
        .byte   $7f, $4f, $fc, $cc, $02, $a0, $80, $8c, $80, $22, $88, $82, $08, $a2, $20, $28
        .byte   $0a, $02, $f8, $08, $08, $a0, $82, $90, $38, $28, $31, $8a, $88, $2a, $24, $16
        .byte   $20, $8a, $4f, $fc, $31, $08, $22, $11, $09, $0d, $0e, $9e, $82, $a4, $ee, $8d
        .byte   $a8, $2a, $e4, $e8, $4f, $08, $28, $cb, $2a, $20, $82, $e6, $14, $2d, $06, $4e
        .byte   $8c, $20, $80, $20, $02, $02, $ea, $47, $34, $a8, $b1, $23, $45, $ee, $a9, $b2
        .byte   $e6, $06, $22, $8e, $0a, $80, $e5, $01, $ff, $f5, $01, $ff, $f5, $01, $ff, $f5
        .byte   $01, $ff, $f5, $01, $ff, $f0, $70, $8a, $3a, $4e, $00, $c0, $0e, $bd, $0b, $cc
        .byte   $e0, $ee, $36, $41, $38, $ee, $aa, $a8
