#include <windows.h>
#include <cstdio>

using OnceFunction = BOOL (WINAPI *)(INIT_ONCE *, PINIT_ONCE_FN, void *, void **);
static OnceFunction run_once;
static INIT_ONCE concurrent = INIT_ONCE_STATIC_INIT;
static LONG calls;
static LONG errors;
alignas(16) static int value;

static BOOL CALLBACK initialize(INIT_ONCE *, void *, void **context)
{
    InterlockedIncrement(&calls);
    Sleep(10);
    *context = &value;
    return TRUE;
}

static BOOL CALLBACK fail(INIT_ONCE *, void *, void **)
{
    SetLastError(ERROR_ACCESS_DENIED);
    return FALSE;
}

static DWORD WINAPI worker(void *)
{
    void *context = nullptr;
    if (!run_once(&concurrent, initialize, nullptr, &context) || context != &value)
        InterlockedIncrement(&errors);
    return 0;
}

int wmain(int argc, wchar_t **argv)
{
    if (argc != 2) return 2;
    HMODULE dll = LoadLibraryW(argv[1]);
    if (!dll) return 3;
    run_once = reinterpret_cast<OnceFunction>(GetProcAddress(dll, "InitOnceExecuteOnce"));
    if (!run_once) return 4;

    INIT_ONCE once = INIT_ONCE_STATIC_INIT;
    if (run_once(&once, fail, nullptr, nullptr) || GetLastError() != ERROR_ACCESS_DENIED)
        return 5;
    void *context = nullptr;
    if (!run_once(&once, initialize, nullptr, &context) || context != &value) return 6;
    context = nullptr;
    if (!run_once(&once, fail, nullptr, &context) || context != &value) return 7;

    calls = 0;
    HANDLE workers[8];
    for (auto &handle : workers)
    {
        handle = CreateThread(nullptr, 0, worker, nullptr, 0, nullptr);
        if (!handle) return 8;
    }
    if (WaitForMultipleObjects(8, workers, TRUE, 10000) != WAIT_OBJECT_0) return 9;
    for (auto handle : workers) CloseHandle(handle);
    std::puts("callback error, failure retry, completed reuse, context preservation: PASS");
    std::printf("concurrent initialization calls=%ld errors=%ld expected=1,0\n", calls, errors);
    return calls == 1 && errors == 0 ? 0 : 10;
}
