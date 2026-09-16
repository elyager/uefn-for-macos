#include <stdint.h>
#include <stdio.h>
#include <sys/sysctl.h>

int main(void)
{
    uint64_t value = 0;
    size_t size = sizeof(value);

    if (sysctlbyname("hw.cachelinesize", &value, &size, NULL, 0)) return 1;
    printf("%llu\n", (unsigned long long)value);
    return value == 64 && size == sizeof(value) ? 0 : 2;
}
