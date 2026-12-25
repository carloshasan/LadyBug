;
; SoftSpriteDriver+Addresses.s
; LadyBug
;
; Maps fixed Title poses to cache addresses.
;
; Ownership: pose address tables.
; Dependencies: SoftSprites.png order, cachePixels2 and the cache stride.
;

.segment "RODATA"

CACHE_TITLE_FIRST_IMAGE = 6
CACHE_FIXED_POSE_TABLE_SIZE = 51

; Each line follows a SoftSprites.png row in groups of three poses (up, down, left, right).
; Zero means this pose has no fixed destination.
; Instruction shares storage with pose 6 but is never a Title slot.

; Compute a fixed pose slot's byte address in the third cache span.
.define softFixedPoseAddress(slot) (SoftSpriteDriver__cachePixels2+(slot)*SHIFT_BYTES)
; Emit the selected address bytes for fixed poses, using zero for unassigned poses.
.macro softFixedPoseAddresses bytes
        ; Beetle facing left (6–8)
        bytes   0, 0, 0,   0, 0, 0,   softFixedPoseAddress(0), softFixedPoseAddress(1), softFixedPoseAddress(2),   0, 0, 0
        ; Ant facing right (21–23)
        bytes   0, 0, 0,   0, 0, 0,   0, 0, 0,   softFixedPoseAddress(3), softFixedPoseAddress(4), softFixedPoseAddress(5)
        ; Praying mantis facing up (24–26)
        bytes   softFixedPoseAddress(6), softFixedPoseAddress(7), softFixedPoseAddress(8),   0, 0, 0,   0, 0, 0,   0, 0, 0
        ; Dung beetle has no fixed poses.
        bytes   0, 0, 0,   0, 0, 0,   0, 0, 0,   0, 0, 0
        ; Rhino beetle facing up (48–50)
        bytes   softFixedPoseAddress(9), softFixedPoseAddress(10), softFixedPoseAddress(11)
.endmacro

cache_fixed_pose_address_low:
        softFixedPoseAddresses .lobytes
cache_fixed_pose_address_high:
        softFixedPoseAddresses .hibytes
.undefine softFixedPoseAddress
.assert cache_fixed_pose_address_high-cache_fixed_pose_address_low = CACHE_FIXED_POSE_TABLE_SIZE, error, "Fixed pose table size mismatch"
