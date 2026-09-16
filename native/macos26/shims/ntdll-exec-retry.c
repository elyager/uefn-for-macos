/* Diagnostic workaround for the one Wine host page shared with a patch site.
 * Scope is identified before mprotect, using the candidate DLL's header and
 * native wait-thunk bytes. No loader traversal or configuration reads in signals.
 */
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <sys/ucontext.h>
#include <sys/mman.h>
#include "ntdll-exec-retry-scope.h"

typedef void (*signal_callback)(int, siginfo_t *, void *);
_Static_assert(ATOMIC_POINTER_LOCK_FREE == 2, "Signal callbacks must be lock free");
static _Atomic(signal_callback) prior_segv, prior_bus;
static _Atomic(uintptr_t) retry_page;
static _Atomic(unsigned) retry_count;
static pthread_mutex_t action_lock = PTHREAD_MUTEX_INITIALIZER;

static int permissions(uintptr_t p)
{
    mach_vm_address_t address = p;
    mach_vm_size_t size = 0;
    vm_region_basic_info_data_64_t info;
    mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
    mach_port_t object = MACH_PORT_NULL;
    kern_return_t result = mach_vm_region(mach_task_self(), &address, &size,
        VM_REGION_BASIC_INFO_64, (vm_region_info_t)&info, &count, &object);
    if (object != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), object);
    if (result != KERN_SUCCESS || address > p || p - address >= size) return 0;
    return info.protection;
}

static int read_matches(uintptr_t address, const unsigned char *expected, size_t size)
{
    unsigned char buffer[64];
    mach_vm_size_t copied = 0;
    if (size > sizeof(buffer)) return 0;
    if (mach_vm_read_overwrite(mach_task_self(), address, size,
        (mach_vm_address_t)(uintptr_t)buffer, &copied) != KERN_SUCCESS || copied != size) return 0;
    return !memcmp(buffer, expected, size);
}

static int wrapped_mprotect(void *address, size_t size, int prot)
{
    uintptr_t page = (uintptr_t)address & ~(uintptr_t)(RETRY_PAGE_SIZE - 1);
    const uintptr_t rva_page = RETRY_ANCHOR_RVA & ~(uintptr_t)(RETRY_PAGE_SIZE - 1);
    /* The observed race concerns a single host page, not general JIT mappings. */
    if ((prot & PROT_WRITE) && size && size <= RETRY_PAGE_SIZE && page >= rva_page &&
        (uintptr_t)address + size <= page + RETRY_PAGE_SIZE &&
        !((page - rva_page) & 0xffff) &&
        read_matches(page - rva_page, ntdll_header, sizeof(ntdll_header)) &&
        read_matches(page + (RETRY_ANCHOR_RVA % RETRY_PAGE_SIZE), ntdll_anchor, sizeof(ntdll_anchor)))
        atomic_store_explicit(&retry_page, page, memory_order_release);
    return mprotect(address, size, prot);
}

static void handler(int sig, siginfo_t *info, void *raw)
{
    const int saved_errno = errno;
    signal_callback prior = atomic_load_explicit(sig == SIGBUS ? &prior_bus : &prior_segv, memory_order_acquire);
    ucontext_t *context = raw;
    const uintptr_t pc = context->uc_mcontext->__ss.__pc;
    const uintptr_t page = atomic_load_explicit(&retry_page, memory_order_acquire);
    if (page && pc == (uintptr_t)info->si_addr && pc >= page && pc - page < RETRY_PAGE_SIZE &&
        atomic_fetch_add_explicit(&retry_count, 1, memory_order_relaxed) < 64)
    {
        const struct timespec delay = {0, 1000000};
        for (unsigned i = 0; i < 1000; ++i)
        {
            int prot = permissions(pc);
            if (prot & VM_PROT_EXECUTE)
            {
                static const char message[] = "UEFN_EXEC_RETRY native page executable again\n";
                write(2, message, sizeof(message) - 1);
                errno = saved_errno;
                return;
            }
            if (!(prot & VM_PROT_WRITE)) break;
            nanosleep(&delay, NULL);
        }
    }
    errno = saved_errno;
    if (prior && prior != handler) prior(sig, info, raw);
    else _exit(128 + sig);
}

static int wrapped_sigaction(int sig, const struct sigaction *action, struct sigaction *old)
{
    if (sig != SIGSEGV && sig != SIGBUS) return sigaction(sig, action, old);
    struct sigaction replacement, kernel_old;
    _Atomic(signal_callback) *slot = sig == SIGBUS ? &prior_bus : &prior_segv;
    int wrap = action && (action->sa_flags & SA_SIGINFO) &&
               action->sa_handler != SIG_DFL && action->sa_handler != SIG_IGN;
    if (wrap && action->sa_sigaction == handler) { errno = EINVAL; return -1; }
    if (action) replacement = *action; /* action and old may alias */
    pthread_mutex_lock(&action_lock);
    signal_callback previous = atomic_load_explicit(slot, memory_order_acquire);
    if (wrap)
    {
        atomic_store_explicit(slot, action->sa_sigaction, memory_order_release);
        replacement.sa_sigaction = handler;
    }
    int result = sigaction(sig, action ? &replacement : NULL, old ? &kernel_old : NULL);
    const int saved_errno = errno;
    if (result && wrap) atomic_store_explicit(slot, previous, memory_order_release);
    if (!result && old)
    {
        if ((kernel_old.sa_flags & SA_SIGINFO) && kernel_old.sa_sigaction == handler)
            kernel_old.sa_sigaction = previous;
        *old = kernel_old;
    }
    pthread_mutex_unlock(&action_lock);
    errno = saved_errno;
    return result;
}

#ifndef UEFN_RETRY_TEST
__attribute__((used,section("__DATA,__interpose")))
static const struct { const void *replacement, *original; } interpose[] = {
    { wrapped_sigaction, sigaction }, { wrapped_mprotect, mprotect }
};
#endif
