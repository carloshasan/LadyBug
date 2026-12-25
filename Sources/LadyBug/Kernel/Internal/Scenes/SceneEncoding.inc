;
; SceneEncoding.inc
; LadyBug
;
; Packages scene data for compression and loading.
;
; Ownership: scene block and display list encoding.
; Dependencies: BuildKit source pass and display list storage.
;

; Each block starts with a destination word followed by a self-terminating ZX02 stream.
; BuildKit compresses each labeled range. The source pass checks every span.
; Split begin/end forms let ca65 read .include directives at top level.

; Mark the block start and emit its destination and compressed payload in the final pass.
.macro sceneBlockBegin name, destination
.ifndef LADYBUG_SCENE_SOURCE_PASS
        .assert (destination) >= $100, lderror, "Zero-page destination terminates the scene list"
        .word destination
.endif
.ident(.concat(.string(name), "__BLOCK_START")):
.ifndef LADYBUG_SCENE_SOURCE_PASS
        .incbin .concat(.string(name), ".zx02")
.endif
.endmacro

; Check the uncompressed byte count and mark the end of the range for BuildKit.
.macro sceneBlockEnd name, size
.ifdef LADYBUG_SCENE_SOURCE_PASS
        .assert *-.ident(.concat(.string(name), "__BLOCK_START")) = (size), error, "Wrong direct block size"
.ident(.concat(.string(name), "__BLOCK_END")):
.endif
.endmacro

; Package the body as a size-checked block for one destination.
.macro sceneBlock name, destination, size, body
        sceneBlockBegin name, destination
.ifdef LADYBUG_SCENE_SOURCE_PASS
        body
.endif
        sceneBlockEnd name, size
.endmacro

; Package ANTIC instructions for a byte offset in the active display list.
.macro sceneDisplayListBlock name, list, offset
.ifdef LADYBUG_SCENE_SOURCE_PASS
        .local start
.ident(.concat(.string(name), "__BLOCK_START")):
start:  list
        .assert *-start+offset <= DISPLAY_LIST_BYTES, error, "List overflow"
.ident(.concat(.string(name), "__BLOCK_END")):
.else
        .word GraphicsDriver__displayList+offset
        .incbin .concat(.string(name), ".zx02")
.endif
.endmacro
