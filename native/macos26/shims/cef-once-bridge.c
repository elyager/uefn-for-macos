/* Keep CEF's initializer callback on the x64 side of the ARM64EC boundary.
 * Wine still owns synchronization, waiting, and publication of the context.
 * All other exports are forwarded to KERNEL32 by the generated .def file.
 */
#include <windows.h>

BOOL WINAPI uefn_once(INIT_ONCE *once, PINIT_ONCE_FN callback,
                     void *parameter, void **context)
{
    BOOL pending = FALSE;
    if (!InitOnceBeginInitialize(once, 0, &pending, context)) return FALSE;
    if (!pending) return TRUE;

    if (!callback(once, parameter, context))
    {
        DWORD error = GetLastError();
        InitOnceComplete(once, INIT_ONCE_INIT_FAILED, NULL);
        SetLastError(error);
        return FALSE;
    }
    return InitOnceComplete(once, 0, context ? *context : NULL);
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, void *reserved)
{
    (void)instance;
    (void)reason;
    (void)reserved;
    return TRUE;
}
