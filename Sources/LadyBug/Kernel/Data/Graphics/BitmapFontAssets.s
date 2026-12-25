;
; BitmapFontAssets.s
; LadyBug
;
; Provides the bitmap font for drawing text at different pixel offsets.
;
; Ownership: Place the shared shifted glyphs, masks and character pointers.
; Dependencies: BitmapFont.inc.
;

.segment "RODATA"
.include "BitmapFont.inc"
