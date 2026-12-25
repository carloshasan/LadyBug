;
; ColorMapAssets.s
; LadyBug
;
; Supplies the NTSC and PAL palettes.
;
; Ownership: Place the writable hardware colors.
; Dependencies: ColorMap.inc.
;

; The first table is writable. PAL startup replaces its NTSC defaults in place.
.segment "DATA"
.include "ColorMap.inc"
