;
; RasterEngine.s
; LadyBug
;
; Runs raster programs and synchronizes rows between banks.
;
; Ownership: NMI and DLI dispatch, raster banks and row layout.
; Dependencies: shared memory layouts and KernelBackend include order.
;

.include "AtariRegisters.inc"

CPU_NMI_VECTOR = $fffa

; Player slot reservations in both raster banks.
RasterEngine__PLAYER_TOP_BYTES = RasterEngine__PLAYER_TOP_WRITES * RasterEngine__ROW_WRITE_BYTES
RasterEngine__PLAYER_DLI_BYTES = RasterEngine__PLAYER_DLI_WRITES * RasterEngine__ROW_WRITE_BYTES + RasterEngine__ROW_STORE_BYTES

; Shared raster geometry; both banks retain matching page phases and row offsets.
RasterEngine__PLAYFIELD_LEFT = 48
; Distance from a row tail to the two address bytes of the final STA absolute.
ROW_ADDRESS_LOW_BACK = RasterEngine__ROW_WRITE_BYTES - RasterEngine__ROW_REGISTER_OFFSET
ROW_ADDRESS_HIGH_BACK = ROW_ADDRESS_LOW_BACK - 1
.assert GraphicsDriver__ColorRegister__PF3 = <HW_GTIA_COLPF3, error, "PF3 register ID mismatch"
.assert (<raster_bank_0) = (<raster_bank_1), lderror, "raster bank page offsets differ"
.assert (raster_player_slots_0_0-raster_bank_0) = (raster_player_slots_1_0-raster_bank_1), lderror, "raster row offsets differ"

.segment "CODE"

; At startup, disable NMI/DMA before installing the NMI dispatcher.
.export RasterEngine__initialize
.proc RasterEngine__initialize
        lda     #0
        sta     HW_ANTIC_NMIEN
        sta     HW_ANTIC_DMACTL
        lda     #<RasterEngine__nmi
        sta     CPU_NMI_VECTOR
        lda     #>RasterEngine__nmi
        sta     CPU_NMI_VECTOR+1
        rts
.endproc

; X selects a physical row. Return the inactive scene write count in A.
.macro rasterLoadInactiveCount
        .local bank1, done
        lda     FrameDriver__shownRaster
        beq     bank1
        lda     RasterEngine__ownCounts0,x
        jmp     done
bank1:
        lda     RasterEngine__ownCounts1,x
done:
.endmacro

; Preparation validates the count against each row capacity.
; The first copied byte is also the entry point. An empty row enters at the tail.
; After swap, copy FRONT to BACK before ready clears. Rebuild BACK's entry operand.
; Leave inactive slots and player/control code untouched. Clobbers A/X/Y/flags,
; uses no scratch; do not nest synchronization or commit.
; Copy the count and active slots and set the low byte of the destination jump.
.macro rasterSyncOwnRow front, back, part, offsets
        .local  copy, done, slots, tail
        slots = .ident(.sprintf("raster_own_slots_%d_%d", back, part))
        tail = .ident(.sprintf("raster_own_tail_%d_%d", back, part))
        ldx     .ident(.sprintf("RasterEngine__ownCounts%d", front))+part
        stx     .ident(.sprintf("RasterEngine__ownCounts%d", back))+part
        ldy     offsets,x
        tya
        clc
        adc     #<slots
        sta     .ident(.sprintf("raster_own_entry_%d_%d", back, part))+1
        cpy     #(tail-slots)
        beq     done
copy:
        lda     .ident(.sprintf("raster_own_slots_%d_%d", front, part)),y
        sta     slots,y
        iny
        cpy     #(tail-slots)
        bne     copy
done:
.endmacro

; Synchronize the scene-owned slots of every row from the front bank to the back.
.macro rasterSyncOwnRows front, back
        ; Empty rows may point into Player code. Restore every target to the scene page.
        .local scene
        scene = .ident(.sprintf("raster_bank_%d", back))
        lda     #>scene
        .repeat ::RasterEngine__ROW_COUNT, row
            .assert .ident(.sprintf("raster_own_tail_%d_%d", back, row))-scene < 256, error, "Scene tail outside first page"
            sta     .ident(.sprintf("raster_own_entry_%d_%d", back, row))+2
        .endrepeat
        rasterSyncOwnRow front, back, 0, RasterEngine__OWN_ROW_OFFSETS
        rasterSyncOwnRow front, back, 1, RasterEngine__PREFETCH_OFFSETS
        .repeat ::RasterEngine__ROW_COUNT-2, lower
        rasterSyncOwnRow front, back, lower+2, RasterEngine__SINGLE_WRITE_PREFETCH_OFFSETS
        .endrepeat
