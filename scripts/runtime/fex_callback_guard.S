.text
.p2align 2
.globl emit_stack_guard
emit_stack_guard:
    str w9, [x8, #4]
    adr x16, stack_guard
    ldr w17, [x16]
    str w17, [x8, #8]
    ldr w17, [x16, #4]
    str w17, [x8, #12]
    ldr w17, [x16, #8]
    str w17, [x8, #16]
    add x16, x8, #16
    str x16, [x21]
    ret

// Keep a failed RIP comparison failed; also match the pre-return guest RSP.
stack_guard:
    ldr x10, [x11, #0x48]
    sub x16, sp, #8
    ccmp x10, x16, #0, eq

.globl emit_saved_stack
emit_saved_stack:
    str w10, [x8, #4]
    adr x16, saved_stack
    ldr w17, [x16]
    str w17, [x8, #8]
    add x16, x8, #8
    str x16, [x19, #8]
    ret

saved_stack:
    str x23, [x10, #0x48]

.globl emit_jit_saved_stack
emit_jit_saved_stack:
    str w10, [x8, #4]
    adr x16, jit_saved_stack
    ldr w17, [x16]
    str w17, [x8, #8]
    add x16, x8, #8
    str x16, [x19, #0x58]
    ret

jit_saved_stack:
    str x23, [x11, #0x48]

.globl emit_jit_stack_guard
emit_jit_stack_guard:
    str w10, [x8, #4]
    adr x16, jit_stack_guard
    ldr w17, [x16]
    str w17, [x8, #8]
    ldr w17, [x16, #4]
    str w17, [x8, #12]
    ldr w17, [x16, #8]
    str w17, [x8, #16]
    add x16, x8, #16
    str x16, [x19, #0x58]
    ret

// x10 is the top frame index. Do not suppress a push at a different RSP.
jit_stack_guard:
    add x16, x24, x10, lsl #7
    ldr x16, [x16, #0x670]
    ccmp x16, x23, #0, eq
