#include <windows.h>
#include <imm.h>

volatile LONG callback_count, focus_count, failure_count;
extern LRESULT CALLBACK checked_window_proc(HWND, UINT, WPARAM, LPARAM);

static void output(const char *text) {
    DWORD size = 0, written;
    while (text[size]) ++size;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), text, size, &written, 0);
}

static DWORD WINAPI exercise(void *unused) {
    HWND window = CreateWindowExW(0, L"FEXCallbackRegression", L"Callback regression",
        WS_OVERLAPPEDWINDOW, 50, 50, 300, 160, 0, 0, GetModuleHandleW(0), 0);
    if (!window) return 2;
    ShowWindow(window, SW_SHOW);
#ifdef THREADED
    for (int i = 0; i < 20; ++i) {
        SetWindowPos(window, 0, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER |
            SWP_NOACTIVATE | ((i % 2) ? SWP_HIDEWINDOW : SWP_SHOWWINDOW));
        MSG message;
        while (PeekMessageW(&message, 0, 0, 0, PM_REMOVE)) {
            TranslateMessage(&message);
            DispatchMessageW(&message);
        }
        Sleep(5);
    }
#endif
    DestroyWindow(window);
    return 0;
}

void start(void) {
    WNDCLASSW cls = {0};
    cls.lpfnWndProc = checked_window_proc;
    cls.hInstance = GetModuleHandleW(0);
    cls.lpszClassName = L"FEXCallbackRegression";
    ImmDisableIME((DWORD)-1);
    if (!RegisterClassW(&cls)) ExitProcess(2);
#ifdef THREADED
    HANDLE thread = CreateThread(0, 0, exercise, 0, 0, 0);
    if (!thread) ExitProcess(2);
#endif
    if (exercise(0)) ExitProcess(2);
#ifdef THREADED
    DWORD code;
    if (WaitForSingleObject(thread, 10000) != WAIT_OBJECT_0 ||
        !GetExitCodeThread(thread, &code) || code) ExitProcess(2);
    CloseHandle(thread);
#endif
    if (!callback_count || !focus_count) {
        output("FEX_CALLBACK_INVALID\r\n");
        ExitProcess(2);
    }
    output(failure_count ? "FEX_CALLBACK_FAIL\r\n" : "FEX_CALLBACK_PASS\r\n");
    ExitProcess(failure_count ? 1 : 0);
}