.endmacro

; VBI only. Synchronize the inactive scene rows after swapping banks.
.export RasterEngine__synchronize
.proc RasterEngine__synchronize
        lda     FrameDriver__shownRaster
        bne     from1
        jmp     from0
from1:
        rasterSyncOwnRows 1, 0
        rts
from0:
        rasterSyncOwnRows 0, 1
        rts
.endproc

; Each scene row reserves eight bytes after its trailing jump.
; Zero writes skip the entire slot area including WSYNC. Nonempty rows
; enter at the first active load and execute the prefetched stores.
RASTER_SCENE_TRAILER_BYTES = 8
OPCODE_NOP = $ea
OPCODE_JMP_ABSOLUTE = $4c
JMP_OPERAND_BYTES = 2
; Reserve one scene row and its trailer in the active bank segment.
.macro rasterDefineRow bank, part, capacity, extra
.ident(.sprintf("raster_own_entry_%d_%d", bank, part)):
        jmp     .ident(.sprintf("raster_own_tail_%d_%d", bank, part))
.ident(.sprintf("raster_own_slots_%d_%d", bank, part)):
        .res    capacity*RasterEngine__ROW_WRITE_BYTES+extra,OPCODE_NOP
.ident(.sprintf("raster_own_tail_%d_%d", bank, part)):
        jmp     .ident(.sprintf("raster_player_tail_%d_%d", bank, part))
        .res    RASTER_SCENE_TRAILER_BYTES,OPCODE_NOP
.endmacro

.repeat PlayerGraphicsDriver__BANK_COUNT, bank
.segment .sprintf("RASTER_CODE%d", bank)
.ident(.sprintf("raster_bank_%d", bank)):
        rasterDefineRow bank, 0, RasterEngine__TOP_ROW_WRITES, 0
        rasterDefineRow bank, 1, RasterEngine__PLAYFIELD_ROW_WRITES, RasterEngine__ROW_STORE_BYTES
        .repeat ::RasterEngine__ROW_COUNT-2, lower
        rasterDefineRow bank, lower+2, RasterEngine__LOWER_ROW_WRITES, RasterEngine__ROW_STORE_BYTES
        .endrepeat
.ident(.sprintf("raster_scene_end_%d", bank)):
.endrepeat
; All scene entries, slots and tail jump operands share the bank base page.
; Player code extends beyond it and still needs full addresses.
RASTER_SCENE_BYTES = raster_scene_end_0-raster_bank_0
.assert <raster_bank_0 = 0, lderror, "Scene rows must start at a page boundary"
.assert RASTER_SCENE_BYTES <= 256, error, "Scene rows exceed the bank base page"
.assert raster_scene_end_1-raster_bank_1 = RASTER_SCENE_BYTES, error, "Scene bank sizes differ"

.segment "CODE"

; Hardware NMI entry: dispatch ANTIC DLI work or tail-call the VBI service.
; Interrupt-stack/RTI contract only; never enter through an ordinary JSR.
.export RasterEngine__nmi
.proc RasterEngine__nmi
        pha
        lda     HW_ANTIC_NMIST
        bpl     raster_player_vbi
        txa
        pha
        tya
        pha
raster_dli_jump:
        jmp     raster_own_entry_0_1                  ; SELF MODIFYING CODE
.endproc

raster_dli_jump = RasterEngine__nmi::raster_dli_jump  ; SELF MODIFYING CODE

; Scene entry with DLI disabled. Seed the first dispatch before enabling DLI.
.macro rasterResetDispatch
        lda     #<raster_own_entry_0_1
        sta     raster_dli_jump+1
        lda     #>raster_own_entry_0_1
        sta     raster_dli_jump+2
.endmacro

; Save this bank's next scene row and redirect dispatch to the first extra DLI.
; Title VBI or Board header only, once per chain. Clobbers A and N/Z, preserves X.
.macro rasterInsertOverlays
        lda     raster_dli_jump+1
        sta     raster_resume_scene+1
        lda     raster_dli_jump+2
        sta     raster_resume_high+1
        lda     #<overlay_irq
        sta     raster_dli_jump+1
        lda     #>overlay_irq
        sta     raster_dli_jump+2
