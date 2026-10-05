.text
.globl checked_window_proc
.seh_proc checked_window_proc
checked_window_proc:
    push %rbp
    .seh_pushreg %rbp
    push %rbx
    .seh_pushreg %rbx
    push %rsi
    .seh_pushreg %rsi
    push %rdi
    .seh_pushreg %rdi
    push %r12
    .seh_pushreg %r12
    push %r13
    .seh_pushreg %r13
    push %r14
    .seh_pushreg %r14
    push %r15
    .seh_pushreg %r15
    sub $0x118,%rsp
    .seh_stackalloc 0x118
    .seh_endprologue
    lea 0x100(%rsp),%rbp
    lock incl callback_count(%rip)
    cmp $7,%edx
    jne 1f
    lock incl focus_count(%rip)
1:  movq $0x11223344,(%rbp)
    // Each nested callback gets distinct expected nonvolatile registers.
    lea 1(%rbp),%rbx
    lea 2(%rbp),%rsi
    lea 3(%rbp),%rdi
    lea 4(%rbp),%r12
    lea 5(%rbp),%r13
    lea 6(%rbp),%r14
    lea 7(%rbp),%r15
    call DefWindowProcW
    mov %rax,0x60(%rsp)
    lea 0x100(%rsp),%r10
    cmp %r10,%rbp
    jne 2f
    cmpq $0x11223344,(%r10)
    jne 2f
    inc %r10
    cmp %r10,%rbx
    jne 2f
    inc %r10
    cmp %r10,%rsi
    jne 2f
    inc %r10
    cmp %r10,%rdi
    jne 2f
    inc %r10
    cmp %r10,%r12
    jne 2f
    inc %r10
    cmp %r10,%r13
    jne 2f
    inc %r10
    cmp %r10,%r14
    jne 2f
    inc %r10
    cmp %r10,%r15
    je 3f
2:  lock incl failure_count(%rip)
    // Restore through RSP so a detected bad RBP cannot hide the verdict.
3:  mov 0x60(%rsp),%rax
    add $0x118,%rsp
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    pop %rdi
    pop %rsi
    pop %rbx
    pop %rbp
    ret
.seh_endproc
