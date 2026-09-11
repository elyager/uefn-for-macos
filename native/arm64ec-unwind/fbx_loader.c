typedef unsigned long DWORD;
typedef int BOOL;
typedef void *HANDLE;
typedef void *HMODULE;
typedef unsigned short WCHAR;

#define STD_OUTPUT_HANDLE ((DWORD)-11)

__declspec(dllimport) HANDLE __stdcall GetCurrentProcess(void);
__declspec(dllimport) HANDLE __stdcall GetStdHandle(DWORD handle);
__declspec(dllimport) HMODULE __stdcall LoadLibraryW(const WCHAR *name);
__declspec(dllimport) BOOL __stdcall TerminateProcess(HANDLE process, DWORD code);
__declspec(dllimport) BOOL __stdcall WriteFile(HANDLE file, const void *buffer,
                                               DWORD bytes, DWORD *written,
                                               void *overlapped);

static void marker(const char *text, DWORD length)
{
    DWORD written;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), text, length, &written, 0);
}

#define MARKER(text) marker(text, (DWORD)(sizeof(text) - 1))

void mainCRTStartup(void)
{
    static const WCHAR library[] = {
        'l', 'i', 'b', 'f', 'b', 'x', 's', 'd', 'k', '.', 'd', 'l', 'l', 0
    };
    DWORD result = 1;

    MARKER("ARM64EC_FBX_LOAD_BEGIN\r\n");
    if (LoadLibraryW(library))
    {
        MARKER("ARM64EC_FBX_LOAD_OK\r\n");
        result = 0;
    }
    else
    {
        MARKER("ARM64EC_FBX_LOAD_FAILED\r\n");
    }
    TerminateProcess(GetCurrentProcess(), result);
}
