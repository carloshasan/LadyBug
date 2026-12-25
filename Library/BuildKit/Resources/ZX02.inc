;
; ZX02.inc
; LadyBug BuildKit
;
; Shared ca65 form of DMSC's optimized forward ZX02 decoder (MIT, 2022).
;
; Ownership: one decoder implementation for bootstrap and scene loading.
; Caller supplies eight scratch bytes at zx02_registers. Clobbers A/X/Y and flags.
; Upstream: https://github.com/dmsc/zx02 (6502/zx02-optim.asm).
; Revision: 7ffa0e782c9f5718a8d77ba021c6babc78c7fe19.
; Adapted ca65 syntax, names and scope. Direct zero-page initialization.
;

; Upstream benchmark: 132 code bytes, 54.9 cycles/byte on its test file.
; Compress with: zx02 input.bin output.zx0
; (c) 2022 DMSC. MIT license: THIRD-PARTY-NOTICES.txt.

; Set both pointers before each call. They return just past the input and output.
zx02_source      = zx02_registers+1
zx02_destination = zx02_registers+3

.proc zx02_decode
        offset_high = zx02_registers
        bits        = zx02_registers+5
        copy_source = zx02_registers+6
        .assert copy_source+1 <= $ff, error, "ZX02 scratch exceeds zero page"

        ; Y indexes both pointers. The first literal starts with INX from zero.
        ldy     #0
        ldx     #0
        stx     offset_high
        lda     #$80
        sta     bits
        lda     #$ff                    ; Start with a one-byte match distance.
        sta     copy_source

; Decode literal: Copy next N bytes from compressed file
;    Elias(length)  byte[1]  byte[2]  ...  byte[N]
decode_literal:
        inx
        jsr     read_elias

copy_literals:
        lda     (zx02_source), y
        inc     zx02_source
        bne     :+
        inc     zx02_source+1
:
        sta     (zx02_destination),y
        inc     zx02_destination
        bne     :+
        inc     zx02_destination+1
:
        dex
        bne     copy_literals

        asl     bits
        bcs     new_offset

; Copy from last offset (repeat N bytes from last offset)
;    Elias(length)
        inx
        jsr     read_elias
copy_offset:
        lda     zx02_destination+1
        sbc     offset_high ; C=0 from read_elias
        sta     copy_source+1

copy_match:
        ldy     zx02_destination
        lda     (copy_source), y
        ldy     #0
        sta     (zx02_destination),y
        inc     zx02_destination
        bne     :+
        inc     zx02_destination+1
        inc     copy_source+1
:
        dex
        bne     copy_match

        asl     bits
        bcc     decode_literal

; Copy from new offset (repeat N bytes from new offset)
;    Elias(MSB(offset))  LSB(offset)  Elias(length-1)
new_offset:
; Read elias code for high part of offset
        inx
        jsr     read_elias
        beq     done ; Read a 0, signals the end
; Decrease and divide by 2
        dex
        txa
        lsr     a
        sta     offset_high

; Get low part of offset, a literal 7 bits
        lda     (zx02_source), y
        inc     zx02_source
        bne     :+
        inc     zx02_source+1
:
; Divide by 2
        ror     a
        eor     #$ff
        sta     copy_source

; And get the copy length.
; Start elias reading with the bit already in carry:
        ldx     #1
        jsr     elias_continue

        inx
        bcc     copy_offset

; Read an elias-gamma interlaced code.
; ------------------------------------
elias_bit: ; Read next data bit to result
        asl     bits
        rol     a
        tax

read_elias:
; Get one bit
        asl     bits
        bne     elias_continue

; Read new bit from stream
        lda     (zx02_source), y
        inc     zx02_source
        bne     :+
        inc     zx02_source+1
: ;sec   ; not needed, C=1 guaranteed from last bit
        rol     a
        sta     bits

elias_continue:
        txa
        bcs     elias_bit
; Got ending bit, stop reading
done:
        rts
.endproc
