;
; AtariDisplayList.inc
; LadyBug
;
; Defines the values used to assemble ANTIC display lists.
;
; Ownership: ANTIC display list instructions and flags.
; Dependencies: none.
;

.ifndef LADYBUG_ATARI_DISPLAY_LIST
LADYBUG_ATARI_DISPLAY_LIST = 1

; Blank instructions encode one fewer than the requested scanline count.
DL_BLANK_2 = $10
DL_BLANK_4 = $30
DL_BLANK_5 = $40
DL_BLANK_6 = $50
DL_BLANK_8 = $70

DL_MODE_4  = $04
DL_MODE_5  = $05
DL_MODE_D  = $0d
DL_MODE_E  = $0e

DL_LMS     = $40 ; Load memory scan address.
DL_DLI     = $80 ; Trigger a display list interrupt.
DL_JVB     = $41 ; Jump and wait for vertical blank.

.endif
