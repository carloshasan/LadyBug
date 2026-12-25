;
; SceneRaster.inc
; LadyBug
;
; Packages raster programs for each scene.
;
; Ownership: bank templates and color operand offsets.
; Dependencies: SceneEncoding.inc, RasterEngine layouts and Atari registers.
;
; Assemble each bank once for compression. Measure the same template in the final pass
; to place the color offsets after both compressed banks.
;

; Package both raster banks and append their shared color-operand offsets.
.macro sceneRasterBanks name, body, origin, size
        .repeat 2, bank
            sceneBlock .ident(.sprintf("%s%d", .string(name), bank)), .ident(.sprintf("raster_bank_%d", bank))+(origin), size, {body bank}
        .endrepeat
.ifndef LADYBUG_SCENE_SOURCE_PASS
        .word 0
        .pushseg
        .segment "RASTER_LAYOUT"
        raster_start .set *-raster_layout_origin-(origin)
        body 0
        .popseg
        .byte 0
.endif
.endmacro

.pushseg
.segment "RASTER_LAYOUT"
raster_layout_origin:
.popseg

; Load an immediate palette index and record its operand offset for color patching.
.macro rasterColorLoad instruction, color
        .assert (color) >= 0 .and (color) < GraphicsDriver__Color__COUNT, error, "Invalid color"
        instruction #color
.ifndef LADYBUG_SCENE_SOURCE_PASS
        .local offset
        offset = *-raster_layout_origin-raster_start-1
        .assert offset > 0 .and offset < 256, error, "Invalid color offset"
        .pushseg
        .segment "SCENE_RODATA"
        .byte offset
        .popseg
.endif
.endmacro

RASTER_SINGLE_BYTES = RasterEngine__ROW_WRITE_BYTES+RasterEngine__ROW_STORE_BYTES

; Jump into the active write slots for this bank and row.
.macro rasterRowStart bank, part, span
        .local target
        target = .ident(.sprintf("raster_own_tail_%d_%d", bank, part))-(span)
        jmp     target
.endmacro

; Jump to the player tail and reserve the row trailer.
.macro rasterRowEnd bank, part
        .local target
        target = .ident(.sprintf("raster_player_tail_%d_%d", bank, part))
        jmp     target
        .res    RASTER_SCENE_TRAILER_BYTES, OPCODE_NOP
.endmacro

; Load a patchable palette index and write it to the selected hardware register.
.macro rasterColorWrite color, reg
        rasterColorLoad lda, color
        sta     reg
.endmacro

; Select the top charset and write the four playfield colors and background.
.macro rasterTopRow bank, charset, pf0, pf1, pf2, pf3, background
        rasterRowStart bank, 0, RasterEngine__TOP_ROW_WRITES*RasterEngine__ROW_WRITE_BYTES
        lda     #>charset
        sta     HW_ANTIC_CHBASE
        rasterColorWrite pf0, HW_GTIA_COLPF0
        rasterColorWrite pf1, HW_GTIA_COLPF1
        rasterColorWrite pf2, HW_GTIA_COLPF2
        rasterColorWrite pf3, HW_GTIA_COLPF3
        rasterColorWrite background, HW_GTIA_COLBK
        rasterRowEnd bank, 0
.endmacro

; Switch to the working charset and playfield colors at the scanline boundary.
.macro rasterPlayfieldRow bank, pf0, pf1, pf2, pf3
        rasterRowStart bank, 1, RasterEngine__PLAYFIELD_ROW_WRITES*RasterEngine__ROW_WRITE_BYTES+RasterEngine__ROW_STORE_BYTES
        lda     #>GraphicsDriver__workingCharset
        rasterColorLoad ldx, pf0
        rasterColorLoad ldy, pf1
        sta     HW_ANTIC_WSYNC
        sta     HW_ANTIC_CHBASE
        stx     HW_GTIA_COLPF0
        sty     HW_GTIA_COLPF1
        rasterColorWrite pf2, HW_GTIA_COLPF2
        rasterColorWrite pf3, HW_GTIA_COLPF3
        rasterRowEnd bank, 1
.endmacro

; Reserve an empty lower row or emit its synchronized color write.
.macro rasterLowerRow bank, part, color, reg
        .ifblank color
        rasterRowStart bank, part, 0
        .res    RASTER_SINGLE_BYTES, OPCODE_NOP
        .else
        rasterRowStart bank, part, RASTER_SINGLE_BYTES
        rasterColorLoad lda, color
        sta     HW_ANTIC_WSYNC
        sta     reg
        .endif
        rasterRowEnd bank, part
.endmacro
