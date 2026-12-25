;
; PlayerRasterDriver+Planning.s
; LadyBug
;
; Schedules player register writes within safe raster windows.
;
; Ownership: player assignments, GTIA write order and row timing.
; Dependencies: image descriptors, scene timing tables and foreground scratch.
;

; Scene IDs index ROW_SCENE_OFFSET and the corresponding groups in ROW_BASE.
.assert GraphicsDriver__Scene__BOARD = GraphicsDriver__Scene__TITLE+1, error, "Board must follow Title in raster tables"
.assert GraphicsDriver__Scene__CARD = GraphicsDriver__Scene__BOARD+1, error, "Card must follow Board in raster tables"
.assert GraphicsDriver__Scene__INSTRUCTION = GraphicsDriver__Scene__CARD+1, error, "Instruction must follow Card in raster tables"
.assert GraphicsDriver__Scene__INSTRUCTION+1 = PlayerRasterDriver__ROW_SCENES, error, "Raster tables must cover all base scenes"

SCANLINE_CYCLES = 114

; General staging owns the drawing workspace from prepareFlow through the last encoded row.
; Flow spans rows. The three write arrays are rebuilt per row. VBI never borrows this space.
.export plan_registers, plan_values, plan_planes, plan_old, plan_events, plan_current, plan_remaining
plan_registers = KernelScratch__drawing
plan_values    = plan_registers + RasterEngine__PLAYER_TOP_WRITES
plan_planes    = plan_values + RasterEngine__PLAYER_TOP_WRITES
plan_old       = plan_planes + RasterEngine__PLAYER_TOP_WRITES
plan_events    = plan_old + PlayerGraphicsDriver__PLAYER_COUNT
plan_current   = plan_events + RasterEngine__ROW_COUNT
plan_remaining = plan_current + PlayerGraphicsDriver__PLAYER_COUNT
.assert plan_remaining + PlayerGraphicsDriver__PLAYER_COUNT <= KernelScratch__drawing + KERNEL_DRAWING_WORKSPACE_BYTES, error, "Raster plan exceeds drawing workspace"

; Local aliases for the shared foreground registers.
; Foreground only; release these views before PMG staging or sprite composition.
; VBI/DLI/audio use separate scratch. These aliases allocate no additional RAM.

; Row-planning phase: player/plane iteration, old/new row codes and GTIA writes.
; R10..R13 hold the sort keys during insertion.
planner_player    = KernelRegisters__R0
planner_old       = KernelRegisters__R2
planner_new       = KernelRegisters__R3
planner_first     = KernelRegisters__R4
planner_register  = KernelRegisters__R5
planner_value     = KernelRegisters__R6
planner_word0     = KernelRegisters__R10
planner_word1     = KernelRegisters__R12

; Window-building phase: row/player/plane iteration, glyph scanning and limits.
; The candidate scanline and cycle each fit one byte. R10 holds the descriptor start.
window_index  = KernelRegisters__R1
window_player = KernelRegisters__R3
window_point  = KernelRegisters__R5
window_band   = KernelRegisters__R8
window_value  = KernelRegisters__R9

; Foreground planner: descriptors/blends become bounded GTIA writes and safe windows.
.segment "RODATA"

PlayerRasterDriver__FLOW_BANDS:
        .byte   TITLE_RASTER_ROWS, BOARD_RASTER_ROWS, CARD_RASTER_ROWS, INSTRUCTION_RASTER_ROWS
PlayerRasterDriver__FLOW_PLAYER_BITS:
        .byte   1, 2, 4, 8

.segment "CODE"

; Qualify shared exits with :: so long-branch macros can see their defined addresses
; inside procedure scopes and retain short branches when they fit.
.proc row_plan_return
        rts
.endproc

.proc row_plan_fail
        jmp     ::frame_fail
.endproc

