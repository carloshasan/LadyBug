;
; DecalsAssets.s
; LadyBug
;
; Provides the artwork for playfield decals.
;
; Ownership: Place the paired decal halves and reserve the no-decal ID.
; Dependencies: Decals.inc and the byte-sized decal selector.
;

.segment "RODATA"
.include "Decals.inc"
.assert Decals__COUNT <= $ff, error, "Decal IDs must precede the no-decal sentinel"
