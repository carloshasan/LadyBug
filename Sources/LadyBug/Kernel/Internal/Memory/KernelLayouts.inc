;
; KernelLayouts.inc
; LadyBug
;
; Defines Kernel records and buffer capacities without allocating memory.
;
; Ownership: field offsets and storage limits.
; Dependencies: frame, player, display and sound layouts.
;
.ifndef LADYBUG_KERNEL_LAYOUTS
LADYBUG_KERNEL_LAYOUTS = 1

; Transfer queue: accounting, payload, destinations and lengths.
.assert FrameDriver__TRANSFER_CAPACITY = 256, error, "Transfer indices wrap at one page"
.struct TransferQueueState
        runs              .word
        used              .word
        payload           .byte ::FrameDriver__TRANSFER_CAPACITY
        destination_low   .byte ::FrameDriver__TRANSFER_CAPACITY
        destination_high  .byte ::FrameDriver__TRANSFER_CAPACITY
        length            .byte ::FrameDriver__TRANSFER_CAPACITY
.endstruct

; A screen byte selects a seven-bit character and its PF3 override.
TILE_GLYPH_MASK = $7f
TILE_PF3_FLAG = $80
TILE_ROW_COLUMNS = 40
TILE_MAP_BANDS = 2
TILE_MAP_ROWS = 13
TILE_PIXELS_PER_COLUMN = 4
TILE_GLYPH_CAPACITY = 88
TILE_POOL_FIRST_GLYPH = TILE_GLYPH_MASK+1-TILE_GLYPH_CAPACITY
TILE_PIXEL_LOW_BITS = $55
.assert TileDriver__GLYPH_BYTES = 8, error, "Glyph indexing uses three shifts"
.assert TILE_PIXELS_PER_COLUMN = 4, error, "Column indexing uses two shifts"

; Single-line PMG DMA starts player data four pages after PMBASE.
PMG_PLAYER_OFFSET = $400
PMG_BANK_BYTES = PlayerGraphicsDriver__PLAYER_COUNT*PlayerGraphicsDriver__BAND_LOOKUP_SIZE
PMG_RETAINED_FIRST = 2
PMG_RETAINED_COUNT = PlayerGraphicsDriver__PLAYER_COUNT-PMG_RETAINED_FIRST
.assert PMG_RETAINED_COUNT = 2, error, "Retained image uses P2/P3"

; Active software-image state; ca65 computes offsets and total storage size.
SOFT_SPRITE_MAP_ROWS = 11
SOFT_SPRITE_WIDTH_COLUMNS = 2
SHIFT_COLUMNS = SOFT_SPRITE_WIDTH_COLUMNS+1
SOFT_SPRITE_CELL_ROWS = 2
SOFT_SPRITE_BANK_CELLS = SoftSpriteDriver__SLOT_COUNT*SHIFT_COLUMNS*SOFT_SPRITE_CELL_ROWS
SOFT_SPRITE_FIRST_GLYPH = TILE_GLYPH_MASK+1-2*SOFT_SPRITE_BANK_CELLS
.assert SoftSpriteDriver__SLOT_COUNT = 4, error, "Sprite bank indexing uses two shifts"
.assert SHIFT_COLUMNS*SOFT_SPRITE_CELL_ROWS = 6, error, "Sprite glyph indexing multiplies by six"
.assert FrameDriver__CELL_CAPACITY = 2*SOFT_SPRITE_BANK_CELLS, error, "Queue must fit new and vacated cells"

.struct SoftSpriteState
        charset           .word
        first             .byte
        active            .byte
        x_positions       .byte ::SoftSpriteDriver__SLOT_COUNT
        y_positions       .byte ::SoftSpriteDriver__SLOT_COUNT
        bank              .byte
        owners            .res ::SOFT_SPRITE_MAP_ROWS*::TILE_ROW_COLUMNS
        cells             .word ::SOFT_SPRITE_BANK_CELLS
        count             .byte
.endstruct

; Software-image cache capacities and pose directory.
SOFT_SPRITE_CACHE_SPANS = 5
SOFT_SPRITE_CACHE_PIXELS0_BYTES = 936
SOFT_SPRITE_CACHE_PIXELS1_BYTES = 888
SOFT_SPRITE_CACHE_PIXELS2_BYTES = 864
SOFT_SPRITE_CACHE_PIXELS3_BYTES = 96
SOFT_SPRITE_CACHE_PIXELS4_BYTES = 1824
SOFT_SPRITE_POSE_INDEX_SIZE = 96

; Shared foreground drawing workspace; borrowers finish before the next drawing call.
KERNEL_DRAWING_WORKSPACE_BYTES = 48

; Retained coverage in one PMG bank: player IDs, byte offsets and lengths (0 means 256 rows) and count.
.struct RetainedPlayerState
        players           .byte ::PlayerGraphicsDriver__OBJECT_CAPACITY
        first_lines       .byte ::PlayerGraphicsDriver__OBJECT_CAPACITY
        lengths           .byte ::PlayerGraphicsDriver__OBJECT_CAPACITY
        count             .byte
.endstruct

; Tile state: map metadata, glyph pool and deferred composition/release records.
.struct TileState
        map               .byte ::TILE_MAP_ROWS*::TILE_ROW_COLUMNS
        map_address       .word ::TILE_MAP_BANDS
        map_offset        .word ::TILE_MAP_BANDS
        map_columns       .byte ::TILE_MAP_BANDS
        map_length        .word ::TILE_MAP_BANDS
        charset           .word
        pool_first        .byte
        pool_count        .byte
        free              .byte ::TILE_GLYPH_CAPACITY
        free_count        .byte
        released_cell     .word ::TILE_GLYPH_CAPACITY
        released_code     .byte ::TILE_GLYPH_CAPACITY
        released_count    .byte
        recomposed_code   .byte ::TILE_GLYPH_CAPACITY
        recomposed_glyph  .byte ::TILE_GLYPH_CAPACITY*::TileDriver__GLYPH_BYTES
        recomposed_count  .byte
        composed          .byte ::TileDriver__GLYPH_BYTES
.endstruct

; Bitmap text: shadow for physical lines 7..12, then screen address and columns.
.struct TextState
        shadow            .byte 6*::TILE_ROW_COLUMNS
        address           .word
        columns           .byte
.endstruct

.endif