; Stage has checked the frame and player indices. Descriptors stay fixed through encoding.
.export PlayerRasterDriver__prepareFlow
.proc PlayerRasterDriver__prepareFlow
        ldy     SceneLoader__baseScene
        cpy     #PlayerRasterDriver__ROW_SCENES
        jcs     ::row_plan_fail
        ; Check the decoded band count before touching any inactive row.
        lda     PlayerGraphicsDriver__bandCount
        cmp     PlayerRasterDriver__FLOW_BANDS,y
        jne     ::row_plan_fail
        ldx     #0
pf_clear_players:
        lda     #PlayerRasterDriver__FLOW_NONE
        sta     plan_current, x
        lda     #0
        sta     plan_remaining, x
        inx
        cpx     #PlayerGraphicsDriver__PLAYER_COUNT
        bne     pf_clear_players
        ldx     #0
pf_clear_events:
        sta     plan_events, x
        inx
        cpx     #RasterEngine__ROW_COUNT
        bne     pf_clear_events
        ldx     #0
pf_plane:
        cpx     PlayerGraphicsDriver__objectCount
        jeq     ::row_plan_return
        ; first < end <= bandCount also bounds first.
        lda     PlayerGraphicsDriver__objectFirstBand,x
        sta     planner_first
        cmp     PlayerGraphicsDriver__objectEndBand,x
        jcs     ::row_plan_fail
        lda     PlayerGraphicsDriver__objectEndBand,x
        cmp     PlayerGraphicsDriver__bandCount
        bcc     pf_band_valid
        jne     ::row_plan_fail
pf_band_valid:
        lda     PlayerGraphicsDriver__objectPlayer,x
        tay
        lda     plan_current, y
        cmp     #PlayerRasterDriver__FLOW_NONE
        beq     pf_head
        sty     planner_player
        tay
        lda     planner_first
        cmp     PlayerGraphicsDriver__objectFirstBand,y
        ldy     planner_player
        bcs     pf_count
pf_head:
        txa
        sta     plan_current, y
pf_count:
        lda     plan_remaining, y
        clc
        adc     #1
        sta     plan_remaining, y
        lda     PlayerGraphicsDriver__objectEndBand,x
        cmp     #RasterEngine__ROW_COUNT
        bcs     pf_next
        sta     planner_first
        lda     PlayerRasterDriver__FLOW_PLAYER_BITS,y
        ldy     planner_first
        ora     plan_events, y
        sta     plan_events, y
pf_next:
        inx
        jmp     pf_plane
.endproc

; Hardware ordering key: (first visible line +1, x); PRIOR-on is 0,
; invisible/PRIOR-off 257. A=register, X=value, Y=descriptor; A/X=key, Y=x.
.proc plan_key
        cmp     #PlayerRasterDriver__WINDOW_PRIOR
        beq     pk_prior
plane:
        cpy     #PlayerRasterDriver__FLOW_NONE
        beq     pk_none
        tya
        tax
        ldy     PlayerGraphicsDriver__objectX,x
        lda     PlayerRasterDriver__planeDrawn,x
        beq     pk_invisible
        lda     PlayerRasterDriver__planeFirstDrawn,x
        clc
        adc     #1
        ldx     #0
        bcc     pk_visible
        inx
pk_visible:
        rts
pk_none:
        ldy     #0
pk_invisible:
        lda     #1
        ldx     #1
        rts
pk_prior:
        txa
        and     #PlayerRasterDriver__WINDOW_BLEND
        beq     pk_none
        lda     #0
        tax
        tay
        rts
.endproc

; Insert (planner_register, planner_value, planner_new) stably. Scalar scratch holds keys only
; during this call; producer player/old/new/scan state remains untouched.
.proc plan_append
        ; producePlayerRow bounds the whole row before the first insertion.
        lda     PlayerRasterDriver__playerCount
        sta     planner_word1+1
        beq     pa_store
        lda     planner_register
        ldx     planner_value
        ldy     planner_new
        jsr     plan_key
        sta     planner_word0
        stx     planner_word0+1
        sty     planner_word1
