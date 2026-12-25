;
; AtariRegisters.inc
; LadyBug
;
; Names Atari hardware registers used by production assembly.
;
; Ownership: hardware I/O addresses only; no RAM allocation or executable code.
; Dependencies: Atari GTIA and ANTIC register definitions.
;

.ifndef LADYBUG_ATARI_REGISTERS
LADYBUG_ATARI_REGISTERS = 1

; Atari hardware registers: GTIA.
HW_GTIA_HPOSP0 = $d000
HW_GTIA_HPOSP1 = $d001
HW_GTIA_HPOSP2 = $d002
HW_GTIA_GRAFP0 = $d00d
HW_GTIA_COLPM0 = $d012
HW_GTIA_COLPM1 = $d013
HW_GTIA_COLPM2 = $d014 ; Write: player/missile 2 color.
HW_GTIA_PAL    = $d014 ; Read: video-standard status.
HW_GTIA_COLPF0 = $d016
HW_GTIA_COLPF1 = $d017
HW_GTIA_COLPF2 = $d018
HW_GTIA_COLPF3 = $d019
HW_GTIA_COLBK  = $d01a
HW_GTIA_PRIOR  = $d01b
HW_GTIA_GRACTL = $d01d

; Atari hardware registers: ANTIC.
HW_ANTIC_DMACTL = $d400
HW_ANTIC_DLISTL = $d402
HW_ANTIC_DLISTH = $d403
HW_ANTIC_PMBASE = $d407
HW_ANTIC_CHBASE = $d409
HW_ANTIC_WSYNC  = $d40a
HW_ANTIC_VCOUNT = $d40b
HW_ANTIC_NMIEN  = $d40e
HW_ANTIC_NMIST  = $d40f ; Read: NMI status.
HW_ANTIC_NMIRES = $d40f ; Write: NMI reset.

.endif
