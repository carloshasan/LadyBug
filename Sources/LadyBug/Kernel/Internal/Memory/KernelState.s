;
; KernelState.s
; LadyBug
;
; Reserves Kernel state, shared scratch and sprite caches.
;
; Ownership: assembly BSS, transfer queue and sprite storage.
; Dependencies: KernelLayouts.inc and compiler-reserved queue storage.
;

.segment "BSS"

; TileDriver: cell-map state and composition ownership.
TileDriver__state:
        .tag    TileState

; KernelScratch: 48 bytes shared serially by foreground drawing and raster preparation.
; Consume temporary values before the next borrower; VBI/DLI/audio never use this buffer.
KernelScratch__drawing:
        .res    KERNEL_DRAWING_WORKSPACE_BYTES

; Place the sequential payload near a page start to limit indexed reads across pages.
; FrameDriver: queue accounting and transfer buffers.
; Build validates/removes the compiler-owned reservations from the listing;
; each field is allocated once here, without copies.
FrameDriver__runs__lo:
        .res    1 ; compiler-owned
FrameDriver__runs__hi:
        .res    1 ; compiler-owned
FrameDriver__payloadBytes__lo:
        .res    1 ; compiler-owned
FrameDriver__payloadBytes__hi:
        .res    1 ; compiler-owned
FrameDriver__payload:
        .res    .sizeof(TransferQueueState::payload)
FrameDriver__destination__lo:
        .res    .sizeof(TransferQueueState::destination_low) ; compiler-owned
FrameDriver__destination__hi:
        .res    .sizeof(TransferQueueState::destination_high) ; compiler-owned
FrameDriver__length:
        .res    .sizeof(TransferQueueState::length) ; compiler-owned

.assert *-FrameDriver__runs__lo = .sizeof(TransferQueueState), error, "transfer queue layout mismatch"

; SoftSpriteDriver: prepared-image directory, active state and pixel caches.
SoftSpriteDriver__poseIndex:
        .res    SOFT_SPRITE_POSE_INDEX_SIZE
SoftSpriteDriver__state:
        .tag    SoftSpriteState
SoftSpriteDriver__cachePixels0:
        .res    SOFT_SPRITE_CACHE_PIXELS0_BYTES
SoftSpriteDriver__cachePixels1:
        .res    SOFT_SPRITE_CACHE_PIXELS1_BYTES
SoftSpriteDriver__cachePixels2:
        .res    SOFT_SPRITE_CACHE_PIXELS2_BYTES
SoftSpriteDriver__cachePixels3:
        .res    SOFT_SPRITE_CACHE_PIXELS3_BYTES
SoftSpriteDriver__cachePixels4:
        .res    SOFT_SPRITE_CACHE_PIXELS4_BYTES
SoftSpriteDriver__cacheEnd:

.assert SoftSpriteDriver__state-SoftSpriteDriver__poseIndex = SOFT_SPRITE_POSE_INDEX_SIZE, error, "pose directory boundary mismatch"

; PlayerGraphicsDriver (PMG): bank metadata and retained-image records.
PlayerGraphicsDriver__pages:
        .res    PlayerGraphicsDriver__BANK_COUNT
PlayerGraphicsDriver__bandCount:
        .res    1
PlayerGraphicsDriver__bandOf:
        .res    PlayerGraphicsDriver__BAND_LOOKUP_SIZE
PlayerGraphicsDriver__shownBank:
        .res    1
PlayerGraphicsDriver__retained0:
        .tag    RetainedPlayerState
PlayerGraphicsDriver__retained1:
        .tag    RetainedPlayerState

; First scanline for PMG/raster dispatch.
PlayerGraphicsDriver__firstLine:
        .res    1

; TextDriver: text-band state and drawing shadows.
TextDriver__state:
        .tag    TextState