pa_previous:
        ldx     planner_word1+1
        beq     pa_store
        ; PRIOR is inserted last and GRACTL bypasses the sort. Previous
        ; HPOS and color writes need only their plane descriptor in Y.
        ldy     plan_planes-1,x
        jsr     plan_key::plane
        cpx     planner_word0+1
        bcc     pa_store
        bne     pa_shift
        cmp     planner_word0
        bcc     pa_store
        bne     pa_shift
        cpy     planner_word1
        bcc     pa_store
        beq     pa_store
pa_shift:
        ; Shift the predecessor into the open slot and move the slot left.
        ldx     planner_word1+1
        dex
        lda     plan_registers,x
        sta     plan_registers+1,x
        lda     plan_values,x
        sta     plan_values+1,x
        lda     plan_planes,x
        sta     plan_planes+1,x
        stx     planner_word1+1
        jmp     pa_previous
pa_store:
        ldx     planner_word1+1
        lda     planner_register
        sta     plan_registers, x
        lda     planner_value
        sta     plan_values, x
        lda     planner_new
        sta     plan_planes, x
        inc     PlayerRasterDriver__playerCount
        rts
.endproc

; Stage calls only for a live frame and a physical row below the validated band count.
.export PlayerRasterDriver__producePlayerRow
.proc PlayerRasterDriver__producePlayerRow
        lda     #0
        sta     PlayerRasterDriver__playerCount
        ldx     PlayerRasterDriver__playerPart
        jne     pr_events
        ; At most one pair per player and one PRIOR. Only the top adds GRACTL.
        .assert 2 * PlayerGraphicsDriver__PLAYER_COUNT + 1 <= RasterEngine__PLAYER_DLI_WRITES, error, "DLI capacity"
        .assert RasterEngine__PLAYER_DLI_WRITES + 1 <= RasterEngine__PLAYER_TOP_WRITES, error, "top capacity"
        ; The selected player count also bounds in-place pair expansion.
        lda     player_dynamic_limit
        cmp     #PMG_RETAINED_FIRST
        beq     pr_top
        cmp     #PlayerGraphicsDriver__PLAYER_COUNT
        jne     ::row_plan_fail
        ; X starts at zero from playerPart. Even absent players emit one HPOS,
        ; so the count after insertion selects the next player until expansion.
        .assert PlayerRasterDriver__FLOW_HPOS = 0, error, "HPOS register equals player index"
pr_top:
        ldy     plan_current,x
        sty     planner_new
        lda     #0
        cpy     #PlayerRasterDriver__FLOW_NONE
        beq     pr_top_x
        lda     PlayerGraphicsDriver__objectX,y
pr_top_x:
        sta     planner_value
        stx     planner_register
        jsr     plan_append
        ldx     PlayerRasterDriver__playerCount
        cpx     player_dynamic_limit
        bne     pr_top
        ; Expand in place from the back. X reads sorted HPOS entries, Y fills pairs.
        ; The color follows its HPOS even when several players share a key.
        txa
        asl
        tay
        ; Reserve the leading PRIOR slot if either band needs blending.
        ; Keep the submitted band flags unchanged.
        lda     PlayerGraphicsDriver__submittedBlend
        ora     PlayerGraphicsDriver__submittedBlend+1
        beq     :+
        iny
:
        sty     PlayerRasterDriver__playerCount
pr_expand_pair:
        dex
        dey
        lda     plan_planes,x
        sta     plan_planes,y
        sta     plan_planes-1,y
        stx     planner_player
        tax
        lda     #0
        cpx     #PlayerRasterDriver__FLOW_NONE
        beq     :+
        lda     PlayerGraphicsDriver__objectColor,x
:
        sta     plan_values,y
        ldx     planner_player
        lda     plan_registers,x
        sta     plan_registers-1,y
        clc
        adc     #PlayerRasterDriver__WINDOW_COLOR_FIRST
        sta     plan_registers,y
        dey
        lda     plan_values,x
        sta     plan_values,y
        cpx     #0
        bne     pr_expand_pair
        ; Y is the number of leading slots left after expanding all pairs.
        lda     #PlayerRasterDriver__FLOW_PRIOR_OVER
        cpy     #0
        beq     pr_top_over
        ora     #PlayerRasterDriver__WINDOW_BLEND
        sta     PlayerRasterDriver__flowPrior
        sta     plan_values
        lda     #PlayerRasterDriver__WINDOW_PRIOR
        sta     plan_registers
        lda     #PlayerRasterDriver__FLOW_NONE
        sta     plan_planes
        jmp     pr_gractl
