;
; TimeBarPatches.s
; LadyBug
;
; Contains two-lap changed-byte patches in repeated-row form.
;
; Ownership: immutable patch records in TimeBarRenderer patch-ID order.
; Dependencies: Screen regions, playfield tile IDs and PatchDriver records.
;

TIME_BAR_LAST_TICK = 59
TIME_BAR_PATCHES_PER_LAP = TIME_BAR_LAST_TICK+1
TIME_BAR_PATCH_COUNT = 2*TIME_BAR_PATCHES_PER_LAP

.segment "RODATA"

; Emit the selected address bytes for both laps in patch-ID order.
.macro timeBarPatchAddresses bytes
        .repeat TIME_BAR_PATCH_COUNT, index
                bytes   .ident(.sprintf("time_bar_patch_%d", index))
        .endrepeat
.endmacro

time_bar_patch_low:
        timeBarPatchAddresses .lobytes
time_bar_patch_high:
        timeBarPatchAddresses .hibytes

; Screen column and PlayfieldTileSet.png IDs for the first and return laps.
.define TIME_BAR_LEFT_FIRST      2, 30, 36
.define TIME_BAR_LEFT_SECOND     2, 31, 37
.define TIME_BAR_LEFT_COMPLETE   2, 32, 28
.define TIME_BAR_RIGHT_FIRST     37, 33, 38
.define TIME_BAR_RIGHT_SECOND    37, 34, 39
.define TIME_BAR_RIGHT_COMPLETE  37, 35, 29

; Emit a one-byte tile change using the glyph for this lap.
.macro timeBarTile lap, row, column, first, second
        .word   Screen::playfield + (row)*TILE_ROW_COLUMNS + column
        .byte   1, 1
        .if lap = 0
            .byte first
        .else
            .byte second
        .endif
.endmacro

; A bitmap group repeats the same packed pixels on consecutive scanlines.
; In each two-bit pixel, toggle the low bit only when the high bit is set.

; Emit a bitmap group that repeats the packed pixels over consecutive scanlines.
.macro timeBarBitmap lap, address, rows, pixels
        .word   address
        .byte   .tcount({pixels}), rows
        .repeat .tcount({pixels}), index
            .define pixelByte .mid(index, 1, {pixels})
            .if lap = 0
                .byte pixelByte
            .else
                .byte pixelByte ^ ((pixelByte & $aa) >> 1)
            .endif
            .undefine pixelByte
        .endrepeat
.endmacro

; Start a lap-and-tick patch with the number of tile or bitmap groups that follow.
.macro timeBarPatch lap, tick, groups
.ident(.sprintf("time_bar_patch_%d", lap*TIME_BAR_PATCHES_PER_LAP + tick)):
        .byte groups
.endmacro

; Emit a one-group patch spanning four scanlines of the upper bitmap.
.macro timeBarTopPatch lap, tick, column, pixels
        timeBarPatch lap, tick, 1
        timeBarBitmap lap, Screen::upper_bitmap + column, 4, {pixels}
.endmacro

