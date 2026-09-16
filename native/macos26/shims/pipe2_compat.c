/* macOS 26 and Windows-compatibility shims for the VKMT Wine runtime. */
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

typedef int (*sysctlbyname_fn)(const char *, void *, size_t *, void *, size_t);

int sysctlbyname(const char *name, void *old_value, size_t *old_size,
                 void *new_value, size_t new_size)
{
    static sysctlbyname_fn next_sysctlbyname;

    /* Windows x64 software, including OpenUSD, is compiled for a 64-byte
     * cache-line ABI.  Apple Silicon reports its physical 128-byte line here;
     * Wine otherwise forwards that host detail as Windows topology and trips
     * OpenUSD's startup invariant before the editor log is created. */
    if (!strcmp(name, "hw.cachelinesize") && old_value && old_size &&
        !new_value && !new_size && *old_size >= sizeof(uint64_t))
    {
        const uint64_t windows_cache_line_size = 64;
        memcpy(old_value, &windows_cache_line_size, sizeof(windows_cache_line_size));
        *old_size = sizeof(windows_cache_line_size);
        return 0;
    }

    if (!next_sysctlbyname)
        next_sysctlbyname = (sysctlbyname_fn)dlsym(RTLD_NEXT, "sysctlbyname");
    if (!next_sysctlbyname)
    {
        errno = ENOSYS;
        return -1;
    }
    return next_sysctlbyname(name, old_value, old_size, new_value, new_size);
}

int pipe2(int fds[2], int flags)
{
    int saved, current;

    if (flags & ~(O_CLOEXEC | O_NONBLOCK))
    {
        errno = EINVAL;
        return -1;
    }
    if (pipe(fds) == -1) return -1;

    if (flags & O_CLOEXEC)
    {
        if (fcntl(fds[0], F_SETFD, FD_CLOEXEC) == -1) goto failed;
        if (fcntl(fds[1], F_SETFD, FD_CLOEXEC) == -1) goto failed;
    }
    if (flags & O_NONBLOCK)
    {
        if ((current = fcntl(fds[0], F_GETFL)) == -1) goto failed;
        if (fcntl(fds[0], F_SETFL, current | O_NONBLOCK) == -1) goto failed;
        if ((current = fcntl(fds[1], F_GETFL)) == -1) goto failed;
        if (fcntl(fds[1], F_SETFL, current | O_NONBLOCK) == -1) goto failed;
    }
    return 0;

failed:
    saved = errno;
    close(fds[0]);
    close(fds[1]);
    errno = saved;
    return -1;
}
