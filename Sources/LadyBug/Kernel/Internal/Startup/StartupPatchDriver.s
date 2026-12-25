;
; StartupPatchDriver.s
; LadyBug
;
; Selects the startup palette for the detected video standard.
;
; Ownership: video standard detection and palette selection.
; Dependencies: GTIA status and ColorMap.
;

GTIA_STANDARD_MASK = $0e

.segment "CODE"

; GraphicsDriver startup only. Select the palette before raster setup and World reset.
.export StartupPatchDriver__initialize
.proc StartupPatchDriver__initialize
        jsr     StartupPatchDriver__videoStandard
        bne     startup_patch_done
        jmp     ColorMap__applyPAL
startup_patch_done:
        rts
.endproc

; Kernel only, at startup and dark Easter egg entry. Z set for PAL/SECAM, clear for NTSC.
.proc StartupPatchDriver__videoStandard
        lda     HW_GTIA_PAL
        and     #GTIA_STANDARD_MASK
        rts
.endproc