.repeat 2, lap
        ; Up the left edge.
        timeBarPatch lap, 0, 2
            timeBarBitmap lap, Screen::lower_bitmap + 2, 2, {$0f}
            timeBarTile lap, 10, TIME_BAR_LEFT_FIRST
        timeBarPatch lap, 1, 1
            timeBarTile lap, 10, TIME_BAR_LEFT_SECOND
        timeBarPatch lap, 2, 2
            timeBarTile lap, 9, TIME_BAR_LEFT_FIRST
            timeBarTile lap, 10, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 3, 1
            timeBarTile lap, 9, TIME_BAR_LEFT_SECOND
        timeBarPatch lap, 4, 2
            timeBarTile lap, 8, TIME_BAR_LEFT_SECOND
            timeBarTile lap, 9, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 5, 2
            timeBarTile lap, 7, TIME_BAR_LEFT_FIRST
            timeBarTile lap, 8, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 6, 1
            timeBarTile lap, 7, TIME_BAR_LEFT_SECOND
        timeBarPatch lap, 7, 2
            timeBarTile lap, 6, TIME_BAR_LEFT_FIRST
            timeBarTile lap, 7, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 8, 1
            timeBarTile lap, 6, TIME_BAR_LEFT_SECOND
        timeBarPatch lap, 9, 2
            timeBarTile lap, 5, TIME_BAR_LEFT_SECOND
            timeBarTile lap, 6, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 10, 2
            timeBarTile lap, 4, TIME_BAR_LEFT_FIRST
            timeBarTile lap, 5, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 11, 1
            timeBarTile lap, 4, TIME_BAR_LEFT_SECOND
        timeBarPatch lap, 12, 2
            timeBarTile lap, 3, TIME_BAR_LEFT_FIRST
            timeBarTile lap, 4, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 13, 2
            timeBarTile lap, 2, TIME_BAR_LEFT_FIRST
            timeBarTile lap, 3, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 14, 1
            timeBarTile lap, 2, TIME_BAR_LEFT_SECOND
        timeBarPatch lap, 15, 2
            timeBarTile lap, 1, TIME_BAR_LEFT_FIRST
            timeBarTile lap, 2, TIME_BAR_LEFT_COMPLETE
        timeBarPatch lap, 16, 1
            timeBarTile lap, 1, TIME_BAR_LEFT_SECOND
        timeBarPatch lap, 17, 2
            timeBarTile lap, 0, TIME_BAR_LEFT_FIRST
            timeBarTile lap, 1, TIME_BAR_LEFT_COMPLETE

        ; Across the top.
        timeBarPatch lap, 18, 3
            timeBarBitmap lap, Screen::upper_bitmap + 2, 4, {$0f $f2}
            timeBarBitmap lap, Screen::upper_bitmap + 4*TILE_ROW_COLUMNS + 2, 2, {$0f}
            timeBarTile lap, 0, TIME_BAR_LEFT_COMPLETE
        timeBarTopPatch lap, 19, 3, {$f3 $f2}
        timeBarTopPatch lap, 20, 4, {$f3 $f2}
        timeBarTopPatch lap, 21, 5, {$f3 $fc}
        timeBarTopPatch lap, 22, 7, {$ff}
        timeBarTopPatch lap, 23, 8, {$3f $cf $f2}
        timeBarTopPatch lap, 24, 10, {$f3 $fc}
        timeBarTopPatch lap, 25, 12, {$ff}
        timeBarTopPatch lap, 26, 13, {$3f $ca}
        timeBarTopPatch lap, 27, 14, {$cf $f3 $fc}
        timeBarTopPatch lap, 28, 17, {$ff}
        timeBarTopPatch lap, 29, 18, {$3f $ca}
        timeBarTopPatch lap, 30, 19, {$cf $f2}
        timeBarTopPatch lap, 31, 20, {$f3 $fc}
        timeBarTopPatch lap, 32, 22, {$ff $3f $ca}
        timeBarTopPatch lap, 33, 24, {$cf $f2}
        timeBarTopPatch lap, 34, 25, {$f3 $fc}
        timeBarTopPatch lap, 35, 27, {$ff}
        timeBarTopPatch lap, 36, 28, {$3f $cf $f2}
        timeBarTopPatch lap, 37, 30, {$f3 $fc}
        timeBarTopPatch lap, 38, 32, {$ff}
        timeBarTopPatch lap, 39, 33, {$3f $ca}
        timeBarTopPatch lap, 40, 34, {$cf $ca}

        ; Down the right edge.
        timeBarPatch lap, 41, 3
            timeBarBitmap lap, Screen::upper_bitmap + 35, 4, {$cf $cf $f0}
            timeBarBitmap lap, Screen::upper_bitmap + 4*TILE_ROW_COLUMNS + 37, 2, {$f0}
            timeBarTile lap, 0, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, 42, 1
            timeBarTile lap, 0, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 43, 2
            timeBarTile lap, 0, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 1, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, 44, 1
            timeBarTile lap, 1, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 45, 2
            timeBarTile lap, 1, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 2, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, 46, 2
            timeBarTile lap, 2, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 3, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, 47, 1
            timeBarTile lap, 3, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 48, 2
            timeBarTile lap, 3, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 4, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, 49, 1
            timeBarTile lap, 4, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 50, 2
            timeBarTile lap, 4, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 5, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 51, 2
            timeBarTile lap, 5, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 6, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, 52, 1
            timeBarTile lap, 6, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 53, 2
            timeBarTile lap, 6, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 7, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, 54, 1
            timeBarTile lap, 7, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 55, 2
            timeBarTile lap, 7, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 8, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 56, 2
            timeBarTile lap, 8, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 9, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, 57, 1
            timeBarTile lap, 9, TIME_BAR_RIGHT_SECOND
        timeBarPatch lap, 58, 2
            timeBarTile lap, 9, TIME_BAR_RIGHT_COMPLETE
            timeBarTile lap, 10, TIME_BAR_RIGHT_FIRST
        timeBarPatch lap, TIME_BAR_LAST_TICK, 2
            timeBarBitmap lap, Screen::lower_bitmap + 37, 2, {$f0}
            timeBarTile lap, 10, TIME_BAR_RIGHT_COMPLETE
.endrepeat