pr_top_over:
        ; Without blending, sort PRIOR-off with the pairs even on the first row.
        jsr     pr_append_prior
pr_gractl:
        ldx     PlayerRasterDriver__playerCount
        lda     #PlayerRasterDriver__FLOW_GRACTL
        sta     plan_registers, x
        lda     #PlayerRasterDriver__FLOW_GRACTL_PLAYERS
        sta     plan_values, x
        lda     #PlayerRasterDriver__FLOW_NONE
        sta     plan_planes, x
        inc     PlayerRasterDriver__playerCount
        rts
pr_events:
        ; A is still zero from row entry. Events can emit zero, one or two
        ; writes per player, so their player index is independent of the count.
        sta     planner_player
        ldy     PlayerRasterDriver__playerPart
        lda     plan_events, y
        jeq     pr_prior
pr_player:
        ldy     PlayerRasterDriver__playerPart
        ldx     planner_player
        lda     plan_events, y
        and     PlayerRasterDriver__FLOW_PLAYER_BITS,x
        jeq     pr_next_player
        lda     plan_current, x
        cmp     #PlayerRasterDriver__FLOW_NONE
        jeq     ::row_plan_fail
        sta     planner_old
        tay
        lda     PlayerGraphicsDriver__objectEndBand,y
        cmp     PlayerRasterDriver__playerPart
        jne     ::row_plan_fail
        lda     plan_remaining, x
        jeq     ::row_plan_fail
        ; Save the outgoing plane in plan_old before selecting its replacement.
        ; Only players with scheduled writes need it for timing checks.
        lda     planner_old
        sta     plan_old,x
        lda     #PlayerRasterDriver__FLOW_NONE
        sta     planner_new
        dec     plan_remaining,x
        beq     pr_current
        lda     #PlayerRasterDriver__FLOW_NONE
        sta     planner_first
        ldx     #0
pr_find:
        cpx     PlayerGraphicsDriver__objectCount
        beq     pr_found
        lda     PlayerGraphicsDriver__objectPlayer,x
        cmp     planner_player
        bne     pr_find_next
        lda     PlayerGraphicsDriver__objectFirstBand,x
        cmp     PlayerRasterDriver__playerPart
        bcc     pr_find_next
        cmp     planner_first
        bcs     pr_find_next
        sta     planner_first
        stx     planner_new
pr_find_next:
        inx
        jmp     pr_find
pr_found:
        ldy     planner_new
        cpy     #PlayerRasterDriver__FLOW_NONE
        jeq     ::row_plan_fail
        ldx     planner_old
        lda     PlayerGraphicsDriver__objectX,y
        cmp     PlayerGraphicsDriver__objectX,x
        beq     pr_color
        sta     planner_value
        lda     planner_player
        sta     planner_register
        jsr     plan_append
pr_color:
        ldy     planner_new
        ldx     planner_old
        lda     PlayerGraphicsDriver__objectColor,y
        cmp     PlayerGraphicsDriver__objectColor,x
        beq     pr_current
        sta     planner_value
        lda     planner_player
        clc
        adc     #PlayerRasterDriver__WINDOW_COLOR_FIRST
        sta     planner_register
        jsr     plan_append
pr_current:
        ldx     planner_player
        lda     planner_new
        sta     plan_current, x
pr_next_player:
        inc     planner_player
        lda     planner_player
        cmp     #PlayerGraphicsDriver__PLAYER_COUNT
        jne     pr_player
pr_prior:
        ; Keep PRIOR last among sorted writes. plan_append relies on this order.
        lda     #PlayerRasterDriver__FLOW_PRIOR_OVER
        ldy     PlayerRasterDriver__playerPart
        ldx     PlayerGraphicsDriver__submittedBlend, y
        beq     pr_prior_value
        ora     #PlayerRasterDriver__WINDOW_BLEND
