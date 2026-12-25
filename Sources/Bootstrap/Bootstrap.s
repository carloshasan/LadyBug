;
; Bootstrap.s
; LadyBug
;
; Adds the release greeting to the self-extracting XEX.
;
; Ownership: Place the greeting in the unused tail of the decoder page.
; Dependencies: SelfExtractingXexBootstrap.s and its UNPACK segment.
;

.include "SelfExtractingXexBootstrap.s"

.segment "UNPACK"
        .byte   "MERRY XMAS 2026! KEEP THE ATARI ALIVE!", 13, 10
        .byte   "- CARLOS HASAN"
