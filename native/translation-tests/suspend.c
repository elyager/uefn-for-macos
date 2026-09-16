#include <windows.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>

/* A pure x64 loop keeps every valid suspended PC in a known guest range.
 * SetThreadContext forces continuation back through Wine's dispatcher; the
 * immediately following suspension exercises the transition window. */
struct state {
    volatile LONG stop, progress, ready;
    LONG padding;
    DWORD64 rsp;
};
_Static_assert(offsetof(struct state, ready) == 8, "assembly ready offset");
_Static_assert(offsetof(struct state, rsp) == 16, "assembly stack offset");

extern void guest_loop(struct state *state);
extern char guest_loop_begin[], guest_loop_end[];
__asm__(
    ".text\n"
    ".globl guest_loop\n.seh_proc guest_loop\n"
    "guest_loop:\n"
    "pushq %r12\n.seh_pushreg %r12\n"
    "pushq %r13\n.seh_pushreg %r13\n.seh_endprologue\n"
    "movabsq $0x123456789abcdef0, %r12\n"
    "movabsq $0x0fedcba987654321, %r13\n"
    "movq %rsp, 16(%rcx)\n"
    ".globl guest_loop_begin\nguest_loop_begin:\n"
    "movl $1, %eax\nxchgl %eax, 8(%rcx)\n"
    "1:\nlock incl 4(%rcx)\n"
    "cmpl $0, (%rcx)\nje 1b\n"
    ".globl guest_loop_end\nguest_loop_end:\n"
    "popq %r13\npopq %r12\nretq\n.seh_endproc\n"
);

static DWORD WINAPI worker(void *arg)
{
    guest_loop(arg);
    return 0;
}

static int valid_context(const CONTEXT *ctx, const struct state *state)
{
    return ctx->Rip >= (DWORD64)(uintptr_t)guest_loop_begin &&
           ctx->Rip < (DWORD64)(uintptr_t)guest_loop_end &&
           ctx->Rsp == state->rsp &&
           ctx->R12 == UINT64_C(0x123456789abcdef0) &&
           ctx->R13 == UINT64_C(0x0fedcba987654321);
}

int main(void)
{
    struct state state = {0};
    HANDLE thread = CreateThread(NULL, 0, worker, &state, 0, NULL);
    int failed = 0;
    unsigned completed = 0;
    if (!thread) return 2;
    ULONGLONG deadline = GetTickCount64() + 5000;
    while (!InterlockedCompareExchange(&state.ready, 0, 0)) {
        if (GetTickCount64() >= deadline) {
            puts("FAIL worker did not become ready");
            return 2;
        }
        Sleep(1);
    }
    printf("guest range=%p..%p rsp=%llx\n", guest_loop_begin, guest_loop_end,
           (unsigned long long)state.rsp);
    printf("ntdll base=%p\n", (void *)GetModuleHandleW(L"ntdll.dll"));
    fflush(stdout);
    for (unsigned i = 0; i < 1000; ++i) {
        CONTEXT first = {0}, second = {0};
        first.ContextFlags = second.ContextFlags = CONTEXT_FULL;
        if (i < 3) { printf("iteration=%u suspend\n", i); fflush(stdout); }
        DWORD previous = SuspendThread(thread);
        if (previous != 0) {
            printf("FAIL SuspendThread iteration=%u previous=%lu error=%lu\n", i, previous, GetLastError());
            if (previous != (DWORD)-1) ResumeThread(thread);
            failed = 1;
            break;
        }
        if (i < 3) { printf("iteration=%u get-context\n", i); fflush(stdout); }
        BOOL got_first = GetThreadContext(thread, &first);
        BOOL got_second = GetThreadContext(thread, &second);
        if (!got_first || !got_second || !valid_context(&first, &state) ||
            !valid_context(&second, &state) || first.Rip != second.Rip || first.Rsp != second.Rsp) {
            printf("FAIL context iteration=%u get=%d/%d rip=%llx/%llx rsp=%llx/%llx r12=%llx r13=%llx error=%lu\n",
                   i, got_first, got_second, (unsigned long long)first.Rip, (unsigned long long)second.Rip,
                   (unsigned long long)first.Rsp, (unsigned long long)second.Rsp,
                   (unsigned long long)first.R12, (unsigned long long)first.R13, GetLastError());
            failed = 1;
        }
        /* Reinstall the captured context to force native -> guest continuation. */
        if (i < 3) { printf("iteration=%u set-context\n", i); fflush(stdout); }
        if (!failed && !SetThreadContext(thread, &first)) {
            printf("FAIL SetThreadContext iteration=%u error=%lu\n", i, GetLastError());
            failed = 1;
        }
        if (i < 3) { printf("iteration=%u resume\n", i); fflush(stdout); }
        if (ResumeThread(thread) != 1) {
            printf("FAIL ResumeThread iteration=%u error=%lu\n", i, GetLastError());
            failed = 1;
        }
        if (failed) break;
        completed++;
        if (completed % 100 == 0) {
            printf("completed=%u progress=%ld\n", completed, state.progress);
            fflush(stdout);
        }
    }
    InterlockedExchange(&state.stop, 1);
    if (WaitForSingleObject(thread, 5000) != WAIT_OBJECT_0) {
        puts("FAIL worker did not resume and exit");
        failed = 1;
    }
    DWORD exit_code = 1;
    if (!GetExitCodeThread(thread, &exit_code) || exit_code != 0) failed = 1;
    CloseHandle(thread);
    if (failed) return 1;
    puts("PASS cpu-suspend");
    return 0;
}
