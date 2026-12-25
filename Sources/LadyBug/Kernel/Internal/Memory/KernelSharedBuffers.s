;
; KernelSharedBuffers.s
; LadyBug
;
; Shares the working charset with the bootstrap decoder.
;
; Ownership: bootstrap workspace bounds and lifetime.
; Dependencies: KernelDMABuffers.s.
;

; The decoder finishes before graphics initialize the same 1 KiB.
.export LADYBUG_BOOTSTRAP_WORKSPACE_START, LADYBUG_BOOTSTRAP_WORKSPACE_END
LADYBUG_BOOTSTRAP_WORKSPACE_START = GraphicsDriver__workingCharset
LADYBUG_BOOTSTRAP_WORKSPACE_END = GraphicsDriver__workingCharset__END
.assert LADYBUG_BOOTSTRAP_WORKSPACE_END-LADYBUG_BOOTSTRAP_WORKSPACE_START = 1024, error, "bootstrap workspace size mismatch"