pr_prior_value:
        cmp     PlayerRasterDriver__flowPrior
        bne     pr_append_prior
        rts
pr_append_prior:
        sta     PlayerRasterDriver__flowPrior
        sta     planner_value
        lda     #PlayerRasterDriver__WINDOW_PRIOR
        sta     planner_register
        lda     #PlayerRasterDriver__FLOW_NONE
        sta     planner_new
        jmp     plan_append
.endproc

; plan_release and plan_deadline take horizontal position in A, use Y for cycles and preserve X.
; At most one scanline crossing is possible for either horizontal adjustment.
.assert 255/2 + PlayerRasterDriver__WINDOW_RELEASE_CLOCKS < 2*SCANLINE_CYCLES, error, "Release span"
.assert 255/2 < 2*SCANLINE_CYCLES, error, "Deadline span"
LAST_SCANLINE = PlayerGraphicsDriver__BAND_LOOKUP_SIZE-1
.proc plan_clear_window
        lda     #0
        sta     PlayerRasterDriver__windowReleaseLine
        sta     PlayerRasterDriver__windowReleaseCycle
        lda     #LAST_SCANLINE
        sta     PlayerRasterDriver__windowDeadlineLine
        lda     #(SCANLINE_CYCLES-1)
        sta     PlayerRasterDriver__windowDeadlineCycle
        rts
.endproc

; Tighten the lower bound. C set means the release falls beyond the last line.
.proc plan_release
        lsr     a
        clc
        adc     #PlayerRasterDriver__WINDOW_RELEASE_CLOCKS
        cmp     #SCANLINE_CYCLES
        bcc     pw_release_cycle
        sbc     #SCANLINE_CYCLES
        inc     window_point
        beq     overflow
pw_release_cycle:
        tay
        lda     window_point
        cmp     PlayerRasterDriver__windowReleaseLine
        bcc     pw_release_done
        bne     pw_release_store
        cpy     PlayerRasterDriver__windowReleaseCycle
        bcc     pw_release_done
        beq     pw_release_done
pw_release_store:
        lda     window_point
        sta     PlayerRasterDriver__windowReleaseLine
        sty     PlayerRasterDriver__windowReleaseCycle
pw_release_done:
        clc
        rts
overflow:
        sec
        rts
.endproc

; A deadline beyond the last line cannot tighten the current upper bound.
.proc plan_deadline
        lsr
        sec
        sbc     #PlayerRasterDriver__WINDOW_DEADLINE_CLOCKS
        bcs     :+
        lda     #0
:
        cmp     #SCANLINE_CYCLES
        bcc     pw_deadline_line
        sbc     #SCANLINE_CYCLES
        inc     window_point
        beq     pw_deadline_done
pw_deadline_line:
        tay
        lda     window_point
        cmp     PlayerRasterDriver__windowDeadlineLine
        bcc     pw_deadline_store
        bne     pw_deadline_done
        cpy     PlayerRasterDriver__windowDeadlineCycle
        bcs     pw_deadline_done
pw_deadline_store:
        lda     window_point
        sta     PlayerRasterDriver__windowDeadlineLine
        sty     PlayerRasterDriver__windowDeadlineCycle
pw_deadline_done:
        rts
.endproc

.proc plan_player_window
        jsr     plan_clear_window
        ldx     window_player
        lda     plan_old, x
        cmp     PlayerGraphicsDriver__objectCount
        jcs     ::row_plan_fail
        tay
        lda     PlayerGraphicsDriver__objectPlayer,y
        cmp     window_player
        jne     ::row_plan_fail
        lda     PlayerGraphicsDriver__objectEndBand,y
        cmp     PlayerRasterDriver__playerPart
        jne     ::row_plan_fail
        lda     PlayerRasterDriver__planeDrawn, y
        beq     pw_player_new
        lda     PlayerRasterDriver__planeLastDrawn, y
        sta     window_point
        lda     PlayerGraphicsDriver__objectX,y
        jsr     plan_release
        jcs     ::row_plan_fail
