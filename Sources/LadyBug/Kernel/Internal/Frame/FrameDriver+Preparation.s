;
; FrameDriver+Preparation.s
; LadyBug
;
; Opens and submits frames and guards drawing operations.
;
; Ownership: preparation order and rejection of invalid work.
; Dependencies: image submissions, tiles, raster staging and frame state.
;

.segment "CODE"

; Drawing entry guards. Only foreground changes imageState. A VBI releasing
; the other path cannot grant access to its queue or banks.
; The queue guard leaves imageState in A for the caller's scene checks.
.macro frameGuardQueueDrawing done
        lda     FrameDriver__ready
        jne     done
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        jcs     done
.endmacro

; Check whether tile or text drawing can proceed during frame building or dark scene setup.
.macro frameGuardSceneDrawing
        .local  allowed
        frameGuardQueueDrawing ::frame_return
        cmp     #FrameDriver__State__BUILDING
        beq     allowed
        cmp     #FrameDriver__State__ACCEPTED
        beq     :+
        lda     SceneLoader__displayDark
        bne     allowed
:
        jmp     ::frame_fail
allowed:
.endmacro

; Guard writes to the player and raster banks during frame preparation.
.macro frameGuardBankDrawing
        .local  allowed
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING_PLAYER
        beq     allowed
        cmp     #FrameDriver__State__BUILDING
        bne     :+
        lda     FrameDriver__splitPublication
        beq     allowed
        rts
:
        lda     FrameDriver__ready
        jeq     ::frame_fail
        rts
allowed:
.endmacro

; Only a coordinated Title frame may replace its players and use the
; Easter egg transfer allowance. Reject before changing either resource.
.macro frameAdmitEasterEgg
        .local unavailable, admitted
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING
        bne     unavailable
        lda     FrameDriver__splitPublication
        bne     unavailable
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__TITLE
        beq     admitted
unavailable:
        rts
admitted:
        lda     #<FrameDriver__EASTER_EGG_TRANSFER_CYCLES
        sta     FrameDriver__budget__lo
        lda     #>FrameDriver__EASTER_EGG_TRANSFER_CYCLES
        sta     FrameDriver__budget__hi
.endmacro

; ColorDriver has validated and patched the PF3 operand. Preserve the saved Board state.
.macro frameMarkPlayerColorStaged
        lda     FrameDriver__playerPreparationState
        ora     #FrameDriver__PLAYER_COLOR_STAGED_FLAG
        sta     FrameDriver__playerPreparationState
.endmacro

; Both queue paths can start only from IDLE or ACCEPTED after ready clears.
.macro frameGuardQueueEntry busy
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING
        beq     busy
        cmp     #FrameDriver__State__BLOCKED
        bcs     busy
.endmacro

; Coordinated entry requires both paths idle. Never replace an open queue.
.export FrameDriver__beginFrame
.proc FrameDriver__beginFrame
        lda     FrameDriver__ready
        ora     FrameDriver__playerReady
        bne     frame_return
        frameGuardQueueEntry frame_return
        lda     #0
        jsr     SoftSpriteDriver__clearSubmissions
        sta     FrameDriver__splitPublication
        jsr     PlayerGraphicsDriver__clearSubmissions
        jmp     FrameDriver__beginPreparation
.endproc

; Open the Play board queue while leaving both player banks available.
; Return A=1 on admission, A=0 if the queue cannot be opened.
.export FrameDriver__beginPlayfieldFrame
.proc FrameDriver__beginPlayfieldFrame
        lda     FrameDriver__ready
        bne     in_use
        frameGuardQueueEntry in_use
        lda     FrameDriver__beginPlayfieldFrame__due
        sta     FrameDriver__playfieldDue
        lda     #1
        sta     FrameDriver__splitPublication
        lda     #0
        jsr     SoftSpriteDriver__clearSubmissions
        jsr     FrameDriver__beginPreparation
        lda     #1
        rts
in_use:
        lda     #0
        rts
.endproc

; Shared drawing-driver exit: return to the original drawing/frame caller.
.proc frame_return
        rts
.endproc

; Mark preparation BLOCKED and preserve carry for callers reporting failure.
; Cross-file internal label in the same assembly unit; no linker export is needed.
.proc frame_fail
        lda     #FrameDriver__State__BLOCKED
        sta     FrameDriver__imageState
        rts
