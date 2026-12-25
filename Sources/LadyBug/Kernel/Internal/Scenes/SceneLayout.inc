;
; SceneLayout.inc
; LadyBug
;
; Centers bitmap rows in scene blocks.
;
; Ownership: row padding and placement.
; Dependencies: SceneEncoding.inc and screen dimensions.
;

; Package selected bitmap rows as a block of full-width screen rows.
.macro sceneCenteredBitmapBlock name, destination, bitmap, rowBytes, firstRow, count
        sceneBlock name, destination, (count)*TILE_ROW_COLUMNS, {sceneCenteredRows bitmap, rowBytes, firstRow, count}
.endmacro

; Center each source row between zero-filled margins.
.macro sceneCenteredRows bitmap, rowBytes, firstRow, count
        .local margin
        margin = (TILE_ROW_COLUMNS-(rowBytes))/2
        .repeat count, row
            .res margin, 0
            .incbin bitmap, ((firstRow)+row)*(rowBytes), rowBytes
            .res TILE_ROW_COLUMNS-(rowBytes)-margin, 0
        .endrepeat
.endmacro
