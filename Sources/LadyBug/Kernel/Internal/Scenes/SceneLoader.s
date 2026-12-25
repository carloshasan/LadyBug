;
; SceneLoader.s
; LadyBug
;
; Loads a scene and prepares its initial pixels.
;
; Ownership: scene entry, base layout selection and display setup.
; Dependencies: scene decoder, FrameDriver, RasterEngine and graphics drivers.
;

; Decoding branches on zero for Title. Credit and rewards select existing base scenes.
.assert GraphicsDriver__Scene__TITLE = 0, error, "Title must be scene zero"
.assert GraphicsDriver__Scene__TITLE_CREDIT = GraphicsDriver__Scene__INSTRUCTION+1, error, "Title Credit must follow the last base scene"
.assert GraphicsDriver__Scene__EXTRA = GraphicsDriver__Scene__TITLE_CREDIT+1, error, "Extra follows Credit"
.assert GraphicsDriver__Scene__SPECIAL = GraphicsDriver__Scene__EXTRA+1, error, "Special follows Extra"

.segment "CODE"

; Leave the scene untouched if the ID is invalid or a frame is open or pending.
; Resolve overlays to a base scene before raster setup. Credit also needs the prepared Title images.
.export SceneLoader__loadScene
.proc SceneLoader__loadScene
        lda     FrameDriver__ready
        ora     FrameDriver__playerReady
        ora     FrameDriver__playerPreparationState
        bne     scene_load_return
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BUILDING
        beq     scene_load_return
        lda     SceneLoader__loadScene__scene
        cmp     #GraphicsDriver__Scene__SPECIAL+1
        bcs     scene_load_return
        ; The outgoing status DLI still reads baseScene until reset disables NMI.
        jsr     SceneLoader__resetScene
        lda     SceneLoader__loadScene__scene
        cmp     #GraphicsDriver__Scene__TITLE_CREDIT
        bcc     load_base
        beq     credit
        lda     #GraphicsDriver__Scene__CARD
        bne     load_base
credit: lda     #GraphicsDriver__Scene__TITLE
load_base:
        sta     SceneLoader__baseScene

        ; VBI runs during decode. Bind the dark display before admitting DLIs.
        lda     #SceneLoader__ENABLE_VBI
        sta     SceneLoader__nmiEnable
        jsr     SceneLoader__decodeResources
        lda     FrameDriver__imageState
        cmp     #FrameDriver__State__BLOCKED
        bne     scene_load_return

        rasterResetDispatch
        lda     #<GraphicsDriver__displayList
        sta     HW_ANTIC_DLISTL
        lda     #>GraphicsDriver__displayList
        sta     HW_ANTIC_DLISTH
        playerBindInitialBank
        jsr     FrameDriver__completeSceneSetup
        lda     #(SceneLoader__ENABLE_VBI | SceneLoader__ENABLE_DLI)
        sta     SceneLoader__nmiEnable
        lda     SceneLoader__baseScene
        cmp     #GraphicsDriver__Scene__TITLE
        bne     scene_load_return

        jsr     SoftSpriteDriver__prepareTitle
        lda     SceneLoader__loadScene__scene
        cmp     #GraphicsDriver__Scene__TITLE_CREDIT
        bne     scene_load_return
        lda     #<title_credit_scene_start
        ldx     #>title_credit_scene_start
        jsr     scene_decode_stream
        jmp     RasterEngine__setupScene
scene_load_return:
        rts
.endproc
