;
; SceneLoader+Decoding.s
; LadyBug
;
; Decodes scene blocks and initializes the graphics drivers.
;
; Ownership: block traversal and driver reset order.
; Dependencies: ZX02.inc, driver reset routines and linked scene lists.
;

zx02_registers = KernelRegisters__R0

.segment "CODE"
.include "ZX02.inc"

; Decode each block to its own destination with display DMA off.
; A/X = list address, low byte first. zx02_source returns at the zero word.
; A zero high byte ends the list. Clobbers A/X/Y and the ZX02 foreground registers.
.proc scene_decode_stream
        sta     zx02_source
        stx     zx02_source+1
next:
        ldy     #1
        lda     (zx02_source),y
        beq     done
        sta     zx02_destination+1
        dey
        lda     (zx02_source),y
        sta     zx02_destination
        clc
        lda     zx02_source
        adc     #2
        sta     zx02_source
        bcc     :+
        inc     zx02_source+1
:
        jsr     zx02_decode
        jmp     next
done:   rts
.endproc

; Entry after display reset with DMA off. Status overlays the initialized text shadow.
.export SceneLoader__decodeResources
.proc SceneLoader__decodeResources
        jsr     PlayerGraphicsDriver__resetScene
        jsr     SoftSpriteDriver__resetScene
        lda     SceneLoader__baseScene
        bne     playfield
        lda     #<title_scene_start
        ldx     #>title_scene_start
        jsr     scene_decode_stream
        jmp     setup
playfield:
        lda     #<instruction_scene_start
        ldx     #>instruction_scene_start
        jsr     scene_decode_stream
        ; Choose the playfield artwork from the validated request. Rewards share Card layout.
        lda     SceneLoader__loadScene__scene
        cmp     #GraphicsDriver__Scene__INSTRUCTION
        beq     instruction
        cmp     #GraphicsDriver__Scene__BOARD
        beq     board
        cmp     #GraphicsDriver__Scene__EXTRA
        beq     extra
        cmp     #GraphicsDriver__Scene__SPECIAL
        bne     card
        lda     #<special_scene_start
        ldx     #>special_scene_start
        jmp     reward
extra:  lda     #<extra_scene_start
        ldx     #>extra_scene_start
reward: jsr     scene_decode_stream
        ; Reward animations change map cells while sharing immutable glyphs.
        jsr     TileDriver__disableGlyphPool
card:   lda     #<card_scene_start
        ldx     #>card_scene_start
        jmp     layout
board:  lda     #<board_scene_start
        ldx     #>board_scene_start
        jmp     layout
instruction:
        lda     #<instruction_scene_layout
        ldx     #>instruction_scene_layout
layout: jsr     scene_decode_stream
setup:  jsr     RasterEngine__setupScene
        jsr     TileDriver__resetScene
        jsr     TextDriver__resetScene
        lda     SceneLoader__baseScene
        beq     done
        cmp     #GraphicsDriver__Scene__INSTRUCTION
        beq     done
        playerSeedPair StatusIconsRed__PIXELS, StatusIconsRed__HEIGHT, STATUS_ICON_LINE
        lda     #<status_scene_start
        ldx     #>status_scene_start
        jmp     scene_decode_stream
done:   rts
.endproc