.endproc

; Foreground only. The caller verified ownership of the open queue.
; Return A=1 only when this handoff succeeds, A=0 on rejection.
.export FrameDriver__finishQueue
.proc FrameDriver__finishQueue
        jsr     TileDriver__build
        bcs     rejected
        lda     FrameDriver__splitPublication
        bne     compose_sprites
        ; Software-sprite work requires the conservative early transfer.
        lda     SoftSpriteDriver__state+SoftSpriteState::active
        beq     :+
        lda     #0
        sta     FrameDriver__firstSafeLine
:
        jsr     FrameDriver__stagePlayers
        bcs     rejected
compose_sprites:
        jsr     PlayerGraphicsDriver__planOverlays
        jsr     SoftSpriteDriver__compose
        ; Sprites are the last readers of this frame's pending tile pixels.
        lda     #0
        sta     TileDriver__state+TileState::recomposed_count
        jsr     FrameDriver__finalizeCells
        jmp     FrameDriver__submitPreparedFrame
rejected:
        lda     #0
        rts
.endproc

; Foreground only. The visible bank stays fixed until the player work is sealed.
; C clear after both banks are staged. Equality with BLOCKED returns C set.
.proc FrameDriver__stagePlayers
        jsr     FrameDriver__beginSynchronizedFrame
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        beq     blocked
        jsr     PlayerGraphicsDriver__stageInactiveBank
        clc
blocked:
        rts
.endproc

; Live Play only, after its initial complete frame has published.
; The Play board queue may be sealed while foreground prepares the player banks.
; Return A=1 on admission, A=0 if the player banks are unavailable.
.export FrameDriver__beginPlayerFrame
.proc FrameDriver__beginPlayerFrame
        lda     FrameDriver__playerReady
        ora     FrameDriver__playerPreparationState
        bne     in_use
        ; The two paths share preparation scratch and cycle accounting.
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING
        beq     in_use
        lda     FrameDriver__sceneReady
        beq     in_use
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__BOARD
        bne     in_use
        ; A coordinated queue owns both banks and still needs the working charge.
        lda     FrameDriver__splitPublication
        bne     open_player
        lda     FrameDriver__ready
        bne     in_use
        lda     #1
        sta     FrameDriver__splitPublication
open_player:
        lda     FrameDriver__beginPlayerFrame__due
        sta     FrameDriver__playerDue
        jsr     PlayerGraphicsDriver__clearSubmissions
        ldx     FrameDriver__imageState
        inx
        stx     FrameDriver__playerPreparationState
        lda     #FrameDriver__State__BUILDING_PLAYER
        sta     FrameDriver__imageState
        lda     #FrameDriver__NO_OCCUPIED_LINE
        sta     FrameDriver__firstSafeLine
        ; Include publication of the PF3 operand in both banks and its call.
        lda     #FrameDriver__BASE_PUBLICATION_CYCLES+FrameDriver__PLAYER_COLOR_CYCLES
        sta     FrameDriver__cost__lo
        lda     #0
        sta     FrameDriver__cost__hi
        lda     #1
        rts
in_use:
        lda     #0
        rts
.endproc

; Restore the board state. Only validated banks with a staged PF3 operand are
; handed to VBI. A=1 means accepted, including if VBI has already published them.
.export FrameDriver__submitPlayerFrame
.proc FrameDriver__submitPlayerFrame
        lda     FrameDriver__playerPreparationState
        beq     not_open
        bpl     restore_board_state
        ; A later drawing failure can leave the PF3 flag set.
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING_PLAYER
        bne     restore_board_state
        jsr     PlayerGraphicsDriver__stagePair
        bcs     staged
        jsr     FrameDriver__stagePlayers
        bcs     restore_board_state
staged:
        lda     FrameDriver__cost__lo
        sta     FrameDriver__playerCost__lo
        lda     FrameDriver__cost__hi
        sta     FrameDriver__playerCost__hi
        jsr     restore_board_state
        lda     #1
        sta     FrameDriver__playerReady
        rts
restore_board_state:
        lda     FrameDriver__playerPreparationState
        and     #(255 - FrameDriver__PLAYER_COLOR_STAGED_FLAG)
        tax
        dex
        stx     FrameDriver__imageState
        lda     #0
        sta     FrameDriver__playerPreparationState
        rts
not_open:
        rts
.endproc
