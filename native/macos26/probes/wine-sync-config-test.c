/* Exercise the loaded Wine DLL, including real queued waits under PEB contention. */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>

static LONG (WINAPI *wait_address)(const void *, const void *, SIZE_T, const LARGE_INTEGER *);
static void (WINAPI *wake_address)(const void *);
static HANDLE ready, go, waiting, finished;
static _Alignas(8) LONG64 value;
static LONG failure;

static DWORD WINAPI worker(void *unused)
{
    const SIZE_T sizes[] = {1, 2, 4, 8};
    LONG64 compare = 0;
    LARGE_INTEGER timeout;
    unsigned int i;
    (void)unused;
    SetEvent(ready);
    if (WaitForSingleObject(go, 5000) != WAIT_OBJECT_0) return 20;
    /* Equal values force actual queue registration; no warm-up skips this path. */
    timeout.QuadPart = -100000;
    for (i = 0; i < 4; ++i)
        if (wait_address(&value, &compare, sizes[i], &timeout) != 0x102) failure = 21;
    compare = 1;
    if (wait_address(&value, &compare, 8, NULL) != 0) failure = 22;
    if (wait_address(&value, &compare, 3, NULL) != (LONG)0xc000000d) failure = 23;
    compare = 0;
    SetEvent(waiting);
    if (wait_address(&value, &compare, 8, NULL) != 0) failure = 24;
    SetEvent(finished);
    return failure;
}

int main(int argc, char **argv)
{
    HMODULE ntdll = GetModuleHandleW(L"ntdll.dll");
    void (WINAPI *acquire)(void), (WINAPI *release)(void);
    HANDLE thread;
    DWORD reached, completed = WAIT_TIMEOUT, joined, code = 99;
    LONG before_metrics, before_recovery;
    volatile LONG *metrics, *recovery;
    size_t metrics_rva, recovery_rva;
    if (argc != 5 || !ntdll) return 10;
    metrics_rva = strtoull(argv[1], NULL, 0);
    recovery_rva = strtoull(argv[2], NULL, 0);
    metrics = (LONG *)((char *)ntdll + metrics_rva);
    recovery = (LONG *)((char *)ntdll + recovery_rva);
    before_metrics = *metrics; before_recovery = *recovery;
    printf("startup metrics=%ld recovery=%ld ntdll=%p\n", before_metrics, before_recovery, ntdll);
    fflush(stdout);
    if (before_metrics != atoi(argv[3]) || before_recovery != atoi(argv[4])) return 11;
    /* Runtime environment changes must not reconfigure the synchronization path. */
    SetEnvironmentVariableW(L"VKMT_WOW64_SYNC_METRICS", before_metrics ? L"0" : L"1");
    SetEnvironmentVariableW(L"VKMT_STEAM_BOOTSTRAP_WAKE_RECOVERY", before_recovery ? L"0" : L"1");
    acquire = (void *)GetProcAddress(ntdll, "RtlAcquirePebLock");
    release = (void *)GetProcAddress(ntdll, "RtlReleasePebLock");
    wait_address = (void *)GetProcAddress(ntdll, "RtlWaitOnAddress");
    wake_address = (void *)GetProcAddress(ntdll, "RtlWakeAddressAll");
    if (!acquire || !release || !wait_address || !wake_address) return 12;
    ready = CreateEventW(NULL, TRUE, FALSE, NULL);
    go = CreateEventW(NULL, TRUE, FALSE, NULL);
    waiting = CreateEventW(NULL, TRUE, FALSE, NULL);
    finished = CreateEventW(NULL, TRUE, FALSE, NULL);
    thread = CreateThread(NULL, 0, worker, NULL, 0, NULL);
    if (!thread || WaitForSingleObject(ready, 5000) != WAIT_OBJECT_0) return 13;
    acquire();
    SetEvent(go);
    reached = WaitForSingleObject(waiting, 2000);
    if (reached == WAIT_OBJECT_0)
    {
        Sleep(20);
        InterlockedExchange64(&value, 1);
        wake_address(&value);
        completed = WaitForSingleObject(finished, 2000);
    }
    release();
    /* Always unblock our own worker after releasing the lock, including failures. */
    InterlockedExchange64(&value, 1);
    wake_address(&value);
    joined = WaitForSingleObject(thread, 5000);
    GetExitCodeThread(thread, &code);
    printf("queued_timeouts=%lu wake=%lu joined=%lu code=%lu snapshot=%s\n",
           reached, completed, joined, code,
           *metrics == before_metrics && *recovery == before_recovery ? "PASS" : "FAIL");
    return reached == WAIT_OBJECT_0 && completed == WAIT_OBJECT_0 && joined == WAIT_OBJECT_0 &&
           code == 0 && *metrics == before_metrics && *recovery == before_recovery ? 0 : 1;
}
