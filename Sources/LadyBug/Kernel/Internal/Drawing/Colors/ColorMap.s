;
; ColorMap.s
; LadyBug
;
; Selects the hardware palette before scene decoding.
;
; Ownership: PAL and SECAM color overrides.
; Dependencies: ColorMap.inc and GraphicsDriver.Color indices.
;

.assert ColorMap__COUNT = GraphicsDriver__Color__COUNT, error, "Color count mismatch"
.assert ColorMap__COUNT <= 128, error, "PAL copy loop requires a signed byte index"

.export GraphicsDriver__Color__COUNT

.segment "CODE"
; Called only on PAL/SECAM. Clobbers A and X. Indexed color reads stay direct.
.export ColorMap__applyPAL
.proc ColorMap__applyPAL
        ldx     #(ColorMap__COUNT-1)
copy:
        lda     ColorMap__PAL,x
        sta     ColorMap__NTSC,x
        dex
        bpl     copy
        rts
.endproc