pw_player_new:
        ldx     window_index
        lda     plan_planes, x
        cmp     PlayerGraphicsDriver__objectCount
        jcs     ::row_plan_fail
        tay
        lda     PlayerGraphicsDriver__objectPlayer,y
        cmp     window_player
        jne     ::row_plan_fail
        lda     PlayerGraphicsDriver__objectFirstBand,y
        cmp     PlayerRasterDriver__playerPart
        jcc     ::row_plan_fail
        lda     PlayerRasterDriver__planeDrawn, y
        jeq     ::row_plan_return
        lda     PlayerRasterDriver__planeFirstDrawn, y
        sta     window_point
        lda     PlayerGraphicsDriver__objectX,y
        jmp     plan_deadline
.endproc

; Preserve the plane index in X. Return Y at the band boundary within the validated span.
.proc plan_descriptor
        txa
        asl
        tay
        lda     PlayerGraphicsDriver__objectFirst,y
        sta     planner_word0
        lda     PlayerGraphicsDriver__objectSource,y
        sta     KernelPointers__source
        lda     PlayerGraphicsDriver__objectSource+1,y
        sta     KernelPointers__source+1
        lda     window_band
        sec
        sbc     planner_word0
        tay
        rts
.endproc

.proc plan_prior_window
        jsr     plan_clear_window
        ldx     #0
pw_prior_plane:
        cpx     PlayerGraphicsDriver__objectCount
        jeq     ::row_plan_return
        lda     PlayerGraphicsDriver__objectPlayer,x
        cmp     #PMG_RETAINED_FIRST
        bcs     pw_prior_next
        lda     PlayerRasterDriver__planeDrawn, x
        beq     pw_prior_next
        lda     window_value
        and     #PlayerRasterDriver__WINDOW_BLEND
        beq     pw_prior_release
        lda     PlayerRasterDriver__planeLastDrawn, x
        cmp     window_band
        bcc     pw_prior_next
        lda     PlayerRasterDriver__planeFirstDrawn, x
        sta     window_point
        cmp     window_band
        bcs     pw_prior_deadline
        jsr     plan_descriptor
        ; Last drawn >= band, so this immutable span contains a nonzero byte ahead.
pw_scan_first:
        lda     (KernelPointers__source),y
        bne     pw_scan_found
        iny
        jmp     pw_scan_first
pw_scan_found:
        tya
        clc
        adc     planner_word0
        sta     window_point
pw_prior_deadline:
        lda     PlayerGraphicsDriver__objectX,x
        jsr     plan_deadline
        jmp     pw_prior_next
pw_prior_release:
        lda     PlayerRasterDriver__planeFirstDrawn, x
        cmp     window_band
        bcs     pw_prior_next
        lda     PlayerRasterDriver__planeLastDrawn, x
        sta     window_point
        cmp     window_band
        bcc     pw_prior_add_release
        jsr     plan_descriptor
        ; First drawn < band guarantees a nonzero byte before the boundary.
pw_scan_last:
        dey
        lda     (KernelPointers__source),y
        beq     pw_scan_last
        tya
        clc
        adc     planner_word0
        sta     window_point
pw_prior_add_release:
        lda     PlayerGraphicsDriver__objectX,x
        jsr     plan_release
        jcs     ::row_plan_fail
pw_prior_next:
        inx
        jmp     pw_prior_plane
.endproc

; Check scene capacity and prepare release/deadline windows for this part.
; Clobbers A/X/Y and foreground scratch. Invalid rows block the frame.
.export PlayerRasterDriver__prepareRowWindows
.proc PlayerRasterDriver__prepareRowWindows
        lda     PlayerRasterDriver__playerPart
        bne     pw_dli
        ; Top has no windows. Coordinated VBI also synchronizes unused lower
        ; rows, which the active-band loop never visits.
        lda     PlayerRasterDriver__rowOwnCount
        cmp     #RasterEngine__TOP_ROW_WRITES+1
        jcs     ::row_plan_fail
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING_PLAYER
        beq     pw_done
        ldx     PlayerGraphicsDriver__bandCount
