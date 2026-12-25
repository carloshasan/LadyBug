;
; HeaderTileSetAssets.s
; LadyBug
;
; Provides the character set for the status header.
;
; Ownership: Place the resident glyphs at their ANTIC character-set address.
; Dependencies: HeaderTileSet.inc.
;

.segment "HEADER_CHARSET"
.include "HeaderTileSet.inc"
.assert (HeaderTileSet__PIXELS & $3ff) = 0, lderror, "Header charset alignment"
