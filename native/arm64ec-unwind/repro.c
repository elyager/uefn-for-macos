#define WIN32_LEAN_AND_MEAN

typedef unsigned long DWORD;
typedef int BOOL;
typedef void *HANDLE;

#define STD_OUTPUT_HANDLE ((DWORD)-11)
#define EXCEPTION_EXECUTE_HANDLER 1

__declspec(dllimport) HANDLE __stdcall GetStdHandle(DWORD handle);
__declspec(dllimport) BOOL __stdcall WriteFile(HANDLE file, const void *buffer,
                                               DWORD bytes, DWORD *written,
                                               void *overlapped);
__declspec(dllimport) HANDLE __stdcall GetCurrentProcess(void);
__declspec(dllimport) BOOL __stdcall TerminateProcess(HANDLE process, DWORD code);

static void marker(const char *text, DWORD length)
{
    DWORD written;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), text, length, &written, 0);
}

#define MARKER(text) marker(text, (DWORD)(sizeof(text) - 1))

static DWORD run_repro(void)
{
    volatile DWORD *invalid = (volatile DWORD *)1;

    MARKER("ARM64EC_UNWIND_BEGIN\r\n");

    __try
    {
        __try
        {
            (void)*invalid;
            MARKER("ARM64EC_UNWIND_UNREACHABLE\r\n");
            return 2;
        }
        __finally
        {
            MARKER("ARM64EC_UNWIND_FINALLY\r\n");
        }
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
        MARKER("ARM64EC_UNWIND_HANDLER\r\n");
    }

    MARKER("ARM64EC_UNWIND_OK\r\n");
    return 0;
}

void mainCRTStartup(void)
{
    TerminateProcess(GetCurrentProcess(), run_repro());
}
