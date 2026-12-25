;
; KernelDMABuffers.s
; LadyBug
;
; Reserves buffers read directly by Atari DMA hardware.
;
; Ownership: PMG banks, working charset, display list, screen map and layout checks.
; Dependencies: linker placement, DMA alignment and ANTIC/GTIA boundary rules.
;

; ANTIC fetch boundaries in bytes. The working set contains 128 eight-byte glyphs.
PMG_BASE_ALIGNMENT = $800
ANTIC_LIST_BOUNDARY = $400
ANTIC_SCREEN_BOUNDARY = $1000
WORKING_CHARSET_BYTES = (TILE_GLYPH_MASK+1)*TileDriver__GLYPH_BYTES
SCREEN_BYTES = 32*TILE_ROW_COLUMNS
.assert WORKING_CHARSET_BYTES = $400, error, "ANTIC charset size mismatch"

; PMG bank 0: DMA pixel storage at its linker-required placement.
.segment "PMG0_RAM"
PlayerGraphicsDriver__pixels0:
        .res    PMG_BANK_BYTES
.assert ((PlayerGraphicsDriver__pixels0-PMG_PLAYER_OFFSET) & (PMG_BASE_ALIGNMENT-1)) = 0, lderror, "PMG0 base misaligned"

; PMG bank 1: alternate DMA pixel storage.
.segment "PMG1_RAM"
PlayerGraphicsDriver__pixels1:
        .res    PMG_BANK_BYTES
.assert ((PlayerGraphicsDriver__pixels1-PMG_PLAYER_OFFSET) & (PMG_BASE_ALIGNMENT-1)) = 0, lderror, "PMG1 base misaligned"

; Working character set: 1 KiB aligned for ANTIC character DMA.
.segment "WORKING_CHARSET"
.export GraphicsDriver__workingCharset
GraphicsDriver__workingCharset:
        .res    WORKING_CHARSET_BYTES
GraphicsDriver__workingCharset__END:
.assert (GraphicsDriver__workingCharset & (WORKING_CHARSET_BYTES-1)) = 0, lderror, "working charset misaligned"

; ANTIC display list: linker-placed DMA instructions.
.segment "DISPLAY_LIST"
.export GraphicsDriver__displayList
DISPLAY_LIST_BYTES = 49
GraphicsDriver__displayList:
        .res    DISPLAY_LIST_BYTES
; The display list has no jump for crossing a 1 KiB boundary.
.assert (GraphicsDriver__displayList & (ANTIC_LIST_BOUNDARY-1))+(*-GraphicsDriver__displayList) <= ANTIC_LIST_BOUNDARY, lderror, "display list crosses ANTIC 1 KiB boundary"

; Screen map: character cells and used bitmap rows; trailing scanlines are blank.
.segment "SCREEN_RAM"
.export GraphicsDriver__screen
GraphicsDriver__screen:
        .res    SCREEN_BYTES
GraphicsDriver__screen__END:

; Shared screen regions. Title scenes reuse these rows for their own artwork.
.scope Screen
        HEADER_BYTES = 2*::TILE_ROW_COLUMNS
        header       = GraphicsDriver__screen
        upper_bitmap = header + HEADER_BYTES
        playfield    = upper_bitmap + 6*TILE_ROW_COLUMNS
        lower_bitmap = playfield + SOFT_SPRITE_MAP_ROWS*TILE_ROW_COLUMNS
.endscope

; Tile and text bounds use the high byte for page-aligned limits.
.assert <GraphicsDriver__screen = 0, lderror, "Screen base must be page aligned"
.assert <GraphicsDriver__screen__END = 0, lderror, "Screen end must be page aligned"
; Keep this screen allocation inside one 4 KiB ANTIC memory block.
.assert (GraphicsDriver__screen & (ANTIC_SCREEN_BOUNDARY-1))+(*-GraphicsDriver__screen) <= ANTIC_SCREEN_BOUNDARY, lderror, "screen crosses ANTIC 4 KiB boundary"
