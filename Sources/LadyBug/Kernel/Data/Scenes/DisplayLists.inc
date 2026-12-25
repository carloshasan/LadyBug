;
; DisplayLists.inc
; LadyBug
;
; Builds the ANTIC display lists for each scene.
;
; Ownership: ANTIC screen layout and interrupt positions for the five scene lists.
; Dependencies: AtariDisplayList.inc, Screen addresses and scene raster programs.
;

.include "AtariDisplayList.inc"

; ANTIC instruction builders

; Emit an ANTIC mode instruction that loads the screen address.
.macro dlLms mode, target
        .byte DL_LMS | mode
        .word target
.endmacro

; Emit one ANTIC mode byte per row.
.macro dlRows mode, count
        .assert count > 0, error, "Expected a positive ANTIC row count"
        .res count, mode
.endmacro

; Wait for vertical blank and restart the active display list.
.macro dlJvb
        .byte DL_JVB
        .word GraphicsDriver__displayList
.endmacro

; Shared playfield fragments

; Emit the shared header, upper bitmap and first playfield row.
.macro dlPlayfieldTop
        .byte DL_BLANK_8, DL_BLANK_4
        dlLms DL_MODE_4, Screen::header
        .byte DL_MODE_4 | DL_DLI
        dlLms DL_MODE_E, Screen::upper_bitmap
        dlRows DL_MODE_E, 5
        dlLms DL_MODE_5, Screen::playfield
.endmacro

; Emit the lower bitmap and close the list with a vertical-blank jump.
.macro dlPlayfieldBottom
        dlLms DL_MODE_E, Screen::lower_bitmap
        .byte DL_MODE_E, DL_MODE_E, DL_MODE_E | DL_DLI
        dlRows DL_MODE_E, 9
        .byte DL_BLANK_5
        dlJvb
.endmacro

; Game screen display lists

; Emit the Title list with a checked boundary for the credit overlay.
.macro titleDisplayList
        .local start
start:  .byte DL_BLANK_8, DL_BLANK_4, DL_BLANK_8, DL_BLANK_8
        .assert *-start = TITLE_PLAYFIELD_LMS, error, "Title playfield LMS moved"
        dlLms DL_MODE_5, Screen::playfield
        dlRows DL_MODE_5, TITLE_LAST_OVERLAY_ROW
        .byte DL_MODE_5 | DL_DLI
        .byte DL_BLANK_8, DL_BLANK_8
        dlLms DL_MODE_D, Screen::lower_bitmap
        dlRows DL_MODE_D, 5

        ; Credit keeps the logo and prompt through scanline 172.
        .assert TITLE_PROMPT_BYTES = *-start, error, "Credit position"
        .byte DL_BLANK_8, DL_BLANK_6 | DL_DLI
        dlRows DL_MODE_D, 6
        .byte DL_BLANK_8, DL_BLANK_8, DL_BLANK_2
        dlJvb
.endmacro

; Emit the Title Credit suffix that replaces the list after the prompt.
.macro titleCreditDisplayList
        .byte DL_BLANK_8, DL_BLANK_2
        dlLms DL_MODE_D, Screen::header
        ; The third heading row switches the flag palette on scanline 188.
        .byte DL_MODE_D, DL_MODE_D | DL_DLI
        dlRows DL_MODE_D, 2
        .byte DL_BLANK_4
        dlLms DL_MODE_D, Screen::lower_bitmap+6*TILE_ROW_COLUMNS
        dlRows DL_MODE_D, 5
        .byte DL_BLANK_6, DL_BLANK_2
        dlJvb
.endmacro

; Emit the Instruction list with an interrupt in the playfield.
.macro instructionDisplayList
        dlPlayfieldTop
        .byte DL_MODE_5, DL_MODE_5 | DL_DLI
        dlRows DL_MODE_5, 8
        dlPlayfieldBottom
.endmacro

; Emit the Board list with eleven mode-5 playfield rows.
.macro boardDisplayList
        .local start
start:  dlPlayfieldTop
        .assert *-start = BOARD_PLAYFIELD_LMS+3, error, "Board playfield LMS moved"
        dlRows DL_MODE_5, BOARD_LAST_OVERLAY_ROW
        .byte DL_MODE_5
        dlPlayfieldBottom
.endmacro

; Emit the Card list with three interrupts inside the playfield.
.macro cardDisplayList
        dlPlayfieldTop
        .byte DL_MODE_5, DL_MODE_5, DL_MODE_5 | DL_DLI
        .byte DL_MODE_5, DL_MODE_5, DL_MODE_5 | DL_DLI
        .byte DL_MODE_5, DL_MODE_5 | DL_DLI
        dlRows DL_MODE_5, 2
        dlPlayfieldBottom
.endmacro
