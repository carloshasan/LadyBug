;
; KernelRegisters.s
; LadyBug
;
; Reserves zero-page scratch for foreground Kernel work.
;
; Ownership: two shared pointers and sixteen bytes of registers.
; Dependencies: each phase must release the workspace before the next uses it.
;

; Initialize caller-saved registers before use and protect live values across nested calls.
; VBI, DLI and audio use separate scratch.
.segment "ZEROPAGE"

; Both pointers can be live alongside the register block.
.exportzp KernelPointers__source, KernelPointers__destination
KernelPointers__source:
        .res    2
KernelPointers__destination:
        .res    2

; Each phase defines its own register aliases.
.exportzp KernelRegisters__R0, KernelRegisters__R1, KernelRegisters__R2, KernelRegisters__R3, KernelRegisters__R4, KernelRegisters__R5, KernelRegisters__R6, KernelRegisters__R7, KernelRegisters__R8, KernelRegisters__R9, KernelRegisters__R10, KernelRegisters__R11, KernelRegisters__R12, KernelRegisters__R13, KernelRegisters__R14, KernelRegisters__R15
KernelRegisters__R0:
        .res    1
KernelRegisters__R1:
        .res    1
KernelRegisters__R2:
        .res    1
KernelRegisters__R3:
        .res    1
KernelRegisters__R4:
        .res    1
KernelRegisters__R5:
        .res    1
KernelRegisters__R6:
        .res    1
KernelRegisters__R7:
        .res    1
KernelRegisters__R8:
        .res    1
KernelRegisters__R9:
        .res    1
KernelRegisters__R10:
        .res    1
KernelRegisters__R11:
        .res    1
KernelRegisters__R12:
        .res    1
KernelRegisters__R13:
        .res    1
KernelRegisters__R14:
        .res    1
KernelRegisters__R15:
        .res    1
