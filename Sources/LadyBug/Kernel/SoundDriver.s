;
; SoundDriver.s
; LadyBug
;
; Plays sound effects and music during vertical blank.
;
; Ownership: Commit one pending request and advance each POKEY channel per VBI.
; Dependencies: SoundDriver state and admission policy, SoundBank tracks.
; Clobbers A, X, Y and flags.
;

.assert SoundBank__RECORD_BYTES = SoundDriver__AUDIO_RECORD_BYTES, error, "POKEY record stride"
.assert SoundBank__CHANNEL_COUNT = SoundDriver__AUDIO_CHANNELS, error, "POKEY channel count"
.assert SoundBank__SOUND_COUNT = SoundDriver__AUDIO_SOUNDS, error, "Sound count"

.segment "CODE"

; VBI only. Admission selected the four tracks starting at tableOffset.
; X indexes the bank. Y steps through cursor pairs. Missing tracks leave
; the playing channel untouched.
.export SoundDriver__installTracks
.proc SoundDriver__installTracks
        ldx     SoundDriver__tableOffset
        ldy     #0
@track:
        lda     SoundBank__HIGH,x
        beq     @next
        sta     SoundDriver__audioPointerBytes+1,y
        lda     SoundBank__LOW,x
        sta     SoundDriver__audioPointerBytes,y

        ; Duration and owner use the channel index, half the cursor offset.
        tya
        lsr     A
        tay
        lda     #0
        sta     SoundDriver__audioDuration,y
        lda     SoundDriver__soundId
        sta     SoundDriver__audioOwner,y
        tya
        asl     A
        tay
@next:
        inx
        iny
        iny
        cpy     #SoundDriver__AUDIO_POINTER_BYTES
        bne     @track
        rts
.endproc

.export SoundDriver__commit
.proc SoundDriver__commit
        lda     SoundDriver__audioState
        cmp     #SoundDriver__State__READY
        bne     @playback
        jsr     SoundDriver__admit
        lda     #SoundDriver__State__IDLE
        sta     SoundDriver__audioState

@playback:
        ldx     #0

; X is the channel. Held notes only count down. A zero cursor high byte means idle.
@step:
        lda     SoundDriver__audioDuration, x
        bne     @count_down
        txa
        asl     A
        tay
        lda     SoundDriver__audioPointerBytes+1, y
        beq     @next_channel
        sta     SoundDriver__audioPointer__hi
        lda     SoundDriver__audioPointerBytes, y
        sta     SoundDriver__audioPointer__lo

; Save the channel and reuse X for the cursor and POKEY register pair.
        stx     SoundDriver__channel
        tya
        tax

        ldy     #0
        lda     (SoundDriver__audioPointer__lo), y
        bne     @play_note
        stx     SoundDriver__channelByteOffset
        jsr     SoundDriver__silence
        ldx     SoundDriver__channel
        jmp     @next_channel

; A holds the duration. Write frequency before control, then advance the cursor.
@play_note:
        ldy     SoundDriver__channel
        sta     SoundDriver__audioDuration, y
        ldy     #1
        lda     (SoundDriver__audioPointer__lo), y
        sta     SoundDriver__pokeyRegisters, x
        iny
        lda     (SoundDriver__audioPointer__lo), y
        sta     SoundDriver__pokeyRegisters+1, x

        clc
        lda     SoundDriver__audioPointer__lo
        adc     #SoundDriver__AUDIO_RECORD_BYTES
        sta     SoundDriver__audioPointerBytes, x
        bcc     :+
        inc     SoundDriver__audioPointerBytes+1, x
:
        ldx     SoundDriver__channel
; The first tick of a new note counts toward its duration.
@count_down:
        dec     SoundDriver__audioDuration, x
@next_channel:
        inx
        cpx     #SoundDriver__AUDIO_CHANNELS
        bne     @step
        rts
.endproc