pw_unused:
        cpx     #RasterEngine__ROW_COUNT
        bcs     pw_done
        rasterLoadInactiveCount
        cmp     #RasterEngine__LOWER_ROW_WRITES+1
        jcs     ::row_plan_fail
        inx
        bne     pw_unused
pw_done:
        rts
pw_dli:
        ; Only part 1 can hold five stores. The first four meet the ordinary
        ; deadline. The fifth needs PF3's later deadline in every scene.
        lda     PlayerRasterDriver__rowOwnCount
        ldx     PlayerRasterDriver__playerPart
        cpx     #1
        beq     pw_playfield
        cmp     #RasterEngine__LOWER_ROW_WRITES+1
        bcc     pw_players
        jmp     ::row_plan_fail
pw_playfield:
        cmp     #RasterEngine__PLAYFIELD_ROW_WRITES
        bcc     pw_players
        jne     ::row_plan_fail
        lda     FrameDriver__shownRaster
        beq     pw_check_bank1
        lda     raster_own_tail_0_1-ROW_ADDRESS_LOW_BACK
        ldx     raster_own_tail_0_1-ROW_ADDRESS_HIGH_BACK
        jmp     pw_check_pf3
pw_check_bank1:
        lda     raster_own_tail_1_1-ROW_ADDRESS_LOW_BACK
        ldx     raster_own_tail_1_1-ROW_ADDRESS_HIGH_BACK
pw_check_pf3:
        cmp     #<HW_GTIA_COLPF3
        jne     ::row_plan_fail
        cpx     #>HW_GTIA_COLPF3
        jne     ::row_plan_fail
pw_players:
        lda     PlayerRasterDriver__playerCount
        beq     pw_done
        ldx     SceneLoader__baseScene
        lda     PlayerRasterDriver__ROW_SCENE_OFFSET,x
        clc
        adc     PlayerRasterDriver__playerPart
        tay
        lda     PlayerRasterDriver__ROW_BASE,y
        clc
        adc     #1
        sta     window_band
        lda     #0
        sta     window_index
        lda     #PlayerRasterDriver__FLOW_NONE
        sta     window_player
pw_player:
        lda     window_index
        cmp     PlayerRasterDriver__playerCount
        jeq     ::row_plan_return
        tax
        lda     plan_registers, x
        cmp     #PlayerRasterDriver__WINDOW_PRIOR
        beq     pw_prior
        cmp     #PlayerRasterDriver__WINDOW_COLOR_FIRST
        bcc     pw_player_number
        sec
        sbc     #PlayerRasterDriver__WINDOW_COLOR_FIRST
pw_player_number:
        cmp     #PlayerGraphicsDriver__PLAYER_COUNT
        jcs     ::row_plan_fail
        cmp     window_player
        beq     pw_output
        sta     window_player
        jsr     plan_player_window
        jmp     pw_window_checked
pw_prior:
        lda     plan_values, x
        sta     window_value
        lda     #PlayerRasterDriver__FLOW_NONE
        sta     window_player
        jsr     plan_prior_window
pw_window_checked:
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        jeq     ::row_plan_return
        ; The latest possible store already fits before the next DLI.
pw_output:
        ; Every dynamic write emits one window, including a repeated player.
        ldx     window_index
        lda     PlayerRasterDriver__windowReleaseLine
        sta     PlayerRasterDriver__rowReleaseLine, x
        lda     PlayerRasterDriver__windowReleaseCycle
        sta     PlayerRasterDriver__rowReleaseCycle, x
        lda     PlayerRasterDriver__windowDeadlineLine
        sta     PlayerRasterDriver__rowDeadlineLine, x
        lda     PlayerRasterDriver__windowDeadlineCycle
        sta     PlayerRasterDriver__rowDeadlineCycle, x
        inc     window_index
        jmp     pw_player
.endproc