.endmacro

; Finish the last overlay DLI with the target saved in these immediate operands.
.macro rasterResumeScene
raster_resume_scene:
        lda     #0
        sta     raster_dli_jump+1
raster_resume_high:
        lda     #0
        sta     raster_dli_jump+2
        jmp     raster_player_dli_return
.endmacro

raster_dli_empty:
        jmp     raster_player_dli_return

raster_player_vbi:
        pla
        jmp     VBIService__service

raster_player_dli_return:
        lda     #0
        sta     HW_ANTIC_NMIRES
        pla
        tay
        pla
        tax
        pla
        rti

; Each Player tail selects the next DLI entry. The top returns to VBI.
.repeat PlayerGraphicsDriver__BANK_COUNT, bank
.segment .sprintf("RASTER_CODE%d", bank)
.repeat RasterEngine__ROW_COUNT, part
.ident(.sprintf("raster_player_slots_%d_%d", bank, part)):
.if part = 0
        .res    RasterEngine__PLAYER_TOP_BYTES,OPCODE_NOP
.else
        .res    RasterEngine__PLAYER_DLI_BYTES,OPCODE_NOP
.endif
.ident(.sprintf("raster_player_tail_%d_%d", bank, part)):
.if part+1 < RasterEngine__ROW_COUNT
        lda     .ident(.sprintf("raster_own_entry_%d_%d", bank, part+1))+1
        sta     raster_dli_jump+1
        lda     .ident(.sprintf("raster_own_entry_%d_%d", bank, part+1))+2
.else
        lda     #<raster_dli_empty
        sta     raster_dli_jump+1
        lda     #>raster_dli_empty
.endif
        sta     raster_dli_jump+2
.if part = 0
        rts
.elseif part = 1
        jmp     overlay_header
.elseif part = 2
        jmp     raster_board_status
.elseif part = 5
        jmp     raster_card_status
.else
        jmp     raster_player_dli_return
.endif
.endrepeat
.endrepeat

.segment "CODE"

; zx02_source points to the terminating word. The row counts follow the color offsets.
; Uses A/X/Y and R12 while display DMA is off. Both banks share the operand list.
.proc RasterEngine__setupScene
        ldy     #2
color: lda     (zx02_source),y
        iny
        tax
        beq     counts
        sty     KernelRegisters__R12
        ldy     raster_bank_0,x
        lda     ColorMap__NTSC,y
        sta     raster_bank_0,x
        sta     raster_bank_1,x
        ldy     KernelRegisters__R12
        jmp     color

        ; The offset terminator leaves X at zero for the first row.
counts: lda     (zx02_source),y
        sta     RasterEngine__ownCounts0,x
        sta     RasterEngine__ownCounts1,x
        iny
        inx
        cpx     #RasterEngine__ROW_COUNT
        bne     counts
        rts
.endproc

; Reposition P0/P1 after the playfield, before the first status pixels.
raster_card_status:
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__CARD
        beq     raster_status_icons
        jmp     raster_player_dli_return
raster_board_status:
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__BOARD
        bne     raster_status_done
raster_status_icons:
        lda     #RasterEngine__PLAYFIELD_LEFT+STATUS_LIVES_X
        sta     HW_GTIA_HPOSP0
        lda     #RasterEngine__PLAYFIELD_LEFT+STATUS_VEGETABLE_X
        sta     HW_GTIA_HPOSP1
        lda     ColorMap__NTSC+STATUS_ICON_COLOR
        sta     HW_GTIA_COLPM0
        sta     HW_GTIA_COLPM1
raster_status_done:
        jmp     raster_player_dli_return

; The two banks have identical row offsets. Scene jump operands fit on
; the first page. Player tails need both bytes of their offset.
.macro rasterRowOffsets prefix, offset, selectByte
        .repeat RasterEngine__ROW_COUNT, part
            .byte selectByte(.ident(.sprintf("%s_0_%d", prefix, part))-raster_bank_0+offset)
        .endrepeat
.endmacro

RasterEngine__PLAYER_TAIL_LOW:
        rasterRowOffsets "raster_player_tail", 0, <
RasterEngine__PLAYER_TAIL_HIGH:
        rasterRowOffsets "raster_player_tail", 0, >
RasterEngine__TAIL_OPERAND:
        rasterRowOffsets "raster_own_tail", 1, <
RasterEngine__ENTRY_OPERAND:
        rasterRowOffsets "raster_own_entry", 1, <
