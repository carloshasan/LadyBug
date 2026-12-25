;
; SelfExtractingXexBootstrap.s
; LadyBug BuildKit
;
; Starts an Atari XL/XE program from a self-extracting XEX using forward ZX02 expansion.
;
; Ownership: CPU/ROM baseline, decoder relocation and addressed-record loading.
; Dependencies: packer-supplied addresses and shared ZX02.inc; no OS calls or INITAD.
;

; Atari XL/XE registers used before the program takes ownership of the machine.
HW_ANTIC_DMACTL = $d400
HW_ANTIC_NMIEN  = $d40e
HW_POKEY_IRQEN  = $d20e
HW_PIA_PORTB    = $d301
HW_PIA_PBCTL    = $d303

; The decoder page immediately follows the linked bootstrap.
.import __BOOTSTRAP_LOAD__, __BOOTSTRAP_SIZE__, bootstrap_padding
bootstrap_decoder_source = __BOOTSTRAP_LOAD__ + __BOOTSTRAP_SIZE__
zx02_initial_source = bootstrap_decoder_source + 256 + bootstrap_padding

.segment "BOOTSTRAP"

; RUNAD points to the first instruction in this segment.
.proc bootstrap_start
        sei                                     ; Mask CPU IRQs during startup.
        cld                                     ; Use binary arithmetic.
        ldx     #$ff                            ; Reset the CPU stack.
        txs
        lda     #0
        sta     HW_ANTIC_NMIEN                  ; Disable VBI and DLI interrupts.
        sta     HW_ANTIC_DMACTL                 ; Disable ANTIC display/player DMA.
        sta     HW_POKEY_IRQEN                  ; Disable POKEY interrupt sources.

        ; Configure PORTB to disable OS/BASIC ROM and expose RAM.
        sta     HW_PIA_PBCTL                    ; Select the PORTB direction register.
        lda     #$ff
        sta     HW_PIA_PORTB                    ; Configure all PORTB pins as outputs.
        lda     #4                              ; PBCTL bit 2 selects the PORTB output latch.
        sta     HW_PIA_PBCTL                    ; Select the PORTB output latch.
        lda     #$fe                            ; PORTB: OS/BASIC ROM off; expose RAM.
        sta     HW_PIA_PORTB                    ; Apply the RAM/ROM configuration.

        ; Relocate the decoder so expansion can overwrite the loaded bootstrap block.
        ldx     #0
copy_decoder:
        lda     bootstrap_decoder_source,x
        sta     bootstrap_decoder,x
        inx
        bne     copy_decoder
        jmp     bootstrap_unpack_program        ; Decode records from the relocated workspace.
.endproc

.segment "UNPACK"

; Keep the shared codec first in the relocated decoder workspace.
zx02_registers = $80
bootstrap_decoder:
.include "ZX02.inc"

; Each destination word precedes one self-terminating ZX02 stream.
; A zero word ends the container. All destinations are at or above $0200.
.proc bootstrap_unpack_program
        lda     #<zx02_initial_source
        sta     zx02_source
        lda     #>zx02_initial_source
        sta     zx02_source+1

next_record:
        ldy     #0
        lda     (zx02_source),y
        sta     zx02_destination
        iny
        lda     (zx02_source),y
        beq     complete
        sta     zx02_destination+1

        clc
        lda     zx02_source
        adc     #2
        sta     zx02_source
        bcc     :+
        inc     zx02_source+1
:
        jsr     zx02_decode
        jmp     next_record

complete:
        jmp     bootstrap_program_entry
.endproc
